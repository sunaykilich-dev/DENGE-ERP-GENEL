"""Bekleme nedeni "Dış servis"

2026-12-25 sahip isteği: işi askıya alırken "Dış servis" seçilir. Kod
(`DIS_SERVIS`) katalogda "Dış servis/üretici bekleniyor" adıyla vardı; ad
kısalır, pasife alınmışsa yeniden seçilebilir olur. Operasyonun kendi verdiği
ad korunur.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdv000000001"
down_revision = "fdu000000001"
branch_labels = None
depends_on = None

_ESKI = "Dış servis/üretici bekleniyor"
_YENI = "Dış servis"


def upgrade() -> None:
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO service_hold_reasons "
            "(kod, ad, sla_durdurur, aciklama_zorunlu, sadece_sistem, sira, is_active) "
            "VALUES ('DIS_SERVIS', :yeni, false, false, false, 70, true) "
            "ON CONFLICT (kod) DO UPDATE SET is_active = true, sadece_sistem = false, "
            "ad = CASE WHEN service_hold_reasons.ad = :eski THEN :yeni "
            "ELSE service_hold_reasons.ad END, "
            "version = service_hold_reasons.version + 1"
        ),
        {"eski": _ESKI, "yeni": _YENI},
    )


def downgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "UPDATE service_hold_reasons SET ad = :eski WHERE kod = 'DIS_SERVIS' AND ad = :yeni"
        ),
        {"eski": _ESKI, "yeni": _YENI},
    )
