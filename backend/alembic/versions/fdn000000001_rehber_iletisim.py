"""şirket rehberi: dahili numara ve iş cep (2026-12-16 kullanıcı kararı R1)

Rehberde dahili + iş cep + e-posta görünür; kişisel cep rehbere girmez.
İki alan da boş başlar (uydurulmaz); İK kart düzenlemesinden ya da santral
listesinin Excel yüklemesinden doldurulur. Dahili yalnız rakam (2–6 hane),
iş cep 05XXXXXXXXX biçiminde saklanır (`services/rehber.py` normalleştirir).
"""

import sqlalchemy as sa

from alembic import op

revision = "fdn000000001"
down_revision = "fdm000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("dahili_no", sa.String(6), nullable=True))
    op.add_column("users", sa.Column("is_cep", sa.String(11), nullable=True))
    op.create_check_constraint(
        "ck_users_dahili_no", "users", "dahili_no IS NULL OR dahili_no ~ '^[0-9]{2,6}$'"
    )
    op.create_check_constraint(
        "ck_users_is_cep", "users", "is_cep IS NULL OR is_cep ~ '^05[0-9]{9}$'"
    )


def downgrade() -> None:
    op.drop_constraint("ck_users_is_cep", "users", type_="check")
    op.drop_constraint("ck_users_dahili_no", "users", type_="check")
    op.drop_column("users", "is_cep")
    op.drop_column("users", "dahili_no")
