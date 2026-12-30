"""PDKS — QR kaydının yeri ofis ağından değil konumdan belirlenir

Kullanıcı kararı 2026-12-30: şirketin içinde mobil veri kullanan kişi ağa
bakınca "şirket dışı" görünüyordu. Kapıya konum ve yarıçap girilir; QR basışında
telefonun kapıya uzaklığı ölçülür ve kayda etiketiyle yazılır.

`yer_etiketi` yalnız QR kaydında dolar (SIRKET/DIS; kapının konumu
girilmemişse BILINMIYOR). Eski kayıtlar boş kalır: ağ etiketine dönülmez.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdy000000001"
down_revision = "fdx000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pdks_kapilari", sa.Column("enlem", sa.Numeric(9, 6)))
    op.add_column("pdks_kapilari", sa.Column("boylam", sa.Numeric(9, 6)))
    op.add_column(
        "pdks_kapilari",
        sa.Column("yaricap_m", sa.Integer, nullable=False, server_default=sa.text("150")),
    )
    op.create_check_constraint(
        "ck_pdks_kapi_koordinat",
        "pdks_kapilari",
        "(enlem IS NULL) = (boylam IS NULL)"
        " AND (enlem IS NULL OR (enlem BETWEEN -90 AND 90 AND boylam BETWEEN -180 AND 180))",
    )
    op.create_check_constraint(
        "ck_pdks_kapi_yaricap", "pdks_kapilari", "yaricap_m BETWEEN 50 AND 2000"
    )
    op.add_column("pdks_kayitlari", sa.Column("yer_etiketi", sa.String(10)))
    op.add_column("pdks_kayitlari", sa.Column("uzaklik_m", sa.Integer))
    op.create_check_constraint(
        "ck_pdks_kayit_yer",
        "pdks_kayitlari",
        "yer_etiketi IS NULL OR yer_etiketi IN ('SIRKET', 'DIS', 'BILINMIYOR')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_pdks_kayit_yer", "pdks_kayitlari", type_="check")
    op.drop_column("pdks_kayitlari", "uzaklik_m")
    op.drop_column("pdks_kayitlari", "yer_etiketi")
    op.drop_constraint("ck_pdks_kapi_yaricap", "pdks_kapilari", type_="check")
    op.drop_constraint("ck_pdks_kapi_koordinat", "pdks_kapilari", type_="check")
    op.drop_column("pdks_kapilari", "yaricap_m")
    op.drop_column("pdks_kapilari", "boylam")
    op.drop_column("pdks_kapilari", "enlem")
