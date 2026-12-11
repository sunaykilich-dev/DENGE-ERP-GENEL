"""Teklif: kısmi kabul — reddedilen servis işleri (2026-12-11 K6).

Toplu atölye teklifinde müşteri cihazların bir kısmını onaylayabilir;
reddedilen işler sürümde tutulur (gelir/kota/atölye onayı dışında kalır).
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY

from alembic import op

revision = "fde000000001"
down_revision = "fdd000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("quote_versions", sa.Column("reddedilen_isler", ARRAY(sa.BigInteger())))


def downgrade() -> None:
    op.drop_column("quote_versions", "reddedilen_isler")
