"""Ürün kodu çözümü (URUN_KODU_KARARLAR 2026-12-12, fdj000000001).

Bir ürünün üç tür kodu olabilir:

- `products.code`: ERP kodu (TÜR-MARKA-MODEL düzenine geçiyor, U1).
- `products.logo_kodu`: Logo'daki stok kartı kodu (U2); muhasebe dökümüne yazılır.
- `urun_eski_kodlari`: kartın eski kodu ya da birleşmeyle ona katılan mükerrer
  kartın kodu.

Excel ve eski dosyalar hâlâ eski kodu taşır. Kodla ürün arayan her yol bu
modülü kullanır ki eski kod da aynı karta düşsün; yeni kart açarken kodun bu
üç alandan hiçbirinde kullanılmadığı da burada denetlenir.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import ColumnElement, delete, or_, select

from app.models import Product, UrunEskiKodu

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


async def urun_bul(
    db: AsyncSession, kod: str | None, *, silinmis_dahil: bool = False
) -> Product | None:
    """Kodu sırasıyla ERP kodu, Logo kodu ve eski kod defterinde arar.

    `silinmis_dahil` yalnız ERP kodu adımında silinmiş kartı da kabul eder
    (kod tekilliği silinmiş kartları da kapsar; yeni kart açmadan önce bakılır).
    """
    kod = (kod or "").strip()
    if not kod:
        return None
    sorgu = select(Product).where(Product.code == kod)
    if not silinmis_dahil:
        sorgu = sorgu.where(Product.is_deleted.is_(False))
    urun = await db.scalar(sorgu)
    if urun is not None:
        return urun
    urun = await db.scalar(
        select(Product).where(Product.logo_kodu == kod, Product.is_deleted.is_(False))
    )
    if urun is not None:
        return urun
    return await db.scalar(
        select(Product)
        .join(UrunEskiKodu, UrunEskiKodu.product_id == Product.id)
        .where(UrunEskiKodu.kod == kod, Product.is_deleted.is_(False))
    )


async def urunler_bul(db: AsyncSession, kodlar: list[str]) -> dict[str, Product]:
    """Toplu `urun_bul`: verilen her kod için bulunan (silinmemiş) kart."""
    sonuc: dict[str, Product] = {}
    kalan = {k.strip() for k in kodlar if k and k.strip()}
    if not kalan:
        return sonuc
    for urun in await db.scalars(
        select(Product).where(Product.code.in_(kalan), Product.is_deleted.is_(False))
    ):
        sonuc[urun.code] = urun
    kalan -= sonuc.keys()
    if kalan:
        for urun in await db.scalars(
            select(Product).where(Product.logo_kodu.in_(kalan), Product.is_deleted.is_(False))
        ):
            sonuc[urun.logo_kodu or ""] = urun
        kalan -= sonuc.keys()
    if kalan:
        for kod, urun in await db.execute(
            select(UrunEskiKodu.kod, Product)
            .join(Product, Product.id == UrunEskiKodu.product_id)
            .where(UrunEskiKodu.kod.in_(kalan), Product.is_deleted.is_(False))
        ):
            sonuc[kod] = urun
    return sonuc


def kod_arama_kosulu(desen: str) -> ColumnElement[bool]:
    """Serbest aramada kod eşleşmesi: ERP kodu, Logo kodu ya da eski kod (ILIKE)."""
    return or_(
        Product.code.ilike(desen),
        Product.logo_kodu.ilike(desen),
        Product.id.in_(select(UrunEskiKodu.product_id).where(UrunEskiKodu.kod.ilike(desen))),
    )


async def kod_kullanimda(db: AsyncSession, kod: str, *, haric_id: int | None = None) -> bool:
    """Kod başka bir kartın ERP kodu, Logo kodu ya da eski kodu mu?

    Yeni kod eski bir kodla aynı olursa eski kodla gelen dosya yanlış karta
    düşerdi; bu yüzden üçüne birden bakılır.
    """
    kod = kod.strip()
    kosullar = [Product.code == kod, Product.logo_kodu == kod]
    sorgu = select(Product.id).where(or_(*kosullar))
    if haric_id is not None:
        sorgu = sorgu.where(Product.id != haric_id)
    if await db.scalar(sorgu.limit(1)) is not None:
        return True
    eski = select(UrunEskiKodu.id).where(UrunEskiKodu.kod == kod)
    if haric_id is not None:
        eski = eski.where(UrunEskiKodu.product_id != haric_id)
    return await db.scalar(eski.limit(1)) is not None


async def eski_kodlar(db: AsyncSession, urun_id: int) -> list[str]:
    """Kartın eski kodları ve ona katılan mükerrer kartların kodları."""
    return list(
        await db.scalars(
            select(UrunEskiKodu.kod)
            .where(UrunEskiKodu.product_id == urun_id)
            .order_by(UrunEskiKodu.created_at, UrunEskiKodu.id)
        )
    )


async def eski_kod_yaz(db: AsyncSession, urun_id: int, eski_kod: str, *, yeni_kod: str) -> None:
    """Kod değişiminde eski kodu deftere yazar (`KOD_DEGISIMI`).

    Kart kendi eski koduna geri dönerse o kodun defter satırı silinir (kod
    artık `products.code`'da; ikisinde birden durmasın).
    """
    await db.execute(
        delete(UrunEskiKodu).where(UrunEskiKodu.kod == yeni_kod, UrunEskiKodu.product_id == urun_id)
    )
    var = await db.scalar(select(UrunEskiKodu.id).where(UrunEskiKodu.kod == eski_kod))
    if var is None:
        db.add(UrunEskiKodu(kod=eski_kod, product_id=urun_id, neden="KOD_DEGISIMI"))
