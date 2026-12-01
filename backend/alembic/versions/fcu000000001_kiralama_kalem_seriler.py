"""Kiralama kaleminde okutulan seri numaraları (2026-12-01 sahip isteği)

Yeni kiralama formunda barkod okuyucuyla okutulan seriler aynı kalemde
saklanır. Bu liste kalemin "istenen cihazları"dır; cihazı kiralamaya
bağlayan kayıt yine tahsistir (tahsis penceresi bu serileri önceden seçer).
Seri METİN; boş liste = okutma yok.

Revision ID: fcu000000001
Revises: fct000000001
Create Date: 2026-12-01

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "fcu000000001"
down_revision: str | None = "fct000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "rental_items",
        sa.Column(
            "seriler",
            postgresql.ARRAY(sa.String(200)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("rental_items", "seriler")
