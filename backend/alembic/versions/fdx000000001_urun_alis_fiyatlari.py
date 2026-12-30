"""Ürünün alış ve bayi fiyatı (yalnız maliyet.gor).

Revision ID: fdx000000001
Revises: fdw000000001

`products`'a sütun EKLENMEZ: fdk/fdt adımları ürünü güncel ORM modeliyle okur;
aynı dağıtımda giden yeni bir ürün sütunu P.O.C. listesini sessizce atlatırdı.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdx000000001"
down_revision = "fdw000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "urun_alis_fiyatlari",
        sa.Column("product_id", sa.BigInteger(), primary_key=True),
        sa.Column("alis_fiyati", sa.Numeric(14, 4)),
        sa.Column("bayi_fiyati", sa.Numeric(14, 4)),
        sa.Column("currency", sa.String(3), server_default=sa.text("'TRY'"), nullable=False),
        *(
            sa.Column(
                ad, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
            )
            for ad in ("created_at", "updated_at")
        ),
        *(
            sa.Column(ad, sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL"))
            for ad in ("created_by", "updated_by")
        ),
        sa.ForeignKeyConstraint(
            ["product_id"], ["products.id"], name="fk_urun_alis_fiyati_urun", ondelete="CASCADE"
        ),
        sa.CheckConstraint("alis_fiyati IS NULL OR alis_fiyati >= 0", name="ck_urun_alis_fiyati"),
        sa.CheckConstraint("bayi_fiyati IS NULL OR bayi_fiyati >= 0", name="ck_urun_bayi_fiyati"),
        sa.CheckConstraint("currency IN ('TRY', 'USD', 'EUR')", name="ck_urun_alis_para_birimi"),
    )


def downgrade() -> None:
    op.drop_table("urun_alis_fiyatlari")
