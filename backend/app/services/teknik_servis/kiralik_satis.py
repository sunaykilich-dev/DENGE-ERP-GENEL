"""Kiralamada müşteriye satılan ürünler: faturalanacaklar listesi (2026-12-09).

Dönmeyen ürün kayıp değil de müşteriye fatura edilecekse İade al'da
"Müşteriye satıldı" seçilir (`kiralama_tahsis.iade_al`, sonuç `SATILDI`).
Satış hareket defterine yazılır: `kind=CIKIS`, `cikis_nedeni=CIHAZ_SATISI`,
`rental_id` dolu. Bu modül o hareketlerden faturalanacaklar listesini çıkarır
ve servis işlerinin Fatura Devri'yle aynı anlamda "faturaya iletildi"
işaretini (`KiralikSatisFaturasi`) yönetir. **Logo entegrasyonu değildir.**

- Ters çevrilmiş (aşama geri alınmış) satış listede görünmez.
- Faturaya iletilmiş satışın aşaması geri alınamaz (`iletilmis_hareketler`);
  önce işaret gerekçeyle kaldırılır.
- Kapsam: kiralamanın birimi (`kapsam_birim`, kiralama havuzu değil: fatura
  kiralama kaydına aittir).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import exists, select
from sqlalchemy.orm import aliased

from app.models import (
    Account,
    KiralikSatisFaturasi,
    Product,
    Rental,
    RentalAsset,
    RentalInventoryMovement,
    User,
)
from app.services import audit
from app.services.teknik_servis.kapsam import kapsam_birim
from app.services.teknik_servis.kiralik_envanter import KiralamaHatasi, bulunamadi, girdi

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.clock import Clock

ENTITY = "kiralik_satis"
DURUMLAR = ("BEKLEYEN", "ILETILEN")


@dataclass
class SatisSatiri:
    hareket_id: int
    tarih: datetime
    kiralama_id: int
    kiralama_no: str
    birim: str
    musteri_id: int
    musteri: str
    urun_kodu: str
    urun_adi: str
    seri: str | None
    adet: int
    not_: str | None
    iletildi_at: datetime | None
    iletildi_by: str | None


def _satis_kosulu():
    ters = aliased(RentalInventoryMovement)
    return (
        RentalInventoryMovement.kind == "CIKIS",
        RentalInventoryMovement.cikis_nedeni == "CIHAZ_SATISI",
        RentalInventoryMovement.rental_id.is_not(None),
        RentalInventoryMovement.reverses_id.is_(None),
        ~exists().where(ters.reverses_id == RentalInventoryMovement.id),
    )


async def liste(db: AsyncSession, user: User, durum: str = "BEKLEYEN") -> list[SatisSatiri]:
    if durum not in DURUMLAR:
        raise girdi(f"Bilinmeyen durum: {durum}")
    isaretleyen = aliased(User)
    stmt = (
        select(
            RentalInventoryMovement,
            Rental,
            Account.title,
            Product,
            RentalAsset.serial_no,
            KiralikSatisFaturasi,
            isaretleyen.full_name,
        )
        .join(Rental, Rental.id == RentalInventoryMovement.rental_id)
        .join(Account, Account.id == Rental.customer_id)
        .join(Product, Product.id == RentalInventoryMovement.product_id)
        .outerjoin(RentalAsset, RentalAsset.id == RentalInventoryMovement.asset_id)
        .outerjoin(
            KiralikSatisFaturasi,
            KiralikSatisFaturasi.hareket_id == RentalInventoryMovement.id,
        )
        .outerjoin(isaretleyen, isaretleyen.id == KiralikSatisFaturasi.iletildi_by)
        .where(*_satis_kosulu(), Rental.is_deleted.is_(False))
    )
    if durum == "BEKLEYEN":
        stmt = stmt.where(KiralikSatisFaturasi.hareket_id.is_(None))
    else:
        stmt = stmt.where(KiralikSatisFaturasi.hareket_id.is_not(None))
    stmt = kapsam_birim(stmt, user, Rental.birim, birimsiz_gorunur=False)
    stmt = stmt.order_by(RentalInventoryMovement.at.desc(), RentalInventoryMovement.id.desc())
    return [
        SatisSatiri(
            hareket_id=h.id,
            tarih=h.at,
            kiralama_id=r.id,
            kiralama_no=r.rental_no,
            birim=r.birim,
            musteri_id=r.customer_id,
            musteri=musteri,
            urun_kodu=p.code,
            urun_adi=p.name,
            seri=seri,
            adet=h.qty,
            not_=h.note,
            iletildi_at=f.iletildi_at if f else None,
            iletildi_by=ad if f else None,
        )
        for h, r, musteri, p, seri, f, ad in (await db.execute(stmt)).all()
    ]


async def _kapsamli_satislar(
    db: AsyncSession, user: User, idler: list[int]
) -> dict[int, RentalInventoryMovement]:
    stmt = (
        select(RentalInventoryMovement)
        .join(Rental, Rental.id == RentalInventoryMovement.rental_id)
        .where(RentalInventoryMovement.id.in_(idler), *_satis_kosulu())
    )
    stmt = kapsam_birim(stmt, user, Rental.birim, birimsiz_gorunur=False)
    return {h.id: h for h in (await db.scalars(stmt)).all()}


async def isaretle(
    db: AsyncSession, user: User, idler: list[int], *, clock: Clock, ip: str | None = None
) -> int:
    """Seçili satışları "faturaya iletildi" işaretler. Bütündür: biri kapsam
    dışı, satış değil ya da zaten işaretliyse hiçbiri yazılmaz (409)."""
    idler = sorted(set(idler))
    if not idler:
        raise girdi("İşaretlenecek satış seçilmedi")
    bulunan = await _kapsamli_satislar(db, user, idler)
    if eksik := [i for i in idler if i not in bulunan]:
        raise KiralamaHatasi(f"Satış bulunamadı ya da kapsam dışı: {eksik}")
    zaten = (
        await db.scalars(
            select(KiralikSatisFaturasi.hareket_id).where(
                KiralikSatisFaturasi.hareket_id.in_(idler)
            )
        )
    ).all()
    if zaten:
        raise KiralamaHatasi(f"Zaten faturaya iletilmiş: {sorted(zaten)}")
    an = clock.now()
    for i in idler:
        db.add(KiralikSatisFaturasi(hareket_id=i, iletildi_at=an, iletildi_by=user.id))
    await audit.log(
        db,
        ENTITY,
        "kiralik_satis.faturaya_ilet",
        new_value={"hareketler": idler},
        user_id=user.id,
        ip=ip,
    )
    await db.flush()
    return len(idler)


async def isareti_kaldir(
    db: AsyncSession, user: User, hareket_id: int, gerekce: str, *, ip: str | None = None
) -> None:
    gerekce = (gerekce or "").strip()
    if len(gerekce) < 5:
        raise girdi("Geri alma gerekçesi en az 5 karakter olmalı")
    if hareket_id not in await _kapsamli_satislar(db, user, [hareket_id]):
        raise bulunamadi("Satış bulunamadı")
    isaret = await db.get(KiralikSatisFaturasi, hareket_id)
    if isaret is None:
        raise KiralamaHatasi("Bu satış faturaya iletilmemiş")
    await db.delete(isaret)
    await audit.log(
        db,
        ENTITY,
        "kiralik_satis.isaret_geri_al",
        entity_id=hareket_id,
        old_value={"iletildi_at": isaret.iletildi_at.isoformat()},
        new_value={"gerekce": gerekce},
        user_id=user.id,
        ip=ip,
    )
    await db.flush()


async def iletilmis_hareketler(db: AsyncSession, hareket_idler: list[int]) -> list[int]:
    """Aşama geri alma için: bu hareketlerden faturaya iletilmiş olanlar."""
    if not hareket_idler:
        return []
    return list(
        (
            await db.scalars(
                select(KiralikSatisFaturasi.hareket_id).where(
                    KiralikSatisFaturasi.hareket_id.in_(hareket_idler)
                )
            )
        ).all()
    )
