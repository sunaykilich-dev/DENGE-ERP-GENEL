"""servis: harcırah onayı, avans ve gerçekleşen masraf (2026-12-21 kullanıcı kararı)

Görevlendirmeye durum (Taslak → Müdür onayında → Finans onayında → Onaylandı →
Masraf finansta → Kapandı) ve onay/ret/kapanış damgaları; kişi satırına avans,
masraf gönderimi, şef iadesi, gerçek gün ve kapanış ödemesi; personelin fişli
masrafları için `harcirah_masraflari`. Var olan görevlendirmeler Taslak olur.
Yeni izinler: `harcirah.onayla` (SERVIS_YONETICI), `harcirah.finans`
(FINANS_YONETICI, MUHASEBE_DESTEK); ADMIN ikisini de taşır.
Kararlar: `.yerel_notlar/HARCIRAH_KARARLAR_2026-12-16.md` (2. adım).
"""

import sqlalchemy as sa

from alembic import op

revision = "fds000000001"
down_revision = "fdr000000002"
branch_labels = None
depends_on = None

_DURUMLAR = (
    "('TASLAK', 'MUDUR_ONAYINDA', 'FINANS_ONAYINDA', 'ONAYLANDI', 'MASRAF_FINANSTA', 'KAPANDI')"
)


_IZINLER = {
    "harcirah.onayla": (
        "Görevlendirmeyi müdür olarak onaylar ya da gerekçeyle geri çevirir",
        ("SERVIS_YONETICI", "ADMIN"),
    ),
    "harcirah.finans": (
        "Görevlendirmeyi finans olarak onaylar; avans öder, masrafı kapatır ve öder",
        ("FINANS_YONETICI", "MUHASEBE_DESTEK", "ADMIN"),
    ),
}


def _kullanici(ad: str) -> sa.Column:
    return sa.Column(ad, sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL"))


def _zaman(ad: str) -> sa.Column:
    return sa.Column(ad, sa.DateTime(timezone=True))


def upgrade() -> None:
    t = "servis_gorevlendirmeleri"
    op.add_column(t, sa.Column("durum", sa.String(16), nullable=False, server_default="TASLAK"))
    op.create_check_constraint("ck_gorev_durum", t, f"durum IN {_DURUMLAR}")
    op.create_index("ix_servis_gorevlendirmeleri_durum", t, ["durum"])
    op.add_column(t, _zaman("onaya_gonderildi_at"))
    op.add_column(t, _kullanici("mudur_onaylayan_id"))
    op.add_column(t, _zaman("mudur_onay_at"))
    op.add_column(t, _kullanici("finans_onaylayan_id"))
    op.add_column(t, _zaman("finans_onay_at"))
    op.add_column(t, sa.Column("red_gerekcesi", sa.String(300)))
    op.add_column(t, sa.Column("red_adimi", sa.String(16)))
    op.add_column(t, _zaman("red_at"))
    op.add_column(t, _zaman("kapanisa_gonderildi_at"))
    op.add_column(t, _kullanici("kapatan_id"))
    op.add_column(t, _zaman("kapandi_at"))

    k = "servis_gorevlendirme_kisileri"
    op.add_column(k, sa.Column("avans_tutari", sa.Numeric(12, 2)))
    op.add_column(k, _zaman("avans_odendi_at"))
    op.add_column(k, _kullanici("avans_odeyen_id"))
    op.add_column(k, _zaman("masraf_gonderildi_at"))
    op.add_column(k, sa.Column("iade_notu", sa.String(300)))
    op.add_column(k, sa.Column("gercek_gun", sa.Integer))
    op.add_column(k, _zaman("odeme_at"))
    op.add_column(k, _kullanici("odeme_yapan_id"))

    op.create_table(
        "harcirah_masraflari",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "gorevlendirme_id",
            sa.BigInteger,
            sa.ForeignKey("servis_gorevlendirmeleri.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.BigInteger,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("kalem", sa.String(12), nullable=False),
        sa.Column("tarih", sa.Date, nullable=False),
        sa.Column("tutar", sa.Numeric(12, 2), nullable=False),
        sa.Column("aciklama", sa.String(300)),
        sa.Column("storage_path", sa.String(200), nullable=False),
        sa.Column("mime_type", sa.String(100), nullable=False),
        sa.Column("dosya_adi", sa.String(255), nullable=False),
        sa.Column("boyut", sa.Integer, nullable=False),
        sa.Column("red_gerekcesi", sa.String(300)),
        _kullanici("reddeden_id"),
        _zaman("reddedildi_at"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        _kullanici("created_by"),
        _kullanici("updated_by"),
        sa.CheckConstraint(
            "kalem IN ('KONAKLAMA', 'ULASIM', 'YAKIT', 'DIGER')", name="ck_harcirah_masraf_kalem"
        ),
        sa.CheckConstraint("tutar > 0", name="ck_harcirah_masraf_tutar"),
    )
    op.create_index(
        "ix_harcirah_masraf_gorev_kisi", "harcirah_masraflari", ["gorevlendirme_id", "user_id"]
    )

    baglanti = op.get_bind()
    for kod, (aciklama, roller) in _IZINLER.items():
        baglanti.execute(
            sa.text(
                "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"k": kod, "m": "Harcırah", "a": aciklama},
        )
        for rol in roller:
            baglanti.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_code) "
                    "SELECT id, :k FROM roles WHERE code = :r ON CONFLICT DO NOTHING"
                ),
                {"k": kod, "r": rol},
            )


def downgrade() -> None:
    baglanti = op.get_bind()
    for kod in _IZINLER:
        baglanti.execute(
            sa.text("DELETE FROM role_permissions WHERE permission_code = :k"), {"k": kod}
        )
        baglanti.execute(sa.text("DELETE FROM permissions WHERE code = :k"), {"k": kod})
    op.drop_table("harcirah_masraflari")
    k = "servis_gorevlendirme_kisileri"
    for c in (
        "odeme_yapan_id",
        "odeme_at",
        "gercek_gun",
        "iade_notu",
        "masraf_gonderildi_at",
        "avans_odeyen_id",
        "avans_odendi_at",
        "avans_tutari",
    ):
        op.drop_column(k, c)
    t = "servis_gorevlendirmeleri"
    op.drop_index("ix_servis_gorevlendirmeleri_durum", table_name=t)
    op.drop_constraint("ck_gorev_durum", t, type_="check")
    for c in (
        "kapandi_at",
        "kapatan_id",
        "kapanisa_gonderildi_at",
        "red_at",
        "red_adimi",
        "red_gerekcesi",
        "finans_onay_at",
        "finans_onaylayan_id",
        "mudur_onay_at",
        "mudur_onaylayan_id",
        "onaya_gonderildi_at",
        "durum",
    ):
        op.drop_column(t, c)
