"""mesai uygulaması oturumu: sessions.istemci 'UYGULAMA' değerini de alır

Android mesai uygulaması 90 günlük ama yalnız mesai uçlarına açık oturum
kullanır (kullanıcı kararı, 30 Ara 2026).

Revision ID: fea000000001
Revises: fdyg00000001
"""

from collections.abc import Sequence

from alembic import op

revision: str = "fea000000001"
down_revision: str | None = "fdyg00000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_sessions_istemci", "sessions", type_="check")
    op.create_check_constraint(
        "ck_sessions_istemci", "sessions", "istemci IN ('MASAUSTU', 'MOBIL', 'UYGULAMA')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM sessions WHERE istemci = 'UYGULAMA'")
    op.drop_constraint("ck_sessions_istemci", "sessions", type_="check")
    op.create_check_constraint(
        "ck_sessions_istemci", "sessions", "istemci IN ('MASAUSTU', 'MOBIL')"
    )
