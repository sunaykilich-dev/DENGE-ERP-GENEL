"""kiralama: müşteriye satılan ürün (iade yerine) ve faturaya iletildi işareti

2026-12-09 sahip isteği: kiralamadan dönmeyen ürün kayıp değil de müşteriye
fatura edilecekse İade al'da "Müşteriye satıldı" seçilir. Ürün envanterden
"Cihaz satışı" nedeniyle çıkar (hareket defteri, `kind=CIKIS`), tahsisin
`satis_adet` sayacı artar ve kiralama kapanabilir.

1. `rental_allocations.satis_adet` (0) ve `ck_rtahsis_iade` kısıtı yeniden:
   iade + kayıp + satış ≤ sevk.
2. `kiralik_satis_faturalari`: satış hareketinin "faturaya iletildi" işareti
   (defter ekleme-yalnız olduğu için ayrı tablo).

GERİ ALMA: satış adedi olan tahsis varsa durur (sayaç kaybolurdu).

Revision ID: fdc000000001
Revises: fdb000000001
Create Date: 2026-12-09

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fdc000000001"
down_revision: str | None = "fdb000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ESKI_KISIT = "iade_adet >= 0 AND kayip_adet >= 0 AND iade_adet + kayip_adet <= sevk_adet"
YENI_KISIT = (
    "iade_adet >= 0 AND kayip_adet >= 0 AND satis_adet >= 0 "
    "AND iade_adet + kayip_adet + satis_adet <= sevk_adet"
)


def upgrade() -> None:
    op.add_column(
        "rental_allocations",
        sa.Column("satis_adet", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.drop_constraint("ck_rtahsis_iade", "rental_allocations", type_="check")
    op.create_check_constraint("ck_rtahsis_iade", "rental_allocations", YENI_KISIT)
    op.create_table(
        "kiralik_satis_faturalari",
        sa.Column(
            "hareket_id",
            sa.BigInteger(),
            sa.ForeignKey("rental_inventory_movements.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("iletildi_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "iletildi_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")
        ),
    )


def downgrade() -> None:
    adet = (
        op.get_bind()
        .execute(sa.text("SELECT count(*) FROM rental_allocations WHERE satis_adet > 0"))
        .scalar()
    )
    if adet:
        raise RuntimeError(f"{adet} tahsiste satış adedi var; geri alınamaz")
    op.drop_table("kiralik_satis_faturalari")
    op.drop_constraint("ck_rtahsis_iade", "rental_allocations", type_="check")
    op.create_check_constraint("ck_rtahsis_iade", "rental_allocations", ESKI_KISIT)
    op.drop_column("rental_allocations", "satis_adet")
