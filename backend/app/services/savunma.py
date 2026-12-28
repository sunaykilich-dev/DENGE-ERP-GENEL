"""Savunma süreci (2026-12-28 Genel Müdür talimatı).

Ay içinde geç kalma eşiği dolunca süreç kendiliğinden açılır → personel ERP'de
savunma yazar (VERILDI) ya da süre dolar (IMTINA) → İK kapatır ya da Genel
Müdür'e gönderir → Genel Müdür onaylar ya da reddeder.

Bilerek konan sınırlar:
- **WhatsApp ve ERP resmî tebliğ değildir** (İş Kanunu m.109: yazılı ve imza
  karşılığı; işçinin yazılı kabulüyle KEP). Yazı PDF olarak basılıp imzalatılır;
  tebliğ tarihi girilmeden dosya Genel Müdür'e gidemez.
- **Haber ulaşmadıysa imtina yazılmaz:** mesaj gitmemiş, yazı ERP'de açılmamış
  ve tebliğ tarihi girilmemişse süreç bekler ve ekranda işaretlenir.
- **Sistem kimseyi işten çıkarmaz.** Onay yalnız kararı kaydeder; çıkış
  Personel ekranından yapılır.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.config import get_config
from app.models import SavunmaSureci, Sirket, User, WhatsappBildirimi
from app.services import audit, mesai_bildirim, pdf, pdks, whatsapp
from app.services import settings as ayar_svc
from app.services.teknik_servis.yerel_zaman import yerel_an, yerel_gun

MODUL = "SAVUNMA"
FESIH_IZNI = "savunma.fesih_onay"
YER_TUTUCULAR = (
    "ad",
    "donem",
    "gec_sayisi",
    "gec_gunler",
    "son_tarih",
    "talep_tarihi",
)
DURUM_ADLARI = {
    "BEKLIYOR": "Savunma bekleniyor",
    "VERILDI": "Savunma verildi",
    "IMTINA": "Savunma vermedi (imtina)",
    "GM_ONAYINDA": "Genel Müdür onayında",
    "FESIH_ONAYLANDI": "Fesih onaylandı",
    "KAPATILDI": "Kapatıldı",
}
AYLAR = (
    "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
    "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık",
)  # fmt: skip


class SavunmaHatasi(ValueError):
    def __init__(self, mesaj: str, kod: int = 409) -> None:
        super().__init__(mesaj)
        self.kod = kod


def donem_adi(donem: str) -> str:
    yil, ay = donem.split("-")
    return f"{AYLAR[int(ay) - 1]} {yil}"


def _t(gun: date) -> str:
    return gun.strftime("%d.%m.%Y")


def metin_doldur(sablon: str, degerler: dict[str, str]) -> str:
    # `str.format` değil: İK'nın metnindeki tek bir süslü parantez süreci düşürürdü.
    for ad in YER_TUTUCULAR:
        sablon = sablon.replace("{" + ad + "}", degerler.get(ad, ""))
    return sablon


def _degerler(s: SavunmaSureci, kisi: User) -> dict[str, str]:
    return {
        "ad": kisi.full_name,
        "donem": donem_adi(s.donem),
        "gec_sayisi": str(len(s.gec_gunler)),
        "gec_gunler": "\n".join(
            f"- {_t(date.fromisoformat(g['gun']))}: giriş {g['giris']} ({g['dk']} dakika geç)"
            for g in s.gec_gunler
        ),
        "son_tarih": _t(s.son_tarih),
        "talep_tarihi": _t(yerel_gun(s.gonderildi_at)),
    }


async def _son_tarih(db: AsyncSession, user_id: int, baslangic: date, sure_gun: int) -> date:
    """Başlangıçtan sonraki `sure_gun`'üncü çalışma günü (tatil ve izin sayılmaz)."""
    tkv = await mesai_bildirim.takvim(
        db, baslangic, baslangic + timedelta(days=120), user_idleri=[user_id]
    )
    gun, kalan = baslangic, sure_gun
    while kalan and gun < baslangic + timedelta(days=120):
        gun += timedelta(days=1)
        kalan -= tkv.calisir(user_id, gun)
    return gun


async def ac(
    db: AsyncSession, kisi: User, donem: str, gecler: list[dict[str, Any]], an: datetime
) -> SavunmaSureci | None:
    sure = int(await ayar_svc.get(db, "mesai_savunma_sure_gun"))
    bugun = yerel_gun(an)
    s = SavunmaSureci(
        user_id=kisi.id,
        donem=donem,
        gec_gunler=gecler,
        gonderildi_at=an,
        sure_gun=sure,
        son_tarih=await _son_tarih(db, kisi.id, bugun, sure),
    )
    metin = metin_doldur(await ayar_svc.get(db, "savunma_talep_metni"), _degerler(s, kisi))
    kimlik = await db.scalar(
        insert(SavunmaSureci)
        .values(
            user_id=s.user_id,
            donem=donem,
            gec_gunler=gecler,
            gonderildi_at=an,
            sure_gun=sure,
            son_tarih=s.son_tarih,
            talep_metni=metin,
        )
        .on_conflict_do_nothing(constraint="uq_savunma_kisi_donem")
        .returning(SavunmaSureci.id)
    )
    if kimlik is None:
        return None
    s = await db.get_one(SavunmaSureci, kimlik)
    await whatsapp.ekle(
        db,
        kisi,
        modul=MODUL,
        sablon="denge_savunma_talebi",
        parametreler=[
            kisi.full_name,
            donem_adi(donem),
            len(gecler),
            _t(s.son_tarih),
            f"{get_config().public_base_url.rstrip('/')}/mesai-bildirimleri",
        ],
        anahtar=f"SAVUNMA:{s.id}:TALEP",
        an=an,
        gecerlilik=timedelta(hours=24),
    )
    await audit.log(
        db,
        "savunma_sureci",
        "ac",
        entity_id=s.id,
        new_value={"donem": donem, "gec_gun": len(gecler)},
        is_personal_data=True,
    )
    return s


async def haber_ulasti(db: AsyncSession, s: SavunmaSureci) -> bool:
    if s.goruldu_at is not None or s.teblig_tarihi is not None:
        return True
    durum = await db.scalar(
        select(WhatsappBildirimi.durum).where(WhatsappBildirimi.anahtar == f"SAVUNMA:{s.id}:TALEP")
    )
    return durum == "GONDERILDI"


async def _imtina(db: AsyncSession, s: SavunmaSureci, kisi: User, an: datetime) -> None:
    s.imtina_metni = metin_doldur(
        await ayar_svc.get(db, "savunma_imtina_metni"), _degerler(s, kisi)
    )
    s.durum, s.imtina_at = "IMTINA", an
    await db.flush()
    await whatsapp.ekle(
        db,
        kisi,
        modul=MODUL,
        sablon="denge_savunma_imtina",
        parametreler=[kisi.full_name, donem_adi(s.donem), _t(s.son_tarih)],
        anahtar=f"SAVUNMA:{s.id}:IMTINA:{s.son_tarih.isoformat()}",
        an=an,
        gecerlilik=timedelta(hours=24),
    )
    await audit.log(db, "savunma_sureci", "imtina", entity_id=s.id, is_personal_data=True)


async def gorev(db: AsyncSession, clock: Clock) -> str:
    if not await ayar_svc.get(db, "mesai_savunma_acik"):
        return "savunma süreci kapalı"
    an = clock.now()
    bugun = yerel_gun(an)
    # Resmî yazı gece ya da tatilde gönderilmez.
    m = await pdks.mesai(db)
    if not m.baslangic <= yerel_an(an).time() < m.bitis:
        return "savunma: mesai saati değil"
    if not (await mesai_bildirim.takvim(db, bugun, bugun, user_idleri=[])).is_gunu(bugun):
        return "savunma: iş günü değil"
    acilan = 0
    baslangic = await mesai_bildirim.takip_baslangici(db)
    if baslangic is not None:
        ilk = max(bugun.replace(day=1), baslangic)
        donem = bugun.strftime("%Y-%m")
        kisiler = await mesai_bildirim.takip_edilenler(db)
        gecler = await mesai_bildirim.gec_gunler(db, kisiler, ilk, bugun)
        esik = int(await ayar_svc.get(db, "mesai_savunma_esik_gun"))
        for kisi in kisiler:
            if len(gecler.get(kisi.id, [])) >= esik:
                acilan += await ac(db, kisi, donem, gecler[kisi.id], an) is not None

    imtina = 0
    for s in await db.scalars(
        select(SavunmaSureci)
        .where(SavunmaSureci.durum == "BEKLIYOR", SavunmaSureci.son_tarih < bugun)
        .with_for_update(skip_locked=True)
    ):
        # Süre içinde izne/rapora çıkan ya da araya tatil giren kişinin süresi uzar.
        yeni = await _son_tarih(db, s.user_id, yerel_gun(s.gonderildi_at), s.sure_gun)
        if yeni > s.son_tarih:
            s.son_tarih = yeni
            if yeni >= bugun:
                continue
        if await haber_ulasti(db, s):
            await _imtina(db, s, await db.get_one(User, s.user_id), an)
            imtina += 1
    return f"{acilan} savunma istendi, {imtina} imtina"


# ---------------------------------------------------------------- işlemler


def yonetir_mi(aktor: User) -> bool:
    return aktor.has(pdks.IZIN)


def gorebilir_mi(aktor: User, s: SavunmaSureci) -> bool:
    if s.user_id == aktor.id or yonetir_mi(aktor):
        return True
    return aktor.has(FESIH_IZNI) and (
        s.durum in ("GM_ONAYINDA", "FESIH_ONAYLANDI") or bool(s.gm_karar_at)
    )


async def getir(db: AsyncSession, aktor: User, kimlik: int, *, kilitle: bool = False):
    s = await db.get(SavunmaSureci, kimlik, with_for_update=kilitle)
    if s is None or not gorebilir_mi(aktor, s):
        raise SavunmaHatasi("Kayıt bulunamadı", 404)
    return s


def _surum(s: SavunmaSureci, version: int) -> None:
    if s.version != version:
        raise SavunmaHatasi("Kayıt siz bakarken değişti. Sayfayı yenileyip yeniden deneyin.")


def _baskasi(aktor: User, s: SavunmaSureci) -> None:
    if s.user_id == aktor.id:
        raise SavunmaHatasi("Kendi savunma dosyanızda bu işlemi yapamazsınız.", 403)


def _durumda(s: SavunmaSureci, *durumlar: str) -> None:
    if s.durum not in durumlar:
        raise SavunmaHatasi(f"Dosya bu işlem için uygun değil ({DURUM_ADLARI[s.durum]}).")


async def _bitir(
    db: AsyncSession, s: SavunmaSureci, aktor: User, eylem: str, ip: str | None
) -> None:
    s.updated_by = aktor.id
    await db.flush()
    # Savunma ve not metni denetim izine yazılmaz (kişisel veri).
    await audit.log(
        db,
        "savunma_sureci",
        eylem,
        entity_id=s.id,
        new_value={"durum": s.durum},
        user_id=aktor.id,
        ip=ip,
        is_personal_data=True,
    )


async def goruldu(db: AsyncSession, s: SavunmaSureci, aktor: User, an: datetime) -> bool:
    if s.user_id != aktor.id or s.goruldu_at is not None:
        return False
    s.goruldu_at = an
    await _bitir(db, s, aktor, "goruldu", None)
    return True


async def savunma_yaz(
    db: AsyncSession, s: SavunmaSureci, aktor: User, *, metin: str, version: int,
    an: datetime, ip: str | None,
) -> None:  # fmt: skip
    """Personel yazar; ERP'ye giremeyenin kâğıt savunmasını İK işler."""
    if s.user_id != aktor.id and not yonetir_mi(aktor):
        raise SavunmaHatasi("Bu işlem için yetkiniz yok", 403)
    _surum(s, version)
    if s.user_id == aktor.id:
        _durumda(s, "BEKLIYOR")
    else:
        # Zamanında verilmiş kâğıt sonradan işlenebilir: imtina geri döner.
        _durumda(s, "BEKLIYOR", "IMTINA")
    metin = metin.strip()
    if len(metin) < 10:
        raise SavunmaHatasi("Savunma en az 10 karakter olmalı.", 400)
    s.savunma_metni, s.savunma_at, s.savunmayi_giren_id = metin, an, aktor.id
    s.durum = "VERILDI"
    await _bitir(db, s, aktor, "savunma", ip)


async def teblig(
    db: AsyncSession, s: SavunmaSureci, aktor: User, *, tarih: date, version: int,
    an: datetime, ip: str | None,
) -> None:  # fmt: skip
    _baskasi(aktor, s)
    _surum(s, version)
    _durumda(s, "BEKLIYOR", "VERILDI", "IMTINA")
    if not yerel_gun(s.gonderildi_at) <= tarih <= yerel_gun(an):
        raise SavunmaHatasi("Tebliğ tarihi yazının tarihi ile bugün arasında olmalı.", 400)
    s.teblig_tarihi = tarih
    await _bitir(db, s, aktor, "teblig", ip)


async def sure_uzat(
    db: AsyncSession, s: SavunmaSureci, aktor: User, *, gun: int, version: int,
    an: datetime, ip: str | None,
) -> None:  # fmt: skip
    _baskasi(aktor, s)
    _surum(s, version)
    _durumda(s, "BEKLIYOR", "IMTINA")
    s.son_tarih = await _son_tarih(db, s.user_id, max(yerel_gun(an), s.son_tarih), gun)
    s.durum, s.imtina_metni, s.imtina_at = "BEKLIYOR", None, None
    await _bitir(db, s, aktor, "sure_uzat", ip)


async def kapat(
    db: AsyncSession, s: SavunmaSureci, aktor: User, *, notu: str, version: int, ip: str | None
) -> None:
    _baskasi(aktor, s)
    _surum(s, version)
    _durumda(s, "BEKLIYOR", "VERILDI", "IMTINA")
    if len(notu.strip()) < 3:
        raise SavunmaHatasi("Sonuç notu yazın.", 400)
    s.durum, s.ik_notu = "KAPATILDI", notu.strip()
    await _bitir(db, s, aktor, "kapat", ip)


async def gm_gonder(
    db: AsyncSession, s: SavunmaSureci, aktor: User, *, notu: str, version: int, ip: str | None
) -> None:
    _baskasi(aktor, s)
    _surum(s, version)
    _durumda(s, "VERILDI", "IMTINA")
    if s.teblig_tarihi is None:
        raise SavunmaHatasi(
            "Önce yazıyı imza karşılığı teslim edip tebliğ tarihini girin. WhatsApp mesajı "
            "resmî tebliğ yerine geçmez."
        )
    if len(notu.strip()) < 3:
        raise SavunmaHatasi("Genel Müdür için gerekçe yazın.", 400)
    s.durum, s.ik_notu = "GM_ONAYINDA", notu.strip()
    await _bitir(db, s, aktor, "gm_gonder", ip)


async def gm_karar(
    db: AsyncSession, s: SavunmaSureci, aktor: User, *, onay: bool, notu: str, version: int,
    an: datetime, ip: str | None,
) -> None:  # fmt: skip
    _baskasi(aktor, s)
    _surum(s, version)
    _durumda(s, "GM_ONAYINDA")
    if not onay and len(notu.strip()) < 3:
        raise SavunmaHatasi("Ret gerekçesi yazın.", 400)
    s.durum = "FESIH_ONAYLANDI" if onay else "KAPATILDI"
    s.gm_karar_veren_id, s.gm_karar_at, s.gm_notu = aktor.id, an, notu.strip() or None
    await _bitir(db, s, aktor, "fesih_onay" if onay else "fesih_ret", ip)


async def cikti(db: AsyncSession, s: SavunmaSureci, aktor: User) -> dict[str, Any]:
    kisi = await db.get_one(User, s.user_id)
    kendi = s.user_id == aktor.id
    karar_veren = await db.get(User, s.gm_karar_veren_id) if s.gm_karar_veren_id else None
    veri: dict[str, Any] = {
        "id": s.id,
        "version": s.version,
        "user_id": s.user_id,
        "ad": kisi.full_name,
        "kendi": kendi,
        "donem": s.donem,
        "donem_adi": donem_adi(s.donem),
        "gec_gunler": s.gec_gunler,
        "durum": s.durum,
        "durum_adi": DURUM_ADLARI[s.durum],
        "talep_metni": s.talep_metni,
        "gonderildi_at": s.gonderildi_at.isoformat(),
        "son_tarih": s.son_tarih.isoformat(),
        "savunma_metni": s.savunma_metni,
        "savunma_at": s.savunma_at.isoformat() if s.savunma_at else None,
        "imtina_metni": s.imtina_metni,
        "teblig_tarihi": s.teblig_tarihi.isoformat() if s.teblig_tarihi else None,
    }
    if not kendi:  # iç değerlendirme personelin kendisine gösterilmez
        veri |= {
            "goruldu_at": s.goruldu_at.isoformat() if s.goruldu_at else None,
            "ulasti": await haber_ulasti(db, s),
            "ik_notu": s.ik_notu,
            "gm_notu": s.gm_notu,
            "gm_karar_at": s.gm_karar_at.isoformat() if s.gm_karar_at else None,
            "gm_karar_veren": karar_veren.full_name if karar_veren else None,
        }
    return veri


async def liste(db: AsyncSession, aktor: User) -> list[SavunmaSureci]:
    q = select(SavunmaSureci)
    if not yonetir_mi(aktor):
        kosul = SavunmaSureci.user_id == aktor.id
        if aktor.has(FESIH_IZNI):
            kosul = or_(
                kosul,
                SavunmaSureci.durum.in_(("GM_ONAYINDA", "FESIH_ONAYLANDI")),
                SavunmaSureci.gm_karar_at.is_not(None),
            )
        q = q.where(kosul)
    return list(await db.scalars(q.order_by(SavunmaSureci.id.desc()).limit(500)))


async def bekleyen_sayisi(db: AsyncSession, aktor: User) -> int:
    """Kişinin yapması gereken iş: yazılacak savunma, İK ya da GM kararı."""
    kosullar = [(SavunmaSureci.user_id == aktor.id) & (SavunmaSureci.durum == "BEKLIYOR")]
    if yonetir_mi(aktor):
        kosullar.append(SavunmaSureci.durum.in_(("VERILDI", "IMTINA")))
    if aktor.has(FESIH_IZNI):
        kosullar.append(SavunmaSureci.durum == "GM_ONAYINDA")
    return int(
        await db.scalar(select(func.count()).select_from(SavunmaSureci).where(or_(*kosullar))) or 0
    )


async def yazi_html(db: AsyncSession, s: SavunmaSureci, tur: str) -> str:
    """İmza karşılığı verilecek yazının yazdırma sayfası."""
    metin, an = (
        (s.talep_metni, s.gonderildi_at) if tur == "talep" else (s.imtina_metni, s.imtina_at)
    )
    if metin is None or an is None:
        raise SavunmaHatasi("Bu dosyada imtina yazısı yok.", 404)
    kisi = await db.get_one(User, s.user_id)
    kodlar = kisi.sirket_kodlari
    sirket = await db.get(Sirket, kisi.aktif_sirket or kodlar[0]) if kodlar else None
    return pdf.html_uret(
        "savunma_yazisi.html",
        baslik="Savunma talebi" if tur == "talep" else "Savunma verilmediğine dair yazı",
        firma=sirket.ad if sirket else "Denge",
        tarih=_t(yerel_gun(an)),
        kisi=kisi.full_name,
        metin=metin,
    )
