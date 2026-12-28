"""Şirket aracı kullanım kuralları (2026-12-28 Genel Müdür talimatı).

Veri araç takip sisteminden gelir (`POST /api/arac-takip/veri`); ERP araca
bağlanmaz. Konumu yalnız kural hesabı için tutar:
- `arac_bildirim_acik` kapalıyken veri KABUL EDİLMEZ (gereksiz konum toplanmaz),
- ham kayıt `arac_veri_saklama_gun` sonunda silinir ve hiçbir ekranda
  listelenmez; ekranda yalnız ihlal satırı görünür.

Kurallar (araç + kural + gün başına TEK ihlal, tek mesaj):
- MESAI_SONRASI: hafta içi akşam saatinden sonra kullanım
- GECE: gece saatinden sabaha kadar (gece yarısından sonrası önceki güne yazılır)
- HAFTA_SONU: cumartesi belirlenen saatten sonra ve pazar bütün gün
- SEHIR_DISI: izinli iller / merkez çevresi dışında kullanım
- GUNLUK_KM: günlük toplam km sınırı

Son ikisi, önceden haber verilmişse (çıkış bildirimi ya da onaya gönderilmiş
servis görevlendirmesi) ihlal sayılmaz; saat kuralları yine işler.
"""

from __future__ import annotations

import math
import secrets
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.clock import Clock
from app.models import AracCikisBildirimi, AracIhlali, AracKullanimKaydi, User
from app.models.harcirah import ServisGorevlendirme, ServisGorevlendirmeKisisi
from app.models.servis_planlama import ServiceVehicle
from app.models.vehicle import plaka_anahtari
from app.services import audit, whatsapp
from app.services import settings as ayar_svc
from app.services.teknik_servis.yerel_zaman import yerel_an, yerel_gun, yerel_gun_araligi

IZIN = "arac_takip.yonet"
MODUL = "ARAC"
# Bundan eski veri ihlal olarak kaydedilir ama "şu an oluyor" gibi mesaj atılmaz.
MESAJ_TAZELIK = timedelta(hours=3)
GELECEK_PAYI = timedelta(minutes=5)
HAREKET_HIZI = 5  # km/s; altı GPS oynaması sayılır
CAPA_M = 50  # duran aracın GPS kayması km'ye eklenmesin
AZAMI_HIZ = 220  # km/s; üstü ölçüm hatasıdır, sayılmaz
IHLAL_SAKLAMA_GUN = 365
AZAMI_CIKIS_GUN = 31

TUR_ADLARI = {
    "MESAI_SONRASI": "Mesai sonrası kullanım",
    "GECE": "Gece kullanımı",
    "HAFTA_SONU": "Hafta sonu kullanımı",
    "SEHIR_DISI": "Şehir dışına çıkış",
    "GUNLUK_KM": "Günlük km sınırı aşıldı",
}


class AracTakipHatasi(ValueError):
    def __init__(self, mesaj: str, kod: int = 400) -> None:
        super().__init__(mesaj)
        self.kod = kod


@dataclass(frozen=True)
class Okuma:
    plaka: str
    an: datetime
    kontak: bool | None = None
    hiz: int | None = None
    enlem: float | None = None
    boylam: float | None = None
    km_sayaci: float | None = None
    il: str | None = None


# ---------------------------------------------------------------- saf kurallar


def kullanimda(kontak: bool | None, hiz: int | None) -> bool:
    if kontak is not None:
        return kontak
    return hiz is not None and hiz > HAREKET_HIZI


def saat_kurali(an: datetime, ayarlar: dict[str, Any]) -> tuple[str, date] | None:
    """Kullanım anının çiğnediği saat kuralı ve ait olduğu gün."""
    y = yerel_an(an)
    saat = y.strftime("%H:%M")
    gun = y.date()
    if saat < ayarlar["arac_sabah_saati"]:
        return "GECE", gun - timedelta(days=1)
    if saat >= ayarlar["arac_gece_saati"]:
        return "GECE", gun
    if gun.weekday() == 6 or (gun.weekday() == 5 and saat >= ayarlar["arac_cumartesi_saati"]):
        return "HAFTA_SONU", gun
    if gun.weekday() < 5 and saat >= ayarlar["arac_aksam_saati"]:
        return "MESAI_SONRASI", gun
    return None


def mesafe_km(e1: float, b1: float, e2: float, b2: float) -> float:
    f1, f2 = math.radians(e1), math.radians(e2)
    a = (
        math.sin((f2 - f1) / 2) ** 2
        + math.cos(f1) * math.cos(f2) * math.sin(math.radians(b2 - b1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def il_anahtari(il: str) -> str:
    return il.strip().replace("İ", "i").replace("I", "ı").lower()


def sehir_disi(k: AracKullanimKaydi, ayarlar: dict[str, Any]) -> str | None:
    """Şehir dışındaysa kısa açıklama. Ayar girilmemişse kural çalışmaz."""
    izinli = {il_anahtari(i) for i in ayarlar["arac_izinli_iller"]}
    if k.il and izinli:
        return f"{k.il} ilinde" if il_anahtari(k.il) not in izinli else None
    merkez = ayarlar["arac_merkez_enlem"], ayarlar["arac_merkez_boylam"]
    if k.enlem is None or k.boylam is None or None in merkez:
        return None
    uzaklik = mesafe_km(float(merkez[0]), float(merkez[1]), float(k.enlem), float(k.boylam))
    if uzaklik > ayarlar["arac_sehir_yaricap_km"]:
        return f"merkeze {uzaklik:.0f} km uzakta"
    return None


def _makul(km: float, sure: timedelta) -> bool:
    return km <= AZAMI_HIZ * max(sure.total_seconds(), 1) / 3600 + 1


def gunluk_km(kayitlar: Sequence[AracKullanimKaydi]) -> float:
    """Zaman sıralı kayıtların toplam yolu. Km sayacı varsa o, yoksa GPS."""
    sayacli = [k for k in kayitlar if k.km_sayaci is not None]
    if len(sayacli) >= 2:
        toplam = 0.0
        for a, b in zip(sayacli, sayacli[1:], strict=False):
            fark = float(b.km_sayaci - a.km_sayaci)  # type: ignore[operator]
            if fark > 0 and _makul(fark, b.an - a.an):
                toplam += fark
        return toplam
    toplam, capa = 0.0, None
    for k in kayitlar:
        if k.enlem is None or k.boylam is None:
            continue
        if capa is None:
            capa = k
            continue
        km = mesafe_km(float(capa.enlem), float(capa.boylam), float(k.enlem), float(k.boylam))
        if km * 1000 < CAPA_M:
            continue
        if _makul(km, k.an - capa.an):
            toplam += km
            capa = k
    return toplam


# ---------------------------------------------------------------- veri girişi


def anahtar_uygun(gelen: str | None, beklenen: str) -> bool:
    return bool(gelen and beklenen) and secrets.compare_digest(
        str(gelen).encode(), beklenen.encode()
    )


async def veri_al(db: AsyncSession, okumalar: Sequence[Okuma], clock: Clock) -> dict[str, Any]:
    ayarlar = await ayar_svc.get_all(db)
    if not ayarlar["arac_bildirim_acik"]:
        raise AracTakipHatasi("Araç kullanım takibi kapalı; veri kabul edilmiyor", 409)
    simdi = clock.now()
    en_eski = simdi - timedelta(days=ayarlar["arac_veri_saklama_gun"])
    anahtarlar = {plaka_anahtari(o.plaka) for o in okumalar}
    araclar = {
        a.plate_key: a
        for a in await db.scalars(
            select(ServiceVehicle).where(
                ServiceVehicle.plate_key.in_(anahtarlar),
                ServiceVehicle.is_deleted.is_(False),
                ServiceVehicle.is_active.is_(True),
            )
        )
    }
    bilinmeyen: set[str] = set()
    zaman_disi = 0
    satirlar: dict[tuple[int, datetime], dict[str, Any]] = {}
    for o in okumalar:
        arac = araclar.get(plaka_anahtari(o.plaka))
        if arac is None:
            bilinmeyen.add(o.plaka)
            continue
        if not en_eski <= o.an <= simdi + GELECEK_PAYI:
            zaman_disi += 1
            continue
        satirlar[(arac.id, o.an)] = {
            "service_vehicle_id": arac.id,
            "an": o.an,
            "kontak": o.kontak,
            "hiz": o.hiz,
            "enlem": o.enlem,
            "boylam": o.boylam,
            "km_sayaci": o.km_sayaci,
            "il": (o.il or "").strip() or None,
        }
    yeni: list[AracKullanimKaydi] = []
    if satirlar:
        yeni = list(
            await db.scalars(
                insert(AracKullanimKaydi)
                .values(list(satirlar.values()))
                .on_conflict_do_nothing(constraint="uq_arackul_arac_an")
                .returning(AracKullanimKaydi)
            )
        )
    ihlal = await _degerlendir(db, {a.id: a for a in araclar.values()}, yeni, ayarlar, simdi)
    return {
        "alinan": len(yeni),
        "tekrar": len(satirlar) - len(yeni),
        "zaman_disi": zaman_disi,
        "bilinmeyen_plakalar": sorted(bilinmeyen),
        "yeni_ihlal": ihlal,
    }


async def _degerlendir(
    db: AsyncSession,
    araclar: dict[int, ServiceVehicle],
    yeni: list[AracKullanimKaydi],
    ayarlar: dict[str, Any],
    simdi: datetime,
) -> int:
    adet = 0
    izinli: dict[tuple[int, date], bool] = {}
    gunler: dict[tuple[int, date], None] = {}
    for k in sorted(yeni, key=lambda k: k.an):
        arac = araclar[k.service_vehicle_id]
        gun = yerel_gun(k.an)
        gunler[(arac.id, gun)] = None
        if not kullanimda(k.kontak, k.hiz):
            continue
        if (saat := saat_kurali(k.an, ayarlar)) is not None:
            adet += await _ihlal_yaz(db, arac, saat[0], saat[1], k.an, "", ayarlar, simdi)
        yer = sehir_disi(k, ayarlar)
        if yer and not await _haber_verilmis(db, arac, gun, izinli):
            adet += await _ihlal_yaz(db, arac, "SEHIR_DISI", gun, k.an, yer, ayarlar, simdi)
    for arac_id, gun in gunler:
        arac = araclar[arac_id]
        bas, bit = yerel_gun_araligi(gun)
        kayitlar = list(
            await db.scalars(
                select(AracKullanimKaydi)
                .where(
                    AracKullanimKaydi.service_vehicle_id == arac_id,
                    AracKullanimKaydi.an >= bas,
                    AracKullanimKaydi.an < bit,
                )
                .order_by(AracKullanimKaydi.an)
            )
        )
        km = gunluk_km(kayitlar)
        if km > ayarlar["arac_gunluk_km_siniri"] and not await _haber_verilmis(
            db, arac, gun, izinli
        ):
            adet += await _ihlal_yaz(
                db, arac, "GUNLUK_KM", gun, kayitlar[-1].an,
                f"{km:.0f} km (sınır {ayarlar['arac_gunluk_km_siniri']} km)", ayarlar, simdi,
            )  # fmt: skip
    return adet


async def _haber_verilmis(
    db: AsyncSession, arac: ServiceVehicle, gun: date, bellek: dict[tuple[int, date], bool]
) -> bool:
    if (arac.id, gun) in bellek:
        return bellek[(arac.id, gun)]
    var = await db.scalar(
        select(AracCikisBildirimi.id)
        .where(
            AracCikisBildirimi.service_vehicle_id == arac.id,
            AracCikisBildirimi.baslangic <= gun,
            AracCikisBildirimi.bitis >= gun,
        )
        .limit(1)
    )
    if var is None and arac.assigned_user_id is not None:
        var = await db.scalar(
            select(ServisGorevlendirme.id)
            .join(
                ServisGorevlendirmeKisisi,
                ServisGorevlendirmeKisisi.gorevlendirme_id == ServisGorevlendirme.id,
            )
            .where(
                ServisGorevlendirmeKisisi.user_id == arac.assigned_user_id,
                ServisGorevlendirme.gidis_tarihi <= gun,
                ServisGorevlendirme.donus_tarihi >= gun,
                ServisGorevlendirme.durum != "TASLAK",
            )
            .limit(1)
        )
    bellek[(arac.id, gun)] = var is not None
    return var is not None


async def _yoneticiler(
    db: AsyncSession, kullanici: User | None, ayarlar: dict[str, Any]
) -> list[User]:
    idler = set(ayarlar["arac_bildirim_yonetici_idleri"])
    if kullanici is not None:
        if kullanici.yonetici_id:
            idler.add(kullanici.yonetici_id)
        idler.discard(kullanici.id)
    if not idler:
        return []
    return list(
        await db.scalars(
            select(User)
            .where(User.id.in_(idler), User.is_active.is_(True), User.ayrilis_tarihi.is_(None))
            .order_by(User.id)
        )
    )


async def _ihlal_yaz(
    db: AsyncSession, arac: ServiceVehicle, tur: str, gun: date, an: datetime,
    ek: str, ayarlar: dict[str, Any], simdi: datetime,
) -> bool:  # fmt: skip
    zaman = yerel_an(an).strftime("%d.%m.%Y %H:%M")
    ayrinti = f"{zaman}, {ek}" if ek else zaman
    kimlik = await db.scalar(
        insert(AracIhlali)
        .values(
            service_vehicle_id=arac.id,
            user_id=arac.assigned_user_id,
            tur=tur,
            gun=gun,
            an=an,
            ayrinti=ayrinti[:200],
        )
        .on_conflict_do_nothing(constraint="uq_aracihlal_gun")
        .returning(AracIhlali.id)
    )
    if kimlik is None:
        return False
    if simdi - an > MESAJ_TAZELIK:
        return True
    olay = f"{TUR_ADLARI[tur]} ({ayrinti})"
    kullanici = await db.get(User, arac.assigned_user_id) if arac.assigned_user_id else None
    if kullanici is not None and kullanici.is_active:
        await whatsapp.ekle(
            db, kullanici, modul=MODUL, sablon="denge_arac_kullanici",
            parametreler=[kullanici.full_name, arac.plate, olay],
            anahtar=f"ARAC:{kimlik}:{kullanici.id}", an=simdi, gecerlilik=MESAJ_TAZELIK,
        )  # fmt: skip
    for y in await _yoneticiler(db, kullanici, ayarlar):
        await whatsapp.ekle(
            db, y, modul=MODUL, sablon="denge_arac_yonetici",
            parametreler=[
                y.full_name, arac.plate, olay,
                kullanici.full_name if kullanici else "ortak araç",
            ],
            anahtar=f"ARAC:{kimlik}:{y.id}", an=simdi, gecerlilik=MESAJ_TAZELIK,
        )  # fmt: skip
    return True


async def temizle(db: AsyncSession, clock: Clock) -> int:
    gun = await ayar_svc.get(db, "arac_veri_saklama_gun")
    ham = await db.execute(
        delete(AracKullanimKaydi).where(AracKullanimKaydi.an < clock.now() - timedelta(days=gun))
    )
    await db.execute(
        delete(AracIhlali).where(AracIhlali.an < clock.now() - timedelta(days=IHLAL_SAKLAMA_GUN))
    )
    return ham.rowcount or 0


# ---------------------------------------------------------------- ekran


async def ihlaller(db: AsyncSession, aktor: User, ilk: date, son: date) -> list[dict[str, Any]]:
    """Kişi kendininkini, yönetici doğrudan bağlılarınınkini, izinli kişi hepsini görür."""
    q = (
        select(AracIhlali, ServiceVehicle.plate, User.full_name)
        .join(ServiceVehicle, ServiceVehicle.id == AracIhlali.service_vehicle_id)
        .outerjoin(User, User.id == AracIhlali.user_id)
        .where(AracIhlali.gun.between(ilk, son))
    )
    if not aktor.has(IZIN):
        q = q.where(or_(AracIhlali.user_id == aktor.id, User.yonetici_id == aktor.id))
    return [
        {
            "id": i.id,
            "plaka": plaka,
            "kisi": ad,
            "tur": i.tur,
            "tur_adi": TUR_ADLARI[i.tur],
            "gun": i.gun.isoformat(),
            "an": i.an.isoformat(),
            "ayrinti": i.ayrinti,
        }
        for i, plaka, ad in await db.execute(q.order_by(AracIhlali.an.desc()).limit(1000))
    ]


def _arac_kapsami(q: Any, aktor: User) -> Any:
    """Kendi aracım, ekibimin araçları ve ortak havuz (izinli kişiye hepsi)."""
    q = q.outerjoin(User, User.id == ServiceVehicle.assigned_user_id).where(
        ServiceVehicle.is_deleted.is_(False), ServiceVehicle.is_active.is_(True)
    )
    if not aktor.has(IZIN):
        q = q.where(
            or_(
                ServiceVehicle.assigned_user_id.is_(None),
                ServiceVehicle.assigned_user_id == aktor.id,
                User.yonetici_id == aktor.id,
            )
        )
    return q


async def araclar(db: AsyncSession, aktor: User) -> list[dict[str, Any]]:
    q = _arac_kapsami(select(ServiceVehicle.id, ServiceVehicle.plate, User.full_name), aktor)
    return [
        {"id": i, "plaka": p, "kisi": ad}
        for i, p, ad in await db.execute(q.order_by(ServiceVehicle.plate))
    ]


async def cikislar(db: AsyncSession, aktor: User) -> list[dict[str, Any]]:
    kapsam = _arac_kapsami(select(ServiceVehicle.id), aktor)
    bildiren = aliased(User)
    satirlar = await db.execute(
        select(AracCikisBildirimi, ServiceVehicle.plate, bildiren.full_name)
        .join(ServiceVehicle, ServiceVehicle.id == AracCikisBildirimi.service_vehicle_id)
        .outerjoin(bildiren, bildiren.id == AracCikisBildirimi.created_by)
        .where(AracCikisBildirimi.service_vehicle_id.in_(kapsam))
        .order_by(AracCikisBildirimi.baslangic.desc(), AracCikisBildirimi.id.desc())
        .limit(200)
    )
    return [
        {
            "id": c.id,
            "plaka": plaka,
            "bildiren": ad,
            "benim": c.created_by == aktor.id,
            "baslangic": c.baslangic.isoformat(),
            "bitis": c.bitis.isoformat(),
            "yer": c.yer,
            "neden": c.neden,
        }
        for c, plaka, ad in satirlar
    ]


async def cikis_ekle(
    db: AsyncSession, aktor: User, *, arac_id: int, baslangic: date, bitis: date,
    yer: str, neden: str, an: datetime, ip: str | None,
) -> AracCikisBildirimi:  # fmt: skip
    arac = await db.scalar(
        _arac_kapsami(select(ServiceVehicle), aktor).where(ServiceVehicle.id == arac_id)
    )
    if arac is None:
        raise AracTakipHatasi("Araç bulunamadı", 404)
    if bitis < baslangic or (bitis - baslangic).days >= AZAMI_CIKIS_GUN:
        raise AracTakipHatasi(f"Tarih aralığı en çok {AZAMI_CIKIS_GUN} gün olabilir.")
    # Geçmiş güne bildirim ihlali sonradan örterdi; yalnız kuralları yöneten düzeltebilir.
    if baslangic < yerel_gun(an) and not aktor.has(IZIN):
        raise AracTakipHatasi("Geçmiş gün için bildirim yapılamaz.")
    c = AracCikisBildirimi(
        service_vehicle_id=arac.id, baslangic=baslangic, bitis=bitis,
        yer=yer.strip(), neden=neden.strip(), created_by=aktor.id,
    )  # fmt: skip
    db.add(c)
    await db.flush()
    await audit.log(
        db, "arac_cikis_bildirimi", "ekle", entity_id=c.id,
        new_value={"plaka": arac.plate, "baslangic": baslangic.isoformat(),
                   "bitis": bitis.isoformat(), "yer": c.yer},
        user_id=aktor.id, ip=ip,
    )  # fmt: skip
    ayarlar = await ayar_svc.get_all(db)
    if ayarlar["arac_bildirim_acik"]:
        tarih = baslangic.strftime("%d.%m.%Y")
        if bitis != baslangic:
            tarih += bitis.strftime(" - %d.%m.%Y")
        kullanici = await db.get(User, arac.assigned_user_id) if arac.assigned_user_id else aktor
        for y in await _yoneticiler(db, kullanici, ayarlar):
            if y.id == aktor.id:
                continue
            await whatsapp.ekle(
                db, y, modul=MODUL, sablon="denge_arac_cikis",
                parametreler=[y.full_name, aktor.full_name, arac.plate, c.yer, tarih],
                anahtar=f"ARACCIKIS:{c.id}:{y.id}", an=an, gecerlilik=timedelta(hours=12),
            )  # fmt: skip
    return c


async def cikis_sil(
    db: AsyncSession, aktor: User, kimlik: int, *, an: datetime, ip: str | None
) -> None:
    c = await db.get(AracCikisBildirimi, kimlik)
    if c is None or not (aktor.has(IZIN) or c.created_by == aktor.id):
        raise AracTakipHatasi("Kayıt bulunamadı", 404)
    if c.baslangic < yerel_gun(an) and not aktor.has(IZIN):
        raise AracTakipHatasi("Başlamış bildirim silinemez.", 409)
    await audit.log(
        db, "arac_cikis_bildirimi", "sil", entity_id=c.id,
        old_value={"baslangic": c.baslangic.isoformat(), "yer": c.yer}, user_id=aktor.id, ip=ip,
    )  # fmt: skip
    await db.delete(c)


async def son_veri(db: AsyncSession) -> str | None:
    an = await db.scalar(
        select(AracKullanimKaydi.an).order_by(AracKullanimKaydi.an.desc()).limit(1)
    )
    return an.isoformat() if an else None
