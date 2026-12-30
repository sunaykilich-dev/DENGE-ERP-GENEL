"""PDKS aşama 1 — giriş/çıkış basışı, kapı QR'ı, günlük özet.

Kararlar: `.yerel_notlar/PDKS_KARARLAR_2026-12-16.md` (K1–K8).

- Herkes kendi giriş-çıkışını basar: **düğme** (sahada) ya da kapıdaki **QR**
  (ofiste, telefon kamerasıyla). Kartlı cihazın ve bugünkü QR sisteminin
  kayıtları örnek dosyalar gelince `kaynak=CIHAZ` ile aktarılacak (K8).
- QR metni saklanmaz; SHA-256 özeti tanıtılmış bir kapıyla eşleşmeli.
- ERP'nin ürettiği kapı QR'ı (19 Ara): içinde `<erp>/pdks/okut?k=<kod>` adresi
  var; telefonun kendi kamerası okuyunca ERP açılır. ERP içinden okutulursa da
  adresteki kod alınır (`qr_cozumle`), ikisi aynı kapıya düşer.
- Şirket içi/dışı KONUMDAN belirlenir (kullanıcı kararı 30 Ara): QR basışında
  telefonun kapıya uzaklığı ölçülür. Dışarıdaki kayıt engellenmez, işaretlenir.
  Ağ etiketi (`ag_etiketi`) yazılmaya devam eder ama hiçbir yerde kullanılmaz:
  şirkette mobil veri kullanan kişi ağa göre dışarıda görünüyordu.
- QR'da konum ZORUNLU: alınamazsa ya da çok kabaysa kayıt yapılmaz. Düğmede
  (saha) konum alınamazsa engellemez (K7).
- İlk basıştan önce aydınlatma metni bir kez okunur (sürümü kayıtlı).
- Gün özeti saklanmaz, hesaplanır: ilk GİRİŞ + son ÇIKIŞ, tolerans sonrası GEÇ.
"""

import calendar
import hashlib
import secrets
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.models.pdks import PdksAydinlatmaOkumasi, PdksKapisi, PdksKaydi
from app.services import audit, erisim_yeri
from app.services import settings as ayar_svc
from app.services.arac_takip import mesafe_km
from app.services.teknik_servis.yerel_zaman import (
    YEREL,
    yerel_an,
    yerel_gun,
    yerel_gun_araligi,
)
from app.services.teknik_servis.zaman import KonumOkuma

IZIN = "pdks.yonet"
MUKERRER_SANIYE = 120
# Bundan kaba okuma ("yaklaşık konum" izni km'lerce sapar) yer kanıtı sayılmaz.
EN_KABA_DOGRULUK_M = 500
# Bina içi GPS sapması için kişiye tanınan en çok pay.
EN_COK_SAPMA_PAYI_M = 100
VARSAYILAN_YARICAP_M = 150
AYDINLATMA_SURUMU = "2026-12-30"
AYDINLATMA_METNI = (
    "Denge şirketleri olarak, iş sözleşmenizin yürütülmesi ve çalışma süresine ilişkin "
    "yasal yükümlülüklerimiz kapsamında işe giriş ve çıkış saatlerinizi kaydediyoruz. "
    "Kapı QR'ını okuttuğunuz anda konumunuz bir kez alınır ve şirkette olup olmadığınızı "
    "belirlemek için kapıya uzaklığınız hesaplanır; konum olmadan QR ile kayıt yapılamaz. "
    "Mesai düğmesinde konum, telefonunuz izin verirse alınır. Bağlandığınız ağ bilgisi de "
    "kaydedilir; sürekli konum takibi yapılmaz ve biyometrik veri işlenmez. "
    "Geç kalma halinde şirketin verdiği iş cebinize WhatsApp mesajı "
    "gönderilebilir (mesaj WhatsApp'ın sahibi Meta üzerinden iletilir) "
    "ve kayıtlarınız savunma sürecinde kullanılabilir. "
    "Giriş-çıkış kayıtları 5 yıl, konum bilgisi 1 yıl saklanır. "
    "Kayıtlarınızı kendiniz, yöneticiniz ekibi için ve İnsan Kaynakları görür. "
    "Haklarınız için İnsan Kaynakları'na başvurabilirsiniz. "
    "(Taslak metin — İK ve hukuk onayı bekliyor.)"
)

YON_ADLARI = {"GIRIS": "Giriş", "CIKIS": "Çıkış", "BILINMIYOR": "Okutma"}
KAYNAK_ADLARI = {
    "CIHAZ": "Kart cihazı",
    "QR": "Kapı QR",
    "DUGME": "Mesai düğmesi",
    "DUZELTME": "Düzeltme",
}
DURUM_ADLARI = {
    "TAM": "Zamanında",
    "GEC": "Geç",
    "CIKIS_YOK": "Çıkış yok",
    "GIRIS_YOK": "Giriş yok",
    "KAYIT_YOK": "Kayıt yok",
    "HAFTA_SONU": "Hafta sonu",
    "MESAI_DISI": "Mesai dışı",
}


class PdksHatasi(Exception):
    def __init__(self, mesaj: str, kod: int = 400, neden: str | None = None) -> None:
        super().__init__(mesaj)
        self.kod = kod
        self.neden = neden


OKUT_YOLU = "/pdks/okut"


def qr_cozumle(metin: str) -> str:
    """ERP kapı adresinden (`…/pdks/okut?k=KOD`) kodu çıkarır; değilse metnin kendisi."""
    t = metin.strip()
    if OKUT_YOLU in t and "://" in t:
        sorgu = parse_qs(urlsplit(t).query)
        kod = (sorgu.get("k") or [""])[0].strip()
        if kod:
            return kod
    return t


def qr_ozeti(metin: str) -> str:
    return hashlib.sha256(qr_cozumle(metin).encode()).hexdigest()


# ---------------------------------------------------------------- kapılar


async def kapilar(db: AsyncSession) -> list[PdksKapisi]:
    return list(
        await db.scalars(select(PdksKapisi).where(PdksKapisi.aktif).order_by(PdksKapisi.ad))
    )


async def kapi_tanit(
    db: AsyncSession, aktor: User, *, ad: str, qr_metni: str, ip: str | None = None
) -> PdksKapisi:
    ad = ad.strip()
    if len(ad) < 2:
        raise PdksHatasi("Kapı adı en az iki harf olmalı.")
    if not qr_metni.strip():
        raise PdksHatasi("QR okunamadı.")
    ozet = qr_ozeti(qr_metni)
    var = await db.scalar(select(PdksKapisi).where(PdksKapisi.qr_ozeti == ozet))
    if var is not None and var.aktif:
        raise PdksHatasi(f'Bu QR zaten "{var.ad}" kapısı olarak tanıtılmış.', 409)
    if var is not None:  # kaldırılmış kapı yeniden tanıtılıyor
        var.ad, var.aktif, var.updated_by = ad, True, aktor.id
        kapi = var
    else:
        kapi = PdksKapisi(ad=ad, qr_ozeti=ozet, created_by=aktor.id, updated_by=aktor.id)
        db.add(kapi)
    await db.flush()
    await audit.log(
        db, "pdks_kapi", "tanit", entity_id=kapi.id, new_value={"ad": ad}, user_id=aktor.id, ip=ip
    )
    return kapi


async def kapi_olustur(
    db: AsyncSession, aktor: User, *, ad: str, ip: str | None = None
) -> PdksKapisi:
    """ERP adresli yeni kapı QR'ı: kodu sunucu üretir, kapıya yazdırılır."""
    ad = ad.strip()
    if len(ad) < 2:
        raise PdksHatasi("Kapı adı en az iki harf olmalı.")
    kod = secrets.token_urlsafe(12)
    kapi = PdksKapisi(
        ad=ad, qr_ozeti=qr_ozeti(kod), qr_kodu=kod, created_by=aktor.id, updated_by=aktor.id
    )
    db.add(kapi)
    await db.flush()
    await audit.log(
        db,
        "pdks_kapi",
        "olustur",
        entity_id=kapi.id,
        new_value={"ad": ad},
        user_id=aktor.id,
        ip=ip,
    )
    return kapi


async def kapi_konumu(
    db: AsyncSession,
    aktor: User,
    kapi_id: int,
    *,
    konum: KonumOkuma,
    yaricap_m: int,
    ip: str | None = None,
) -> PdksKapisi:
    kapi = await db.get(PdksKapisi, kapi_id)
    if kapi is None or not kapi.aktif:
        raise PdksHatasi("Kapı bulunamadı.", 404)
    if not konum.alindi:
        raise PdksHatasi("Geçerli bir konum girin.")
    if not 50 <= yaricap_m <= 2000:
        raise PdksHatasi("Yarıçap 50 ile 2000 metre arasında olmalı.")
    eski = kapi_yeri(kapi)
    kapi.enlem = Decimal(str(round(konum.enlem, 6)))  # type: ignore[arg-type]
    kapi.boylam = Decimal(str(round(konum.boylam, 6)))  # type: ignore[arg-type]
    kapi.yaricap_m, kapi.updated_by = yaricap_m, aktor.id
    await db.flush()
    await audit.log(
        db,
        "pdks_kapi",
        "konum",
        entity_id=kapi.id,
        old_value=eski,
        new_value=kapi_yeri(kapi),
        user_id=aktor.id,
        ip=ip,
    )
    return kapi


def kapi_yeri(kapi: PdksKapisi) -> dict[str, Any]:
    return {
        "enlem": None if kapi.enlem is None else float(kapi.enlem),
        "boylam": None if kapi.boylam is None else float(kapi.boylam),
        "yaricap_m": kapi.yaricap_m,
    }


async def kapi_kaldir(db: AsyncSession, aktor: User, kapi_id: int, ip: str | None = None) -> None:
    kapi = await db.get(PdksKapisi, kapi_id)
    if kapi is None or not kapi.aktif:
        raise PdksHatasi("Kapı bulunamadı.", 404)
    kapi.aktif, kapi.updated_by = False, aktor.id
    await audit.log(
        db,
        "pdks_kapi",
        "kaldir",
        entity_id=kapi.id,
        old_value={"ad": kapi.ad},
        user_id=aktor.id,
        ip=ip,
    )


# ---------------------------------------------------------------- aydınlatma


async def aydinlatma_okundu_mu(db: AsyncSession, user_id: int) -> bool:
    return (
        await db.scalar(
            select(PdksAydinlatmaOkumasi.id).where(
                PdksAydinlatmaOkumasi.user_id == user_id,
                PdksAydinlatmaOkumasi.metin_surumu == AYDINLATMA_SURUMU,
            )
        )
    ) is not None


async def aydinlatma_oku(db: AsyncSession, user: User, an: datetime, ip: str | None) -> None:
    if await aydinlatma_okundu_mu(db, user.id):
        return
    db.add(
        PdksAydinlatmaOkumasi(user_id=user.id, metin_surumu=AYDINLATMA_SURUMU, okundu_at=an, ip=ip)
    )
    await db.flush()


# ---------------------------------------------------------------- basış


async def _ag_etiketi(db: AsyncSession, ip: str | None) -> str:
    aglar = await ayar_svc.get(db, "ofis_ag_listesi") or []
    if not aglar:
        return "BILINMIYOR"
    return "OFIS" if erisim_yeri.ag_icinde_mi(ip, list(aglar)) else "DIS"


async def _gun_kayitlari(db: AsyncSession, user_id: int, gun: date) -> list[PdksKaydi]:
    bas, bit = yerel_gun_araligi(gun)
    return list(
        await db.scalars(
            select(PdksKaydi)
            .where(
                PdksKaydi.user_id == user_id,
                PdksKaydi.an >= bas,
                PdksKaydi.an < bit,
                PdksKaydi.iptal_edildi.is_(False),
            )
            .order_by(PdksKaydi.an, PdksKaydi.id)
        )
    )


def yer_belirle(kapi: PdksKapisi, konum: KonumOkuma) -> tuple[str, int | None]:
    """Şirket içi mi: (etiket, kapıya uzaklık m). GPS sapması kişinin lehine sayılır."""
    if kapi.enlem is None or kapi.boylam is None:
        return "BILINMIYOR", None
    uzaklik = 1000 * mesafe_km(
        float(kapi.enlem),
        float(kapi.boylam),
        konum.enlem,  # type: ignore[arg-type]
        konum.boylam,  # type: ignore[arg-type]
    )
    pay = min(max(konum.dogruluk_m or 0, 0), EN_COK_SAPMA_PAYI_M)
    return ("SIRKET" if uzaklik <= kapi.yaricap_m + pay else "DIS"), round(uzaklik)


def sonraki_yon(kayitlar: list[PdksKaydi]) -> str:
    """Bugünkü son kayıt GİRİŞ ise sıradaki ÇIKIŞ, değilse GİRİŞ."""
    yonlu = [k for k in kayitlar if k.yon in ("GIRIS", "CIKIS")]
    return "CIKIS" if yonlu and yonlu[-1].yon == "GIRIS" else "GIRIS"


async def basis(
    db: AsyncSession,
    user: User,
    *,
    yon: str,
    an: datetime,
    ip: str | None,
    qr_metni: str | None = None,
    konum: KonumOkuma | None = None,
) -> PdksKaydi:
    """Düğme ya da kapı QR'ı ile giriş/çıkış. QR metni verilirse kaynak QR'dır."""
    if yon not in ("GIRIS", "CIKIS"):
        raise PdksHatasi("Yön giriş ya da çıkış olmalı.")
    if not user.is_active or user.account_id is not None:
        raise PdksHatasi("Giriş-çıkış kaydı yalnız çalışan personel içindir.", 403)
    if not await aydinlatma_okundu_mu(db, user.id):
        raise PdksHatasi(
            "İlk kayıttan önce aydınlatma metnini okuyun.", 409, neden="AYDINLATMA_GEREKLI"
        )

    kapi: PdksKapisi | None = None
    if qr_metni is not None:
        kapi = await db.scalar(
            select(PdksKapisi).where(PdksKapisi.qr_ozeti == qr_ozeti(qr_metni), PdksKapisi.aktif)
        )
        if kapi is None:
            raise PdksHatasi("Bu kapı kodu tanınmıyor. Kapıdaki PDKS QR'ını okutun.", 400)
        if konum is None or not konum.alindi:
            raise PdksHatasi(
                "Konum alınamadı, kayıt yapılmadı. Telefonunuzun konumunu açıp izin verin "
                "ve yeniden deneyin.",
                422,
                neden="KONUM_GEREKLI",
            )
        # Doğruluk bilinmiyorsa (ya da NaN) kaba sayılır.
        if konum.dogruluk_m is None or not 0 <= konum.dogruluk_m <= EN_KABA_DOGRULUK_M:
            raise PdksHatasi(
                "Konumunuz yeterince kesin değil, kayıt yapılmadı. Konum izninde "
                "“Kesin konum”u açın, pencereye ya da kapıya yaklaşıp yeniden deneyin.",
                422,
                neden="KONUM_KABA",
            )

    son = await db.scalar(
        select(PdksKaydi)
        .where(
            PdksKaydi.user_id == user.id,
            PdksKaydi.yon == yon,
            PdksKaydi.iptal_edildi.is_(False),
            PdksKaydi.an > an - timedelta(seconds=MUKERRER_SANIYE),
        )
        .limit(1)
    )
    if son is not None:
        saat = yerel_an(son.an).strftime("%H:%M")
        raise PdksHatasi(f"{YON_ADLARI[yon]} kaydınız {saat}'te zaten alındı.", 409)

    kayit = PdksKaydi(
        user_id=user.id,
        yon=yon,
        an=an,
        kaynak="QR" if kapi is not None else "DUGME",
        ag_etiketi=await _ag_etiketi(db, ip),
        ip=ip,
        kapi_id=kapi.id if kapi is not None else None,
        created_by=user.id,
        updated_by=user.id,
    )
    if konum is not None and konum.alindi:
        kayit.konum_durumu = "ALINDI"
        kayit.enlem = Decimal(str(round(konum.enlem, 6)))  # type: ignore[arg-type]
        kayit.boylam = Decimal(str(round(konum.boylam, 6)))  # type: ignore[arg-type]
        d = konum.dogruluk_m
        kayit.dogruluk_m = round(d) if d is not None and 0 <= d <= 1_000_000 else None
    elif konum is not None:
        kayit.konum_durumu = "ALINAMADI"
    if kapi is not None and konum is not None:
        kayit.yer_etiketi, kayit.uzaklik_m = yer_belirle(kapi, konum)
    db.add(kayit)
    await db.flush()
    await audit.log(
        db,
        "pdks_kayit",
        "basis",
        entity_id=kayit.id,
        new_value={"yon": yon, "kaynak": kayit.kaynak, "yer": kayit.yer_etiketi},
        user_id=user.id,
        ip=ip,
        is_personal_data=True,
    )
    return kayit


# ---------------------------------------------------------------- görünürlük


def gorebilir_mi(aktor: User, kisi: User) -> bool:
    """K5: kişi kendini, yöneticisi (org şeması) ekibini, İK hepsini görür."""
    return aktor.id == kisi.id or kisi.yonetici_id == aktor.id or aktor.has(IZIN)


# ---------------------------------------------------------------- özet


@dataclass(frozen=True)
class Mesai:
    baslangic: time
    bitis: time
    tolerans_dk: int


async def mesai(db: AsyncSession) -> Mesai:
    def _saat(v: str) -> time:
        s, d = v.split(":")
        return time(int(s), int(d))

    return Mesai(
        _saat(await ayar_svc.get(db, "pdks_mesai_baslangic")),
        _saat(await ayar_svc.get(db, "pdks_mesai_bitis")),
        int(await ayar_svc.get(db, "pdks_tolerans_dk")),
    )


def kayit_satiri(k: PdksKaydi, kapi_adlari: dict[int, str], *, koordinat: bool) -> dict[str, Any]:
    satir: dict[str, Any] = {
        "id": k.id,
        "yon": k.yon,
        "yon_adi": YON_ADLARI[k.yon],
        "an": k.an.isoformat(),
        "saat": yerel_an(k.an).strftime("%H:%M"),
        "kaynak": k.kaynak,
        "kaynak_adi": KAYNAK_ADLARI[k.kaynak],
        "kapi": kapi_adlari.get(k.kapi_id) if k.kapi_id else None,
        "yer_etiketi": k.yer_etiketi,
        "uzaklik_m": k.uzaklik_m,
        "konum_durumu": k.konum_durumu,
    }
    if koordinat and k.enlem is not None:
        satir["enlem"], satir["boylam"] = float(k.enlem), float(k.boylam)  # type: ignore[arg-type]
    return satir


def gun_ozeti(gun: date, kayitlar: list[PdksKaydi], m: Mesai, bugun: date) -> dict[str, Any]:
    girisler = [k for k in kayitlar if k.yon == "GIRIS"]
    cikislar = [k for k in kayitlar if k.yon == "CIKIS"]
    bilinmeyen = [k for k in kayitlar if k.yon == "BILINMIYOR"]
    # Cihaz yön vermiyorsa günün ilk okuması giriş, son okuması çıkış.
    ilk_giris = girisler[0].an if girisler else (bilinmeyen[0].an if bilinmeyen else None)
    son_cikis = (
        cikislar[-1].an if cikislar else (bilinmeyen[-1].an if len(bilinmeyen) > 1 else None)
    )
    if son_cikis is not None and ilk_giris is not None and son_cikis <= ilk_giris:
        son_cikis = None
    hafta_sonu = gun.weekday() >= 5
    gec_dk = 0
    if not kayitlar:
        durum = "HAFTA_SONU" if hafta_sonu else "KAYIT_YOK"
    elif hafta_sonu:
        durum = "MESAI_DISI"
    elif ilk_giris is None:
        durum = "GIRIS_YOK"
    else:
        baslangic = datetime.combine(gun, m.baslangic, tzinfo=YEREL)
        if ilk_giris > baslangic + timedelta(minutes=m.tolerans_dk):
            gec_dk = int((ilk_giris - baslangic).total_seconds() // 60)
        if son_cikis is None and gun < bugun:
            durum = "CIKIS_YOK"
        else:
            durum = "GEC" if gec_dk else "TAM"
    calisilan_dk = (
        int((son_cikis - ilk_giris).total_seconds() // 60) if ilk_giris and son_cikis else None
    )
    return {
        "gun": gun.isoformat(),
        "durum": durum,
        "durum_adi": DURUM_ADLARI[durum],
        "ilk_giris": yerel_an(ilk_giris).strftime("%H:%M") if ilk_giris else None,
        "son_cikis": yerel_an(son_cikis).strftime("%H:%M") if son_cikis else None,
        "gec_dk": gec_dk,
        "calisilan_dk": calisilan_dk,
        "sirket_disi_qr": any(k.yer_etiketi == "DIS" for k in kayitlar),
        "kayit_sayisi": len(kayitlar),
    }


async def _kapi_adlari(db: AsyncSession) -> dict[int, str]:
    return dict((await db.execute(select(PdksKapisi.id, PdksKapisi.ad))).all())  # type: ignore[arg-type]


async def bugun(db: AsyncSession, user: User, an: datetime) -> dict[str, Any]:
    gun = yerel_gun(an)
    kayitlar = await _gun_kayitlari(db, user.id, gun)
    adlar = await _kapi_adlari(db)
    return {
        "gun": gun.isoformat(),
        "takip_edilir": user.is_active and user.account_id is None,
        "sonraki_yon": sonraki_yon(kayitlar),
        "aydinlatma_okundu": await aydinlatma_okundu_mu(db, user.id),
        "kayitlar": [kayit_satiri(k, adlar, koordinat=False) for k in kayitlar],
        "ozet": gun_ozeti(gun, kayitlar, await mesai(db), gun),
    }


async def ay(
    db: AsyncSession, kisi: User, yil: int, ay_no: int, an: datetime, *, koordinat: bool
) -> dict[str, Any]:
    if not 1 <= ay_no <= 12 or not 2020 <= yil <= 2100:
        raise PdksHatasi("Geçersiz ay.")
    bugun_ = yerel_gun(an)
    ilk = date(yil, ay_no, 1)
    son = date(yil, ay_no, calendar.monthrange(yil, ay_no)[1])
    son = min(son, bugun_)
    if kisi.ise_giris_tarihi and ilk < kisi.ise_giris_tarihi:
        ilk = kisi.ise_giris_tarihi
    if kisi.ayrilis_tarihi and son > kisi.ayrilis_tarihi:
        son = kisi.ayrilis_tarihi
    m = await mesai(db)
    gunler: list[dict[str, Any]] = []
    if ilk <= son:
        bas, _ = yerel_gun_araligi(ilk)
        _, bit = yerel_gun_araligi(son)
        kayitlar = list(
            await db.scalars(
                select(PdksKaydi)
                .where(
                    and_(
                        PdksKaydi.user_id == kisi.id,
                        PdksKaydi.an >= bas,
                        PdksKaydi.an < bit,
                        PdksKaydi.iptal_edildi.is_(False),
                    )
                )
                .order_by(PdksKaydi.an, PdksKaydi.id)
            )
        )
        adlar = await _kapi_adlari(db)
        gune_gore: dict[date, list[PdksKaydi]] = {}
        for k in kayitlar:
            gune_gore.setdefault(yerel_gun(k.an), []).append(k)
        gun = son
        while gun >= ilk:  # en yeni gün üstte
            ozet = gun_ozeti(gun, gune_gore.get(gun, []), m, bugun_)
            ozet["kayitlar"] = [
                kayit_satiri(k, adlar, koordinat=koordinat) for k in gune_gore.get(gun, [])
            ]
            gunler.append(ozet)
            gun -= timedelta(days=1)
    sayac: dict[str, int] = {}
    for g in gunler:
        sayac[g["durum"]] = sayac.get(g["durum"], 0) + 1
    return {
        "kisi": {"id": kisi.id, "ad": kisi.full_name},
        "mesai": {
            "baslangic": m.baslangic.strftime("%H:%M"),
            "bitis": m.bitis.strftime("%H:%M"),
            "tolerans_dk": m.tolerans_dk,
        },
        "gunler": gunler,
        "sayac": sayac,
    }
