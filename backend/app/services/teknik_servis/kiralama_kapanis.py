"""Haberleşme kiralaması: Hazırla, Kontrol edildi ve iki onaylı kapanış.

Kullanıcı kararı 2026-12-03 (`analiz/soru_formu/KARARLAR_2026-12-03_haberlesme_kiralama.md`).
Yalnız `ONAYLI_KAPANIS_BIRIMLERI` (HABERLESME) için; Güvenlik kiralaması
bugünkü gibi yürür. Altı aşama:

    Yeni kayıt (TALEP) → Hazırlanıyor → Teslim edildi (SEVK_EDILDI) →
    İade alındı (DEPOYA_ALINDI) → Kontrol edildi → [Onay bekliyor] → Kapandı

**Depo adetleri** hareket defterinden gelir, burada ayrıca yazılmaz: sevk
cihazı depodan düşüp KIRADA yapar, iade depoya KONTROLDE alır, kontrol
UYGUN'u HAZIR (yeniden kiralanabilir), EKSIK/ARIZALI'yı HAZIR_DEGIL yapar.

**Kontrol edildi:** bu kiralamadan dönüp hâlâ KONTROLDE olan seri cihaz ya da
kontrol edilmemiş toplu adet varsa geçilemez (409).

**Kapanış onayı (her kapanış onaylı):** "İşi tamamla" kaydı ONAY_BEKLIYOR
yapar. Sıra: önce kiralamanın biriminin takım lideri — mevcut "Saha ve
Operasyon Takım Lideri" rolü (`takim_lideri`; rol izinleri değiştirilmez) —
sonra teknik servis yöneticisi (`kiralama.kapanis_onay`); ikinci onay kaydı
kapatır. Birimde takım lideri yoksa gönderilemez (409). Onaylayan lider
`kapanis_lider_id`'ye yazılır; yönetici onayı aynı kişiden olamaz. Liderin
kendisi `kiralama.kapanis_onay` taşıyorsa tek onayı kapatır. Ret gerekçe
ister, kaydı Kontrol edildi'ye döndürür, lider onayını sıfırlar. Her adım
geçmişe olay yazar.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Select, func, select

from app.models import Rental, RentalAsset, RentalInventoryMovement, User
from app.models.servis_kiralama import ONAYLI_KAPANIS_BIRIMLERI
from app.services import audit
from app.services import uyarilar as genel_uyarilar
from app.services.teknik_servis import kiralama_tahsis as tahsis_svc
from app.services.teknik_servis import uyarilar as ts_uyarilar
from app.services.teknik_servis.kiralama_tahsis import (
    durum_ata,
    gecis_dogrula,
    olay_yaz,
)
from app.services.teknik_servis.kiralik_envanter import KiralamaHatasi, girdi
from app.services.teknik_servis.takim_lideri import (
    LIDER_ROL_ADI,
    LIDER_ROLU,
    takim_lideri_mi,
    takim_liderleri,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.clock import Clock

ENTITY = "rentals"
KAPANIS_ONAY_IZNI = "kiralama.kapanis_onay"


def onayli_kapanis_mi(kiralama: Rental) -> bool:
    return kiralama.birim in ONAYLI_KAPANIS_BIRIMLERI


# Makinede ortak duran ama yalnız bir akışa ait kenarlar (kartta gösterilmez).
_YALNIZ_HABERLESME = {("TALEP", "HAZIRLANIYOR"), ("DEPOYA_ALINDI", "KONTROL_EDILDI")}
_YALNIZ_HABERLESME |= {("KONTROL_EDILDI", "KAPANDI")}  # 2026-12-11: tek adımda kapanış
_HABERLESMEDE_YOK = {("TALEP", "PLANLANDI")}


def sonraki_durumlar(kiralama: Rental) -> list[str]:
    """Kartta gösterilen sonraki durumlar: makine kenarları birimin akışına göre süzülür."""
    from app.services.statemachine import KIRALAMA

    hab = onayli_kapanis_mi(kiralama)
    dislanan = _HABERLESMEDE_YOK if hab else _YALNIZ_HABERLESME
    return sorted(
        d for d in KIRALAMA.sonraki(kiralama.status) if (kiralama.status, d) not in dislanan
    )


def _haberlesme(kiralama: Rental) -> None:
    if not onayli_kapanis_mi(kiralama):
        raise KiralamaHatasi("Bu işlem yalnız Haberleşme kiralamasında kullanılır")


# --- Hazırla -----------------------------------------------------------------------


async def hazirla(db: AsyncSession, kiralama: Rental, *, user: User, clock: Clock) -> Rental:
    """Yeni kayıt (ya da eski planlanmış kayıt) → Hazırlanıyor.

    Planla ile aynı müsaitlik denetimi (yetmeyen adet 409); cihazlar sonra
    Tahsis ile bağlanır, depo adedi sevkte düşer.
    """
    _haberlesme(kiralama)
    gecis_dogrula(kiralama.status, "HAZIRLANIYOR")
    kalem_listesi = await tahsis_svc.kalemler(db, kiralama.id)
    if not kalem_listesi:
        raise girdi("Kalemi olmayan kiralama hazırlanamaz")
    istenen: dict[int, int] = {}
    for k in kalem_listesi:
        istenen[k.product_id] = istenen.get(k.product_id, 0) + k.qty
    await tahsis_svc.yeterlilik_dogrula(db, kiralama, istenen)
    onceki = durum_ata(kiralama, "HAZIRLANIYOR", user)
    await db.flush()
    await olay_yaz(
        db,
        kiralama,
        "DURUM",
        user=user,
        clock=clock,
        onceki_durum=onceki,
        yeni_durum="HAZIRLANIYOR",
    )
    return kiralama


# --- Kontrol -----------------------------------------------------------------------


def kontrol_bekleyen_sorgusu(kiralama_id: int) -> Select:
    """Bu kiralamadan iade alınıp hâlâ KONTROLDE duran seri cihazlar.

    Cihazın SON hareketi bu kiralamanın iadesi olmalı: iade sonrası başka
    işlem (transfer, başka kiralama) görmüş cihaz bu kiralamanın işi değildir.
    """
    m = RentalInventoryMovement
    son = (
        select(m.asset_id, func.max(m.id).label("son_id"))
        .where(m.asset_id.is_not(None))
        .group_by(m.asset_id)
        .subquery()
    )
    iade = (
        select(m.asset_id, m.id.label("iade_id"))
        .where(m.rental_id == kiralama_id, m.kind == "IADE", m.asset_id.is_not(None))
        .subquery()
    )
    return (
        select(RentalAsset)
        .join(iade, iade.c.asset_id == RentalAsset.id)
        .join(son, (son.c.asset_id == RentalAsset.id) & (son.c.son_id == iade.c.iade_id))
        .where(RentalAsset.durum == "KONTROLDE")
        .order_by(RentalAsset.serial_no)
    )


async def kontrol_bekleyen_toplu(db: AsyncSession, kiralama_id: int) -> int:
    """Toplu üründe iade alınan − bu kiralama adına kontrol edilen adet."""
    m = RentalInventoryMovement
    iade = await db.scalar(
        select(func.coalesce(func.sum(m.qty), 0)).where(
            m.rental_id == kiralama_id,
            m.kind == "IADE",
            m.asset_id.is_(None),
            m.to_durum == "KONTROLDE",
        )
    )
    kontrol = await db.scalar(
        select(func.coalesce(func.sum(m.qty), 0)).where(
            m.rental_id == kiralama_id,
            m.kind == "KONTROL",
            m.asset_id.is_(None),
            m.from_durum == "KONTROLDE",
        )
    )
    return max(int(iade or 0) - int(kontrol or 0), 0)


async def kontrol_tamamla(
    db: AsyncSession, kiralama: Rental, *, user: User, clock: Clock
) -> Rental:
    """İade alındı → Kontrol edildi; kontrol edilmemiş cihaz varsa 409."""
    _haberlesme(kiralama)
    gecis_dogrula(kiralama.status, "KONTROL_EDILDI")
    seri = len((await db.scalars(kontrol_bekleyen_sorgusu(kiralama.id))).all())
    toplu = await kontrol_bekleyen_toplu(db, kiralama.id)
    if seri or toplu:
        raise KiralamaHatasi(
            f"Kontrol edilmemiş {seri + toplu} adet cihaz var; önce dönüş kontrolünü kaydedin"
        )
    onceki = durum_ata(kiralama, "KONTROL_EDILDI", user)
    await db.flush()
    await olay_yaz(
        db,
        kiralama,
        "DURUM",
        user=user,
        clock=clock,
        onceki_durum=onceki,
        yeni_durum="KONTROL_EDILDI",
    )
    return kiralama


# --- Onay --------------------------------------------------------------------------


async def onaya_gonder(
    db: AsyncSession, kiralama: Rental, *, user: User, clock: Clock, ip: str | None = None
) -> Rental:
    """İşi tamamla: Kontrol edildi → Onay bekliyor; ilk onay birimin takım liderinde."""
    _haberlesme(kiralama)
    gecis_dogrula(kiralama.status, "ONAY_BEKLIYOR")
    tahsis_listesi = await tahsis_svc.tahsisler(db, kiralama.id)
    disarida = sum(tahsis_svc.disarida(t) for t in tahsis_listesi if t.durum == "AKTIF")
    if disarida > 0:
        raise KiralamaHatasi(f"Müşteride {disarida} adet cihaz var; iş tamamlanamaz")
    if not await takim_liderleri(db, kiralama.birim):
        raise KiralamaHatasi(
            f"Onaya gönderilemedi: bu birimde '{LIDER_ROL_ADI}' rolünde aktif kullanıcı yok"
        )
    kiralama.kapanis_lider_id = None
    kiralama.kapanis_lider_onay_at = None
    onceki = durum_ata(kiralama, "ONAY_BEKLIYOR", user)
    await db.flush()
    await olay_yaz(
        db,
        kiralama,
        "ONAY_ISTEK",
        user=user,
        clock=clock,
        onceki_durum=onceki,
        yeni_durum="ONAY_BEKLIYOR",
    )
    await audit.log(
        db,
        ENTITY,
        "kiralama.onaya_gonder",
        entity_id=kiralama.id,
        new_value={"status": "ONAY_BEKLIYOR"},
        user_id=user.id,
        ip=ip,
    )
    return kiralama


def _onay_bekliyor(kiralama: Rental) -> None:
    _haberlesme(kiralama)
    if kiralama.status != "ONAY_BEKLIYOR":
        raise KiralamaHatasi("Kiralama onay beklemiyor")


async def _kapat(
    db: AsyncSession, kiralama: Rental, *, user: User, clock: Clock, ip: str | None
) -> None:
    """Onaylı kapanış: sevk edilmemiş kalan tahsisler çözülür (kapat ile aynı)."""
    hareketler = await tahsis_svc.tahsisleri_coz(
        db, kiralama, user=user, clock=clock, note="Kapanışta sevk edilmeyen kalan çözüldü"
    )
    onceki = durum_ata(kiralama, "KAPANDI", user)
    kiralama.kapanis_at = clock.now()
    await db.flush()
    await olay_yaz(
        db,
        kiralama,
        "ONAY",
        user=user,
        clock=clock,
        alan="YONETICI",
        onceki_durum=onceki,
        yeni_durum="KAPANDI",
        yeni={"hareketler": hareketler} if hareketler else None,
    )
    await audit.log(
        db,
        ENTITY,
        "kiralama.kapat",
        entity_id=kiralama.id,
        new_value={"status": "KAPANDI", "onay": "YONETICI"},
        user_id=user.id,
        ip=ip,
    )


async def onayla(
    db: AsyncSession, kiralama: Rental, *, user: User, clock: Clock, ip: str | None = None
) -> Rental:
    """Sıradaki onayı verir: önce takım lideri, sonra TS yöneticisi (kapatır)."""
    _onay_bekliyor(kiralama)
    if kiralama.kapanis_lider_onay_at is None:
        if not takim_lideri_mi(user, kiralama.birim):
            raise KiralamaHatasi(
                f"Bu kayıt önce takım lideri ({LIDER_ROL_ADI}) onayını bekliyor", "YASAK"
            )
        kiralama.kapanis_lider_id = user.id
        kiralama.kapanis_lider_onay_at = clock.now()
        kiralama.updated_by = user.id
        await db.flush()
        await olay_yaz(
            db,
            kiralama,
            "ONAY",
            user=user,
            clock=clock,
            alan="LIDER",
            onceki_durum="ONAY_BEKLIYOR",
            yeni_durum="ONAY_BEKLIYOR",
        )
        await audit.log(
            db,
            ENTITY,
            "kiralama.lider_onay",
            entity_id=kiralama.id,
            new_value={"onay": "LIDER"},
            user_id=user.id,
            ip=ip,
        )
        # Lider aynı zamanda TS yöneticisiyse ikinci onayı kendisinden beklemek
        # anlamsız olur: tek onayı kaydı kapatır.
        if user.has(KAPANIS_ONAY_IZNI):
            await _kapat(db, kiralama, user=user, clock=clock, ip=ip)
        return kiralama
    if not user.has(KAPANIS_ONAY_IZNI):
        raise KiralamaHatasi(
            "Takım lideri onayladı; kapanışı teknik servis yöneticisi onaylar", "YASAK"
        )
    if user.id == kiralama.kapanis_lider_id:
        raise KiralamaHatasi("Takım lideri onayını veren kişi ikinci onayı veremez", "YASAK")
    await _kapat(db, kiralama, user=user, clock=clock, ip=ip)
    return kiralama


async def reddet(
    db: AsyncSession,
    kiralama: Rental,
    gerekce: str | None,
    *,
    user: User,
    clock: Clock,
    ip: str | None = None,
) -> Rental:
    """Onaycı reddeder: gerekçe zorunlu; kayıt Kontrol edildi'ye döner."""
    _onay_bekliyor(kiralama)
    gerekce = (gerekce or "").strip()
    if not gerekce:
        raise girdi("Ret gerekçesi zorunlu")
    lider_sirasi = kiralama.kapanis_lider_onay_at is None
    yetkili = takim_lideri_mi(user, kiralama.birim) if lider_sirasi else user.has(KAPANIS_ONAY_IZNI)
    if not yetkili:
        raise KiralamaHatasi("Bu kaydı yalnız sıradaki onaycı reddedebilir", "YASAK")
    onceki = durum_ata(kiralama, "KONTROL_EDILDI", user)
    kiralama.kapanis_lider_id = None
    kiralama.kapanis_lider_onay_at = None
    await db.flush()
    await olay_yaz(
        db,
        kiralama,
        "RED",
        user=user,
        clock=clock,
        alan="LIDER" if lider_sirasi else "YONETICI",
        onceki_durum=onceki,
        yeni_durum="KONTROL_EDILDI",
        gerekce=gerekce,
    )
    await audit.log(
        db,
        ENTITY,
        "kiralama.onay_red",
        entity_id=kiralama.id,
        new_value={"status": "KONTROL_EDILDI", "gerekce": gerekce[:500]},
        user_id=user.id,
        ip=ip,
    )
    return kiralama


def bekleyen_onay_kosulu(stmt: Select, user: User) -> Select:
    """Kullanıcının onayını bekleyen kiralamalar (lider sırası ya da yönetici sırası)."""
    from sqlalchemy import false

    lider = (
        Rental.kapanis_lider_onay_at.is_(None) & Rental.birim.in_(user.birim_kodlari)
        if user.role is not None and user.role.code == LIDER_ROLU
        else false()
    )
    if user.has(KAPANIS_ONAY_IZNI):
        lider = lider | (
            Rental.kapanis_lider_onay_at.is_not(None)
            & (Rental.kapanis_lider_id.is_distinct_from(user.id))
        )
    return stmt.where(Rental.status == "ONAY_BEKLIYOR", lider)


# --- Uyarı (zil) --------------------------------------------------------------------


async def kapanis_onay_uyarisi(
    db: AsyncSession, user: User, clock: Clock
) -> list[genel_uyarilar.Uyari]:
    """Onayını bekleyen Haberleşme kiralaması kapanışları."""
    from app.services.teknik_servis.kiralama import kiralama_kosulu

    stmt = bekleyen_onay_kosulu(kiralama_kosulu(select(func.count(Rental.id)), user), user)
    adet = int(await db.scalar(stmt) or 0)
    return [
        genel_uyarilar.Uyari(
            kod="kiralama.kapanis_onay",
            baslik="Onayınızı bekleyen kiralama kapanışı",
            adet=adet,
            yol="/kiralamalar?onayim=1",
            onem="uyari",
        )
    ]


ts_uyarilar.kaydet("kiralama", "kiralama.gor", kapanis_onay_uyarisi)
