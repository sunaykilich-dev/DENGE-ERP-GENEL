"""İzin `depo.tanim` — alt stok (alt depo) açma, `sistem.ayar` vermeden

2026-12-21 sahip isteği: Saha ve Operasyon Takım Lideri alt depo açabilsin
ama Parametreler/entegrasyon ayarlarını (`sistem.ayar`) görmesin. Bu izinle
yalnız kendi biriminde alt stok açılır ve düzenlenir; lokasyon tanımı yine
`sistem.ayar`. Varsayılan: ADMIN ve SAHA_OPERASYON_LIDERI.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdr000000002"
down_revision = "fdr000000001"
branch_labels = None
depends_on = None

_IZIN = "depo.tanim"


def upgrade() -> None:
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        {
            "k": _IZIN,
            "m": "Depo",
            "a": "Alt stok (alt depo) açar; adını, lokasyonunu ve aktifliğini değiştirir",
        },
    )
    for rol in ("ADMIN", "SAHA_OPERASYON_LIDERI"):
        baglanti.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_code) "
                "SELECT id, :k FROM roles WHERE code = :r ON CONFLICT DO NOTHING"
            ),
            {"k": _IZIN, "r": rol},
        )


def downgrade() -> None:
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_code = :k"), {"k": _IZIN}
    )
    baglanti.execute(sa.text("DELETE FROM permissions WHERE code = :k"), {"k": _IZIN})
