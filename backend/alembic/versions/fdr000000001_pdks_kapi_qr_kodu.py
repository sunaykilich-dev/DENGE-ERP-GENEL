"""PDKS — ERP'nin ürettiği kapı QR'ı (telefon kamerasıyla okutma)

Kapıya ERP adresini taşıyan yeni QR asılır:
`https://<erp>/pdks/okut?k=<qr_kodu>`. Telefonun kendi kamerası okuyunca ERP
açılır ve kişi tek dokunuşla giriş/çıkış yapar. Kod yeniden yazdırılabilsin
diye düz saklanır (kapıda zaten açıkta duran bir koddur, sır değildir);
eşleşme yine `qr_ozeti` üzerinden. Dışarıdan tanıtılan eski QR'larda boş kalır.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdr000000001"
down_revision = "fdq000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pdks_kapilari", sa.Column("qr_kodu", sa.String(40), nullable=True))
    op.create_unique_constraint("uq_pdks_kapi_qr_kodu", "pdks_kapilari", ["qr_kodu"])


def downgrade() -> None:
    op.drop_constraint("uq_pdks_kapi_qr_kodu", "pdks_kapilari", type_="unique")
    op.drop_column("pdks_kapilari", "qr_kodu")
