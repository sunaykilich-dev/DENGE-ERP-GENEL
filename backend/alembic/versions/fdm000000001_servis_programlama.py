"""servis: telsiz frekans programlama kaydı (2026-12-15 kullanıcı kararı)

`service_programlama`: Frekans Ayarlama işinin 1:1 laboratuvar kaydı
(sipariş, irsaliye, satış temsilcisi, çıkış tarihi, teslim alan, programlama
türü ve tarihi, telsiz başı iç maliyet USD, not). Maliyet yalnız
`maliyet.gor` sahibine döner. Ayrıntı: `app/models/servis_programlama.py`.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdm000000001"
down_revision = "fdl000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "service_programlama",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "service_order_id",
            sa.BigInteger,
            sa.ForeignKey("service_orders.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("siparis_id", sa.BigInteger, sa.ForeignKey("orders.id", ondelete="SET NULL")),
        sa.Column("siparis_no", sa.String(40)),
        sa.Column("irsaliye_no", sa.String(40)),
        sa.Column(
            "satis_temsilcisi_id", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")
        ),
        sa.Column("cikis_tarihi", sa.Date),
        sa.Column("teslim_alan", sa.String(120)),
        sa.Column("programlama_turu", sa.String(30), nullable=False),
        sa.Column("programlama_tarihi", sa.Date),
        sa.Column("birim_maliyet_usd", sa.Numeric(12, 2)),
        sa.Column("notlar", sa.Text),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.CheckConstraint(
            "programlama_turu IN ('YENI', 'YENIDEN', 'FREKANS_DEGISIKLIGI', 'ARIZA_SONRASI')",
            name="ck_programlama_turu",
        ),
        sa.CheckConstraint(
            "birim_maliyet_usd IS NULL OR birim_maliyet_usd >= 0", name="ck_programlama_maliyet"
        ),
    )


def downgrade() -> None:
    op.drop_table("service_programlama")
