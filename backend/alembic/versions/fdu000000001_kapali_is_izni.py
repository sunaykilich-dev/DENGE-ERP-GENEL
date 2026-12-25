"""İzin `servis.kapali_gor` — kapatılan işi saha takım lideri ve üstü görür

2026-12-25 sahip kararı: KAPATILDI iş teknisyenin listesinden çıkar. Kural
`app/permissions.py` ile aynıdır: `servis.gor` taşıyan rollere eklenir; saha,
atölye, operasyon ve depo rolleri ile yalnız kendi işlerini gören (KENDI_ISLERI)
özel roller hariç.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdu000000001"
down_revision = "fdt000000001"
branch_labels = None
depends_on = None

_IZIN = "servis.kapali_gor"
_GORMEYEN = (
    "SERVIS_TEKNISYEN",
    "SAHA_TEKNISYEN",
    "ATOLYE",
    "SAHA_SORUMLUSU",
    "SERVIS_OPERASYON",
    "SERVIS_DEPO",
)


def upgrade() -> None:
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        {
            "k": _IZIN,
            "m": "Teknik Servis",
            "a": "Kapatılan (KAPATILDI) servis işlerini görür; yoksa iş kapanınca listeden çıkar",
        },
    )
    baglanti.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_code) "
            "SELECT r.id, :k FROM roles r "
            "JOIN role_permissions rp ON rp.role_id = r.id "
            "AND rp.permission_code = 'servis.gor' "
            "WHERE r.code NOT IN :haric AND r.scope <> 'KENDI_ISLERI' "
            "ON CONFLICT DO NOTHING"
        ).bindparams(sa.bindparam("haric", expanding=True)),
        {"k": _IZIN, "haric": list(_GORMEYEN)},
    )


def downgrade() -> None:
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_code = :k"), {"k": _IZIN}
    )
    baglanti.execute(sa.text("DELETE FROM permissions WHERE code = :k"), {"k": _IZIN})
