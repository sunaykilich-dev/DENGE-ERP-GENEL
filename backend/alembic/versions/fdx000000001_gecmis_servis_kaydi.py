"""Geçmiş servis kaydı: kâğıt formlardan aktarılan eski işler

2026-12-29 kullanıcı kararı. `gecmis_bilgi` doluysa iş kâğıt servis formundan
aktarılmıştır (gidişler, parçalar, formdaki notlar burada durur); NULL =
ERP'de açılmış iş. `is_emri_veren` iş emrini veren kişinin adıdır.
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "fdx000000001"
down_revision = "fdw000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("service_orders", sa.Column("gecmis_bilgi", JSONB(), nullable=True))
    op.add_column("service_orders", sa.Column("is_emri_veren", sa.String(120), nullable=True))
    op.create_check_constraint(
        "ck_so_gecmis_bilgi",
        "service_orders",
        "gecmis_bilgi IS NULL OR (jsonb_typeof(gecmis_bilgi) = 'object' "
        "AND source_system IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_so_gecmis_bilgi", "service_orders", type_="check")
    op.drop_column("service_orders", "is_emri_veren")
    op.drop_column("service_orders", "gecmis_bilgi")
