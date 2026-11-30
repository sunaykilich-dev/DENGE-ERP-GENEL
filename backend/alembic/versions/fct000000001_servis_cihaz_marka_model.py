"""Servis işinde cihaz başına marka/model (2026-11-30 sahip isteği)

Yeni servis kaydındaki her cihaz kartında marka ve model açılır listeden
seçilir; listede olmayan için "Diğer" ile elle yazılır. Değer serbest
metindir (ekipman kütüğü `brand`/`model` ile aynı uzunluk); liste yalnız
seçim kolaylığıdır, CHECK yok.

Revision ID: fct000000001
Revises: fcs000000001
Create Date: 2026-11-30

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fct000000001"
down_revision: str | None = "fcs000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("service_order_serials", sa.Column("marka", sa.String(60)))
    op.add_column("service_order_serials", sa.Column("model", sa.String(80)))


def downgrade() -> None:
    op.drop_column("service_order_serials", "model")
    op.drop_column("service_order_serials", "marka")
