"""Servis işi cihazında cihaz tipi (2026-12-04 sahip isteği)

Kullanıcı isteği: "Ekipmanın yanında cihaz tipi de yazsın; cihaz tipini her
birim için yap." İş cihazına (`service_order_serials`) serbest metin cihaz tipi
eklenir (birime göre öneri listesi ekranda; listede olmayan elle yazılır).

YALNIZ EKLEME: nullable kolon; mevcut satırlar boş kalır. BEDEL / GERİ ALMA:
downgrade kolonu düşürür, girilen cihaz tipleri kaybolur.

Revision ID: fdb000000001
Revises: fda000000001
Create Date: 2026-12-04

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fdb000000001"
down_revision: str | None = "fda000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("service_order_serials", sa.Column("cihaz_tipi", sa.String(60), nullable=True))


def downgrade() -> None:
    op.drop_column("service_order_serials", "cihaz_tipi")
