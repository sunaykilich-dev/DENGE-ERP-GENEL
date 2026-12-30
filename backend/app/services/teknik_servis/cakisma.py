"""Plan çakışma motoru — tek kaynak (E02-15, E02-10, TS-045).

**Neden tek motor:** plan yazımı (`PUT /plan`, toplu plan, yeniden plan),
önizleme (`POST /kontrol`), takvim bayrakları, `cakismali` KPI'ı ve planlama
uyarısı aynı soruyu sorar: "bu kişi/araç bu aralıkta başka bir işte mi?".
Her biri kendi sorgusunu yazsaydı takvim bayrağı ile kayıt anındaki 409
ayrışırdı (bayrak yok ama kayıt reddediliyor ya da tersi).

Kurallar:

- **Birim kapsamını AŞAR, yanıt aşmaz** (E02 K-06): haberleşme işinde
  10:00–12:00'de olan kişi POC işinde 11:00'e yazılırsa çakışma yakalanır;
  ama çakışan iş kullanıcının kapsamı dışındaysa iş no ve müşteri dönmez
  (`maskeli=True`), yalnız tür, birim ve saat aralığı döner.
- Kişi kümesi yalnız `sahaya_gidiyor` üyelerdir: şef varsayılan olarak
  sorumludur, sahaya gitmez ve çakışmaya girmez (E02-10).
- Aynı ziyaretin işleri birbiriyle çakışmaz (birlikte gidilir).
- Saati belirsiz plan (`starts_at IS NULL`) çakışmaya girmez.
- Günlük plan (`duration_unit='GUN'`) başka işlerle çakışma VERMEZ: bir ekip
  aynı gün birden çok işe gider, her kayıtta gerekçe sorulması planlamayı
  tıkardı. Yalnız kişinin müsaitlik bloğuna (izin/eğitim ...) bakılır.
- Kapalı işlerin planı aday değildir (E02-23).
- Müsaitlik bloğu (`service_unavailability`) da çakışmadır (`MUSAITLIK`).
- 409 gövdesi `{detail, kod: 'PLAN_CAKISMA', cakismalar}`; `servis.planla`
  sahibi ≥10 karakter gerekçeyle geçer (E02 K-04).

**Eşzamanlılık:** iki şef aynı anda aynı kişiyi çakışan saate yazarsa ikisi
de "çakışma yok" görüp kaydedebilirdi. Yazmadan önce adayın değdiği her
İstanbul günü için transaction ölçekli advisory lock GÜN SIRALI alınır
(`gun_kilitleri`); ikinci istek birincinin commit'ini bekler, satırını görür
ve 409 alır. Süre 1440 dk'ya kadar çıktığından gece yarısını aşan plan iki
günü birden kilitler.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import and_, or_, select, text

from app.models import (
    ServiceOrder,
    ServicePlan,
    ServicePlanMember,
    ServiceUnavailability,
)
from app.models.teknik_servis import DURUM_GRUPLARI
from app.services.teknik_servis import kapsam
from app.services.teknik_servis.kancalar import ServisHatasi
from app.services.teknik_servis.yerel_zaman import yerel_an, yerel_gun, yerel_gun_araligi

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.models import User

CAKISMA_KODU = "PLAN_CAKISMA"
CAKISMA_TURLERI = ("KISI", "ARAC", "MUSAITLIK")
# Gerekçe en az bu kadar karakter: "ok", "." gibi geçiştirmeler kabul edilmez.
GEREKCE_ASGARI = 10
_KAPALI = tuple(sorted(DURUM_GRUPLARI["KAPALI"]))


@dataclass(frozen=True)
class Cakisma:
    """Tek çakışma. `maskeli` ise iş no / plan kimliği dönmez (kapsam dışı)."""

    tur: str  # KISI | ARAC | MUSAITLIK
    baslangic: datetime
    bitis: datetime
    user_id: int | None = None
    arac_id: int | None = None
    plan_id: int | None = None
    so_no: str | None = None
    birim: str | None = None
    maskeli: bool = False

    def sozluk(self) -> dict[str, Any]:
        d = asdict(self)
        d["baslangic"] = self.baslangic.isoformat()
        d["bitis"] = self.bitis.isoformat()
        bas, bit = yerel_an(self.baslangic), yerel_an(self.bitis)
        # Gün aşan aralıkta bitiş tarihi de yazılır ("10:00–09:00" yanıltırdı).
        d["saat_araligi"] = f"{bas:%d.%m.%Y %H:%M}–" + (
            f"{bit:%H:%M}" if bas.date() == bit.date() else f"{bit:%d.%m.%Y %H:%M}"
        )
        return d


class PlanCakismasi(ServisHatasi):
    """Çakışma → 409 + `cakismalar` listesi (gerekçeyle geçilebilir)."""

    def __init__(self, mesaj: str, cakismalar: Sequence[Cakisma]) -> None:
        super().__init__(mesaj)
        self.cakismalar = list(cakismalar)

    def govde(self) -> dict[str, Any]:
        return {
            "detail": str(self),
            "kod": CAKISMA_KODU,
            "cakismalar": [c.sozluk() for c in self.cakismalar],
        }


# --- Saf fonksiyonlar (DB'siz; unit testle sınanır) ----------------------------


def ortusur(a_bas: datetime, a_bit: datetime, b_bas: datetime, b_bit: datetime) -> bool:
    """Yarı açık aralıklar `[bas, bit)` örtüşüyor mu? Uç uca değmek çakışma değildir."""
    return a_bas < b_bit and b_bas < a_bit


@dataclass(frozen=True)
class Aday:
    """Takvim bayrağı için bellek içi plan özeti."""

    plan_id: int
    baslangic: datetime | None
    bitis: datetime | None
    visit_id: int | None
    sahadakiler: frozenset[int]
    arac_id: int | None


def ortusen_planlar(
    adaylar: Iterable[Aday], musaitlik: Iterable[tuple[int, datetime, datetime]] = ()
) -> set[int]:
    """Kişi, araç ya da müsaitlik bloğu yüzünden çakışan plan kimlikleri.

    Saati belirsiz plan aday değildir; aynı ziyaretteki iki plan birbirine
    çakışma vermez. `musaitlik`: `(user_id, bas, bit)` blokları.
    """
    zamanli = sorted(
        (a for a in adaylar if a.baslangic is not None and a.bitis is not None),
        key=lambda a: a.baslangic,
    )
    sonuc: set[int] = set()
    for i, a in enumerate(zamanli):
        for b in zamanli[i + 1 :]:
            if b.baslangic >= a.bitis:
                break  # sıralı: sonrakiler de başlamadan a bitmiş
            if a.visit_id is not None and a.visit_id == b.visit_id:
                continue
            ortak_kisi = a.sahadakiler & b.sahadakiler
            ortak_arac = a.arac_id is not None and a.arac_id == b.arac_id
            if (ortak_kisi or ortak_arac) and ortusur(a.baslangic, a.bitis, b.baslangic, b.bitis):
                sonuc.update((a.plan_id, b.plan_id))
    bloklar = list(musaitlik)
    for a in zamanli:
        for kisi, bas, bit in bloklar:
            if kisi in a.sahadakiler and ortusur(a.baslangic, a.bitis, bas, bit):
                sonuc.add(a.plan_id)
                break
    return sonuc


def dokunulan_gunler(
    baslangic: datetime | None,
    bitis: datetime | None,
    plan_gunu: date,
    son_gun: date | None = None,
) -> list[date]:
    """Advisory lock anahtar kümesi: aralığın değdiği bütün İstanbul günleri.

    Saati belirsiz plan yalnız kendi gününü, günlük plan `son_gun`'e kadar
    her günü kilitler. Bitiş anı yarı açık: tam gece yarısında biten plan
    ertesi günü kilitlemez.
    """
    if baslangic is None or bitis is None:
        gun_sayisi = ((son_gun or plan_gunu) - plan_gunu).days + 1
        return [plan_gunu + timedelta(days=i) for i in range(gun_sayisi)]
    ilk = yerel_gun(baslangic)
    son = yerel_gun(bitis - timedelta(microseconds=1))
    gunler = {plan_gunu}
    gun = ilk
    while gun <= son:
        gunler.add(gun)
        gun += timedelta(days=1)
    return sorted(gunler)


# --- Veritabanı ------------------------------------------------------------------


async def gun_kilitleri(db: AsyncSession, gunler: Iterable[date]) -> None:
    """Günleri SIRALI kilitler (deadlock önlemi); transaction bitince düşer."""
    for gun in sorted(set(gunler)):
        await db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:anahtar, 0))"),
            {"anahtar": f"servis_plan:{gun.isoformat()}"},
        )


async def _maskeli_mi(db: AsyncSession, goren: User, so: ServiceOrder) -> bool:
    return await kapsam.is_erisimi_yok_mu(db, goren, so)


async def cakismalari_bul(
    db: AsyncSession,
    user_idler: Sequence[int],
    baslangic: datetime | None,
    bitis: datetime | None,
    *,
    goren: User,
    arac_id: int | None = None,
    haric_plan_idler: Sequence[int] = (),
    haric_so_idler: Sequence[int] = (),
    visit_id: int | None = None,
    gunluk: bool = False,
) -> list[Cakisma]:
    """Aralıkta sahadaki kişilerle / araçla çakışan aktif planlar + müsaitlik.

    - `haric_plan_idler`: yeniden planlanan işlerin kendi (eski) planları.
    - `haric_so_idler`: aynı istekte birlikte planlanan işler (aynı ziyaret).
    - `visit_id`: aynı ziyaretin diğer planları çakışma sayılmaz.
    - `gunluk`: günlük plan; yalnız müsaitlik blokları aranır (başlık notu).
    Saat belirsizse (`baslangic is None`) boş liste döner.
    """
    if baslangic is None or bitis is None:
        return []
    kisiler = sorted(set(user_idler))
    if gunluk:
        return await _musaitlik_cakismalari(db, kisiler, baslangic, bitis)
    if not kisiler and arac_id is None:
        return []

    kaynak_kosullari = []
    if kisiler:
        kaynak_kosullari.append(
            ServicePlan.id.in_(
                select(ServicePlanMember.plan_id).where(
                    ServicePlanMember.user_id.in_(kisiler),
                    ServicePlanMember.sahaya_gidiyor.is_(True),
                )
            )
        )
    if arac_id is not None:
        kaynak_kosullari.append(ServicePlan.vehicle_id == arac_id)

    stmt = (
        select(ServicePlan, ServiceOrder)
        .join(ServiceOrder, ServiceOrder.id == ServicePlan.service_order_id)
        .where(
            ServicePlan.is_active.is_(True),
            ServicePlan.is_deleted.is_(False),
            ServicePlan.starts_at.is_not(None),
            ServicePlan.starts_at < bitis,
            ServicePlan.ends_at > baslangic,
            ServiceOrder.status.not_in(_KAPALI),
            or_(*kaynak_kosullari),
        )
        .order_by(ServicePlan.starts_at, ServicePlan.id)
    )
    if haric_plan_idler:
        stmt = stmt.where(ServicePlan.id.not_in(list(haric_plan_idler)))
    if haric_so_idler:
        stmt = stmt.where(ServicePlan.service_order_id.not_in(list(haric_so_idler)))
    if visit_id is not None:
        stmt = stmt.where(or_(ServicePlan.visit_id.is_(None), ServicePlan.visit_id != visit_id))

    satirlar = (await db.execute(stmt)).all()
    plan_idler = [p.id for p, _ in satirlar]
    uyeler: dict[int, set[int]] = {}
    if plan_idler and kisiler:
        for plan_id, uid in (
            await db.execute(
                select(ServicePlanMember.plan_id, ServicePlanMember.user_id).where(
                    ServicePlanMember.plan_id.in_(plan_idler),
                    ServicePlanMember.user_id.in_(kisiler),
                    ServicePlanMember.sahaya_gidiyor.is_(True),
                )
            )
        ).all():
            uyeler.setdefault(plan_id, set()).add(uid)

    sonuc: list[Cakisma] = []
    maske_onbellek: dict[int, bool] = {}
    for plan, so in satirlar:
        if so.id not in maske_onbellek:
            maske_onbellek[so.id] = await _maskeli_mi(db, goren, so)
        maskeli = maske_onbellek[so.id]
        ortak = dict(
            baslangic=plan.starts_at,
            bitis=plan.ends_at,
            plan_id=None if maskeli else plan.id,
            so_no=None if maskeli else so.so_no,
            birim=so.birim,
            maskeli=maskeli,
        )
        for uid in sorted(uyeler.get(plan.id, ())):
            sonuc.append(Cakisma(tur="KISI", user_id=uid, **ortak))
        if arac_id is not None and plan.vehicle_id == arac_id:
            sonuc.append(Cakisma(tur="ARAC", arac_id=arac_id, **ortak))

    sonuc.extend(await _musaitlik_cakismalari(db, kisiler, baslangic, bitis))
    return sonuc


async def _musaitlik_cakismalari(
    db: AsyncSession, kisiler: Sequence[int], baslangic: datetime, bitis: datetime
) -> list[Cakisma]:
    if not kisiler:
        return []
    bloklar = (
        await db.scalars(
            select(ServiceUnavailability)
            .where(
                ServiceUnavailability.user_id.in_(kisiler),
                ServiceUnavailability.is_deleted.is_(False),
                ServiceUnavailability.starts_at < bitis,
                ServiceUnavailability.ends_at > baslangic,
            )
            .order_by(ServiceUnavailability.starts_at, ServiceUnavailability.id)
        )
    ).all()
    # Bloğun türü/notu dönmez: izin nedeni kişisel veridir.
    return [
        Cakisma(tur="MUSAITLIK", user_id=b.user_id, baslangic=b.starts_at, bitis=b.ends_at)
        for b in bloklar
    ]


async def gunluk_planlar(
    db: AsyncSession, user_id: int, baslangic: datetime, bitis: datetime, *, goren: User
) -> list[Cakisma]:
    """Kişinin aralığa değen GÜNLÜK planları (müsaitlik bloğu eklenirken uyarı)."""
    ilk, son = yerel_gun(baslangic), yerel_gun(bitis - timedelta(microseconds=1))
    satirlar = (
        await db.execute(
            select(ServicePlan, ServiceOrder)
            .join(ServiceOrder, ServiceOrder.id == ServicePlan.service_order_id)
            .join(ServicePlanMember, ServicePlanMember.plan_id == ServicePlan.id)
            .where(
                ServicePlanMember.user_id == user_id,
                ServicePlanMember.sahaya_gidiyor.is_(True),
                ServicePlan.is_active.is_(True),
                ServicePlan.is_deleted.is_(False),
                ServicePlan.duration_unit == "GUN",
                ServicePlan.kapsar(ilk, son),
                ServiceOrder.status.not_in(_KAPALI),
            )
            .order_by(ServicePlan.plan_date, ServicePlan.id)
        )
    ).all()
    sonuc = []
    for plan, so in satirlar:
        maskeli = await _maskeli_mi(db, goren, so)
        bas, bit = gun_araligi(plan.plan_date, plan.son_gun)
        sonuc.append(
            Cakisma(
                tur="KISI",
                user_id=user_id,
                baslangic=bas,
                bitis=bit,
                plan_id=None if maskeli else plan.id,
                so_no=None if maskeli else so.so_no,
                birim=so.birim,
                maskeli=maskeli,
            )
        )
    return sonuc


def gun_araligi(ilk: date, son: date) -> tuple[datetime, datetime]:
    """Yerel `[ilk 00:00, son+1 00:00)` — günlük planın kapladığı süre."""
    return yerel_gun_araligi(ilk)[0], yerel_gun_araligi(son)[1]


async def aralik_bayraklari(db: AsyncSession, baslangic: datetime, bitis: datetime) -> set[int]:
    """Aralıktaki BÜTÜN birimlerin aktif planları arasında çakışan plan kimlikleri.

    Takvim bayrağı, `cakismali` KPI'ı ve uyarı bunu kullanır; birim süzgecinden
    bağımsızdır (bayrak, ekranda görünmeyen başka birimin işi yüzünden de
    yanar — E02-15 kabulü).
    """
    planlar = (
        await db.execute(
            select(
                ServicePlan.id,
                ServicePlan.starts_at,
                ServicePlan.ends_at,
                ServicePlan.visit_id,
                ServicePlan.vehicle_id,
                ServicePlan.plan_date,
                ServicePlan.end_date,
                ServicePlan.duration_unit,
            )
            .join(ServiceOrder, ServiceOrder.id == ServicePlan.service_order_id)
            .where(
                ServicePlan.is_active.is_(True),
                ServicePlan.is_deleted.is_(False),
                or_(
                    and_(
                        ServicePlan.starts_at.is_not(None),
                        ServicePlan.starts_at < bitis,
                        ServicePlan.ends_at > baslangic,
                    ),
                    and_(
                        ServicePlan.duration_unit == "GUN",
                        ServicePlan.kapsar(
                            yerel_gun(baslangic), yerel_gun(bitis - timedelta(microseconds=1))
                        ),
                    ),
                ),
                ServiceOrder.status.not_in(_KAPALI),
            )
        )
    ).all()
    if not planlar:
        return set()
    idler = [p.id for p in planlar]
    sahadakiler: dict[int, set[int]] = {}
    for plan_id, uid in (
        await db.execute(
            select(ServicePlanMember.plan_id, ServicePlanMember.user_id).where(
                ServicePlanMember.plan_id.in_(idler), ServicePlanMember.sahaya_gidiyor.is_(True)
            )
        )
    ).all():
        sahadakiler.setdefault(plan_id, set()).add(uid)
    adaylar = [
        Aday(
            plan_id=p.id,
            baslangic=p.starts_at,
            bitis=p.ends_at,
            visit_id=p.visit_id,
            sahadakiler=frozenset(sahadakiler.get(p.id, ())),
            arac_id=p.vehicle_id,
        )
        for p in planlar
        if p.duration_unit != "GUN"
    ]
    kisiler = sorted({u for s in sahadakiler.values() for u in s})
    bloklar: list[tuple[int, datetime, datetime]] = []
    if kisiler:
        bloklar = [
            (b.user_id, b.starts_at, b.ends_at)
            for b in (
                await db.execute(
                    select(
                        ServiceUnavailability.user_id,
                        ServiceUnavailability.starts_at,
                        ServiceUnavailability.ends_at,
                    ).where(
                        ServiceUnavailability.user_id.in_(kisiler),
                        ServiceUnavailability.is_deleted.is_(False),
                        and_(
                            ServiceUnavailability.starts_at < bitis,
                            ServiceUnavailability.ends_at > baslangic,
                        ),
                    )
                )
            ).all()
        ]
    sonuc = ortusen_planlar(adaylar, bloklar)
    # Günlük plan yalnız müsaitlik bloğuyla çakışır (kayıt anındaki 409 ile aynı kural).
    for p in planlar:
        if p.duration_unit != "GUN":
            continue
        bas, bit = gun_araligi(p.plan_date, p.end_date or p.plan_date)
        ekip = sahadakiler.get(p.id, set())
        if any(k in ekip and ortusur(bas, bit, b1, b2) for k, b1, b2 in bloklar):
            sonuc.add(p.id)
    return sonuc


def gerekce_gecerli_mi(gerekce: str | None) -> bool:
    return bool(gerekce) and len(gerekce.strip()) >= GEREKCE_ASGARI


__all__ = [
    "CAKISMA_KODU",
    "Aday",
    "Cakisma",
    "PlanCakismasi",
    "aralik_bayraklari",
    "cakismalari_bul",
    "dokunulan_gunler",
    "gerekce_gecerli_mi",
    "gun_araligi",
    "gun_kilitleri",
    "gunluk_planlar",
    "ortusen_planlar",
    "ortusur",
]
