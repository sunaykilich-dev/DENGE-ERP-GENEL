"""Mesaiye geç kalma takibi (2026-12-28 Genel Müdür talimatı).

Kim takip edilir: çalışan, dış hesaba bağlı olmayan, muaf tutulmamış ve
PDKS'yi en az bir kez kullanmış personel. PDKS'yi hiç kullanmamış kişiye her
sabah "girişiniz yok" demek yanlış olurdu; onlar ekranda ayrıca listelenir.

O gün uyarı gitmez: hafta sonu, resmî tatil, onaylı izin, planlamada izin/eğitim
bloğu. Şirkette o gün HİÇ giriş yoksa kimseye uyarı gitmez (tanımlanmamış
tatil ya da kapıdaki sistem arızası herkese yanlış uyarı üretmesin).

Geç kalma = o günün ilk girişi mesai başlangıcı + toleranstan sonra. Girişi hiç
olmayan gün savunmaya SAYILMAZ: kayıt yokluğu geç kalma kanıtı değildir.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import IzinTalebi, MesaiMuafiyeti, PdksKaydi, ResmiTatil, User
from app.models.servis_planlama import ServiceUnavailability
from app.services import pdks, whatsapp
from app.services import settings as ayar_svc
from app.services.teknik_servis.yerel_zaman import YEREL, yerel_an, yerel_gun, yerel_gun_araligi

MODUL = "MESAI"
# 2. bildirim saatinden en çok bu kadar sonra hâlâ gönderilir.
SON_PENCERE = timedelta(hours=1)
# Tarihi her yıl aynı olan millî bayramlar; dinî bayramlar `resmi_tatiller`de.
SABIT_TATILLER = {
    (1, 1): "Yılbaşı",
    (4, 23): "Ulusal Egemenlik ve Çocuk Bayramı",
    (5, 1): "Emek ve Dayanışma Günü",
    (5, 19): "Atatürk'ü Anma, Gençlik ve Spor Bayramı",
    (7, 15): "Demokrasi ve Millî Birlik Günü",
    (8, 30): "Zafer Bayramı",
    (10, 29): "Cumhuriyet Bayramı",
}


def saat_ani(gun: date, saat: str) -> datetime:
    s, d = saat.split(":")
    return datetime(gun.year, gun.month, gun.day, int(s), int(d), tzinfo=YEREL)


@dataclass(frozen=True)
class Takvim:
    """Bir aralığın çalışma günleri ve kişi bazlı izinleri (tek seferde okunur)."""

    tatiller: frozenset[date]
    izinler: dict[int, frozenset[date]]

    def is_gunu(self, gun: date) -> bool:
        return (
            gun.weekday() < 5
            and (gun.month, gun.day) not in SABIT_TATILLER
            and gun not in self.tatiller
        )

    def calisir(self, user_id: int, gun: date) -> bool:
        return self.is_gunu(gun) and gun not in self.izinler.get(user_id, frozenset())


async def takvim(
    db: AsyncSession, ilk: date, son: date, user_idleri: list[int] | None = None
) -> Takvim:
    tatiller = frozenset(
        await db.scalars(select(ResmiTatil.gun).where(ResmiTatil.gun.between(ilk, son)))
    )
    izinler: dict[int, set[date]] = defaultdict(set)
    q = select(IzinTalebi.personel_id, IzinTalebi.baslangic, IzinTalebi.bitis).where(
        IzinTalebi.durum == "ONAYLANDI", IzinTalebi.baslangic <= son, IzinTalebi.bitis >= ilk
    )
    if user_idleri is not None:
        q = q.where(IzinTalebi.personel_id.in_(user_idleri))
    for kisi, bas, bit in await db.execute(q):
        gun = max(bas, ilk)
        while gun <= min(bit, son):
            izinler[kisi].add(gun)
            gun += timedelta(days=1)
    # Planlamadaki izin/eğitim bloğu mesai başlangıcını kapsıyorsa o gün sayılmaz.
    # OFIS bloğu sayılır: ofiste olan kişi girişini yapmalı.
    m = await pdks.mesai(db)
    q2 = select(
        ServiceUnavailability.user_id,
        ServiceUnavailability.starts_at,
        ServiceUnavailability.ends_at,
    ).where(
        ServiceUnavailability.is_deleted.is_(False),
        ServiceUnavailability.tur != "OFIS",
        ServiceUnavailability.starts_at < yerel_gun_araligi(son)[1],
        ServiceUnavailability.ends_at > yerel_gun_araligi(ilk)[0],
    )
    if user_idleri is not None:
        q2 = q2.where(ServiceUnavailability.user_id.in_(user_idleri))
    for kisi, bas_an, bit_an in await db.execute(q2):
        gun = max(yerel_gun(bas_an), ilk)
        while gun <= min(yerel_gun(bit_an), son):
            if bas_an <= datetime.combine(gun, m.baslangic, tzinfo=YEREL) < bit_an:
                izinler[kisi].add(gun)
            gun += timedelta(days=1)
    return Takvim(tatiller, {k: frozenset(v) for k, v in izinler.items()})


def _calisan_kosulu() -> tuple[Any, ...]:
    return (
        User.is_active.is_(True),
        User.ayrilis_tarihi.is_(None),
        User.account_id.is_(None),
    )


async def takip_edilenler(db: AsyncSession) -> list[User]:
    return list(
        await db.scalars(
            select(User)
            .where(
                *_calisan_kosulu(),
                ~exists().where(MesaiMuafiyeti.user_id == User.id),
                exists().where(PdksKaydi.user_id == User.id),
            )
            .order_by(User.full_name)
        )
    )


async def pdks_kullanmayanlar(db: AsyncSession) -> list[dict[str, Any]]:
    satirlar = await db.execute(
        select(User.id, User.full_name)
        .where(
            *_calisan_kosulu(),
            ~exists().where(MesaiMuafiyeti.user_id == User.id),
            ~exists().where(PdksKaydi.user_id == User.id),
        )
        .order_by(User.full_name)
    )
    return [{"id": i, "ad": ad} for i, ad in satirlar]


async def _kayitlar(
    db: AsyncSession, idler: list[int], ilk: date, son: date
) -> dict[tuple[int, date], list[PdksKaydi]]:
    sonuc: dict[tuple[int, date], list[PdksKaydi]] = defaultdict(list)
    for k in await db.scalars(
        select(PdksKaydi)
        .where(
            PdksKaydi.user_id.in_(idler),
            PdksKaydi.an >= yerel_gun_araligi(ilk)[0],
            PdksKaydi.an < yerel_gun_araligi(son)[1],
            PdksKaydi.iptal_edildi.is_(False),
        )
        .order_by(PdksKaydi.an, PdksKaydi.id)
    ):
        sonuc[(k.user_id, yerel_gun(k.an))].append(k)
    return sonuc


async def gec_gunler(
    db: AsyncSession, kisiler: list[User], ilk: date, son: date
) -> dict[int, list[dict[str, Any]]]:
    """Kişi → geç kaldığı iş günleri (eskiden yeniye): `{gun, giris, dk}`."""
    if not kisiler or ilk > son:
        return {}
    idler = [k.id for k in kisiler]
    m = await pdks.mesai(db)
    tkv = await takvim(db, ilk, son, idler)
    sonuc: dict[int, list[dict[str, Any]]] = {}
    for (kisi, gun), kayitlar in sorted((await _kayitlar(db, idler, ilk, son)).items()):
        ozet = pdks.gun_ozeti(gun, kayitlar, m, son)
        if ozet["gec_dk"] and tkv.calisir(kisi, gun):
            sonuc.setdefault(kisi, []).append(
                {"gun": gun.isoformat(), "giris": ozet["ilk_giris"], "dk": ozet["gec_dk"]}
            )
    return sonuc


async def takip_baslangici(db: AsyncSession) -> date | None:
    damga = await ayar_svc.get(db, "mesai_bildirim_baslangic")
    return yerel_gun(datetime.fromisoformat(damga)) if damga else None


async def gorev(db: AsyncSession, clock: Clock) -> str:
    simdi = clock.now()
    acik = await ayar_svc.get(db, "mesai_bildirim_acik")
    damga = await ayar_svc.get(db, "mesai_bildirim_baslangic")
    if bool(damga) != acik:
        await ayar_svc.set_many(
            db, {"mesai_bildirim_baslangic": simdi.isoformat() if acik else None}, None
        )
    if not acik:
        return "mesai bildirimi kapalı"

    bugun = yerel_gun(simdi)
    saat_1 = await ayar_svc.get(db, "mesai_bildirim_saat_1")
    saat_2 = await ayar_svc.get(db, "mesai_bildirim_saat_2")
    an_1, an_2 = saat_ani(bugun, saat_1), saat_ani(bugun, saat_2)
    if not an_1 <= simdi < an_2 + SON_PENCERE:
        return "bildirim saati değil"
    sira = 1 if simdi < an_2 else 2

    kisiler = await takip_edilenler(db)
    idler = [k.id for k in kisiler]
    tkv = await takvim(db, bugun, bugun, idler)
    if not tkv.is_gunu(bugun):
        return "iş günü değil"
    giris_var = await db.scalar(
        select(PdksKaydi.id)
        .where(PdksKaydi.an >= yerel_gun_araligi(bugun)[0], PdksKaydi.iptal_edildi.is_(False))
        .limit(1)
    )
    if giris_var is None:
        return "bugün hiç giriş kaydı yok, uyarı gönderilmedi"

    kayitlar = await _kayitlar(db, idler, bugun, bugun)
    m = await pdks.mesai(db)
    baslangic = m.baslangic.strftime("%H:%M")
    adet = 0
    for kisi in kisiler:
        if not tkv.calisir(kisi.id, bugun):
            continue
        if kisi.ise_giris_tarihi and kisi.ise_giris_tarihi > bugun:
            continue
        ozet = pdks.gun_ozeti(bugun, kayitlar.get((kisi.id, bugun), []), m, bugun)
        if ozet["ilk_giris"] is None:
            sablon = "denge_mesai_giris_yok"
            alanlar = [kisi.full_name, baslangic, yerel_an(simdi).strftime("%H:%M")]
        elif ozet["gec_dk"]:
            # Bugün "girişiniz yok" uyarısı alan kişiye girince ikinci mesaj gitmez.
            if sira == 2 and await _bugun_uyarildi(db, kisi.id, bugun):
                continue
            sablon = "denge_mesai_gec_giris"
            alanlar = [kisi.full_name, ozet["ilk_giris"], baslangic]
        else:
            continue
        adet += await whatsapp.ekle(
            db,
            kisi,
            modul=MODUL,
            sablon=sablon,
            parametreler=alanlar,
            anahtar=_anahtar(kisi.id, bugun, sira),
            an=simdi,
            gecerlilik=SON_PENCERE,
        )
    return f"{sira}. bildirim: {adet} kişi"


def _anahtar(user_id: int, gun: date, sira: int) -> str:
    return f"MESAI:{user_id}:{gun.isoformat()}:{sira}"


async def _bugun_uyarildi(db: AsyncSession, user_id: int, gun: date) -> bool:
    from app.models import WhatsappBildirimi

    return (
        await db.scalar(
            select(WhatsappBildirimi.id).where(
                WhatsappBildirimi.anahtar == _anahtar(user_id, gun, 1)
            )
        )
    ) is not None


async def ay_ozeti(db: AsyncSession, yil: int, ay: int, clock: Clock) -> dict[str, Any]:
    """İK ekranı: ayın geç kalanları (takip açılmadan önceki günler de görünür)."""
    bugun = yerel_gun(clock.now())
    ilk = date(yil, ay, 1)
    son = min((ilk + timedelta(days=32)).replace(day=1) - timedelta(days=1), bugun)
    kisiler = await takip_edilenler(db)
    gecler = await gec_gunler(db, kisiler, ilk, son)
    satirlar = [
        {
            "user_id": k.id,
            "ad": k.full_name,
            "gun_sayisi": len(gecler[k.id]),
            "toplam_dk": sum(g["dk"] for g in gecler[k.id]),
            "gunler": gecler[k.id],
        }
        for k in kisiler
        if k.id in gecler
    ]
    satirlar.sort(key=lambda s: (-s["gun_sayisi"], -s["toplam_dk"], s["ad"]))
    return {
        "satirlar": satirlar,
        "takip_edilen": len(kisiler),
        "pdks_kullanmayan": await pdks_kullanmayanlar(db),
        "numarasiz": [
            {"id": k.id, "ad": k.full_name}
            for k in kisiler
            if whatsapp.telefon_e164(k.is_cep) is None
        ],
        "esik": await ayar_svc.get(db, "mesai_savunma_esik_gun"),
    }
