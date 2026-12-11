"""Atölye: gerekli parçalar + Onarım bitti / İrsaliye-fatura durumları (2026-12-11).

Teklif aşaması: teşhiste girilen gerekli parçalar tablosu. Gönderim: usta
"Onarım bitti" (ONARIM_BITTI), muhasebe irsaliye/fatura (IRSALIYE_FATURA).

Revision ID: fdd000000001
Revises: fdc000000001
"""

import sqlalchemy as sa

from alembic import op

revision = "fdd000000001"
down_revision = "fdc000000001"
branch_labels = None
depends_on = None


_ESKI = (
    "KABUL_EDILDI", "TESHISTE", "ONAY_BEKLIYOR", "ONARIMDA", "PARCA_BEKLIYOR", "DIS_SERVISTE",
    "TEST_KONTROL", "TESLIME_HAZIR", "ONARILMADAN_IADE", "KARGOYA_VERILDI", "TESLIM_EDILDI",
    "IPTAL",
)  # fmt: skip
_YENI = _ESKI[:7] + ("ONARIM_BITTI", "IRSALIYE_FATURA") + _ESKI[7:]


def _durum_kisiti(durumlar: tuple[str, ...]) -> None:
    op.drop_constraint("ck_atolye_durum", "workshop_records", type_="check")
    liste = ", ".join(f"'{d}'" for d in durumlar)
    op.create_check_constraint("ck_atolye_durum", "workshop_records", f"status IN ({liste})")


_FATURA_ACIKLAMA = (
    "Onarımı biten atölye cihazının irsaliye/faturasını hazırlandı işaretler (muhasebe)"
)
# permissions.py ile aynı (2026-12-11 K4/K5); canlı rollere veriyle eklenir.
_ROL_IZINLERI = (
    ("SERVIS_OPERASYON", "teklif.gor"),
    ("SERVIS_OPERASYON", "teklif.yaz"),
    ("MUHASEBE_DESTEK", "atolye.gor"),
    ("MUHASEBE_DESTEK", "atolye.fatura"),
    ("FINANS_YONETICI", "atolye.gor"),
    ("FINANS_YONETICI", "atolye.fatura"),
)


def upgrade() -> None:
    _durum_kisiti(_YENI)
    op.create_table(
        "atolye_gerekli_parcalar",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "workshop_record_id",
            sa.BigInteger(),
            sa.ForeignKey("workshop_records.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "product_id",
            sa.BigInteger(),
            sa.ForeignKey("products.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("adet", sa.Integer(), nullable=False),
        sa.Column("notes", sa.String(300)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.CheckConstraint("adet > 0", name="ck_atolye_gerekli_parca_adet"),
    )
    op.create_index(
        "uq_atolye_gerekli_parca",
        "atolye_gerekli_parcalar",
        ["workshop_record_id", "product_id"],
        unique=True,
    )
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        {"k": "atolye.fatura", "m": "Atölye", "a": _FATURA_ACIKLAMA},
    )
    for rol, izin in _ROL_IZINLERI:
        baglanti.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_code) "
                "SELECT id, :k FROM roles WHERE code = :r ON CONFLICT DO NOTHING"
            ),
            {"k": izin, "r": rol},
        )


def downgrade() -> None:
    baglanti = op.get_bind()
    for rol, izin in _ROL_IZINLERI:
        if izin == "atolye.fatura":
            continue
        baglanti.execute(
            sa.text(
                "DELETE FROM role_permissions WHERE permission_code = :k "
                "AND role_id IN (SELECT id FROM roles WHERE code = :r)"
            ),
            {"k": izin, "r": rol},
        )
    for sql in (
        "DELETE FROM role_permissions WHERE permission_code = :k",
        "DELETE FROM user_permissions WHERE permission_code = :k",
        "DELETE FROM permissions WHERE code = :k",
    ):
        baglanti.execute(sa.text(sql), {"k": "atolye.fatura"})
    op.execute(
        "UPDATE workshop_records SET status = 'TESLIME_HAZIR' "
        "WHERE status IN ('ONARIM_BITTI', 'IRSALIYE_FATURA')"
    )
    _durum_kisiti(_ESKI)
    op.drop_index("uq_atolye_gerekli_parca", table_name="atolye_gerekli_parcalar")
    op.drop_table("atolye_gerekli_parcalar")
