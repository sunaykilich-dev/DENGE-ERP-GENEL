"""Servis işinde serisi henüz bilinmeyen cihaz satırı (2026-12-03 sahip kararı)

Kullanıcı isteği: bir cariye toplu bakım açılırken marka/model seçilip adet
yazılınca o kadar cihaz satırı açılsın; seri numaraları kapanışta personel
tarafından girilsin, seri girilmemiş cihaz varken iş kapatılamasın.

`service_order_serials.seri_no` / `seri_norm` NULL olabilir (= seri bekleniyor).
Seri METİN kuralı değişmez; boş metin yine yasak. İkisi birlikte NULL olur.
`uq_sos_aktif` (iş + seri_norm) NULL'ları çakıştırmaz.

BEDEL / GERİ ALMA: downgrade serisi girilmemiş aktif satırları pasifler
(removed_at) ve sütunları yeniden NOT NULL yapar — o satırlara geçici
"SERİ GİRİLMEDİ-<id>" metni yazılır ki pasif satır da kısıtı geçsin.

Revision ID: fcw000000001
Revises: fcv000000001
Create Date: 2026-12-03

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fcw000000001"
down_revision: str | None = "fcv000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_T = "service_order_serials"


def upgrade() -> None:
    op.alter_column(_T, "seri_no", existing_type=sa.String(200), nullable=True)
    op.alter_column(_T, "seri_norm", existing_type=sa.String(200), nullable=True)
    op.drop_constraint("ck_sos_seri_bos", _T, type_="check")
    op.create_check_constraint(
        "ck_sos_seri_bos", _T, "seri_no IS NULL OR length(trim(seri_no)) > 0"
    )
    op.create_check_constraint(
        "ck_sos_seri_birlikte", _T, "(seri_no IS NULL) = (seri_norm IS NULL)"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE service_order_serials SET "
        "seri_no = 'SERİ GİRİLMEDİ-' || id, seri_norm = 'SERI GIRILMEDI-' || id, "
        "is_active = false, removed_at = coalesce(removed_at, now()) "
        "WHERE seri_no IS NULL"
    )
    op.drop_constraint("ck_sos_seri_birlikte", _T, type_="check")
    op.drop_constraint("ck_sos_seri_bos", _T, type_="check")
    op.create_check_constraint("ck_sos_seri_bos", _T, "length(trim(seri_no)) > 0")
    op.alter_column(_T, "seri_norm", existing_type=sa.String(200), nullable=False)
    op.alter_column(_T, "seri_no", existing_type=sa.String(200), nullable=False)
