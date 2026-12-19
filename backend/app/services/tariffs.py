"""Tarihli tarife çözümlemesi.

Brief §4.7: "Tarifeler tarihlidir (fiyat değişince eski işler eski fiyattan
hesaplanır)." Çözümleme İŞİN TAMAMLANMA TARİHİNE bakar, bugüne değil.

Öncelik önce MODEL, sonra NOKTA:
    (nokta, model) → (genel, model) → (nokta, tüm modeller) → (genel, tüm modeller)

Model fiyatı noktanın "tüm modeller" fiyatından önce gelir: genel tarifede
H20P'ye ayrı fiyat yazılmışsa, noktanın dashcam için anlaştığı tek fiyat
H20P'yi ezmemeli — "her model aynı fiyat" sorunu tam olarak buydu. Noktanın
o model için farklı bir fiyatı varsa noktaya özel model satırı açılır.

Model anahtarı ürün KODU değil ürün KİMLİĞİDİR (`urun:<id>`): ürün kodu
ürün kartından değiştirilebiliyor ve tarife sessizce düşmemeli.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PartnerTariff

HERHANGI = "*"
URUN_ONEKI = "urun:"


def urun_anahtari(product_id: int | None) -> str | None:
    return f"{URUN_ONEKI}{product_id}" if product_id else None


def anahtardan_urun(product_group: str) -> int | None:
    if product_group.startswith(URUN_ONEKI):
        try:
            return int(product_group[len(URUN_ONEKI) :])
        except ValueError:
            return None
    return None


async def tarife_bul(
    db: AsyncSession,
    *,
    partner_id: int | None,
    work_type: str,
    product_group: str | None,
    an: datetime,
) -> PartnerTariff | None:
    """O tarihte geçerli tarifeyi döndürür.

    Sıra: (nokta, model) → (genel, model) → (nokta, *) → (genel, *)
    `product_group` = `urun_anahtari(product_id)` ya da None.
    """
    gruplar = [g for g in (product_group, HERHANGI) if g]
    aday = (
        await db.scalars(
            select(PartnerTariff).where(
                or_(PartnerTariff.partner_id == partner_id, PartnerTariff.partner_id.is_(None)),
                PartnerTariff.work_type == work_type,
                PartnerTariff.product_group.in_(gruplar),
                PartnerTariff.valid_from <= an,
                or_(PartnerTariff.valid_to.is_(None), PartnerTariff.valid_to > an),
            )
        )
    ).all()
    if not aday:
        return None

    def oncelik(t: PartnerTariff) -> tuple[int, int]:
        return (
            gruplar.index(t.product_group) if t.product_group in gruplar else 99,
            0 if t.partner_id is not None else 1,
        )

    return min(aday, key=oncelik)


async def birim_fiyat(
    db: AsyncSession,
    *,
    partner_id: int | None,
    work_type: str,
    product_group: str | None,
    an: datetime,
) -> tuple[Decimal | None, str]:
    """(fiyat, kaynak). Tarife yoksa (None, 'YOK') — çağıran elle fiyat ister.

    Tarife BAĞLAYICI DEĞİLDİR: dönen fiyat yalnız öneridir, iş emri kaleminde
    elle değiştirilebilir. Gerçek veride aynı nokta + aynı iş tipinde
    250/350/400 TL var; tarifeyi zorlamak dökümü gerçek ödemeyle tutmaz
    hale getirirdi.
    """
    tarife = await tarife_bul(
        db, partner_id=partner_id, work_type=work_type, product_group=product_group, an=an
    )
    if tarife is None:
        return None, "YOK"
    return Decimal(str(tarife.unit_price)), "TARIFE"
