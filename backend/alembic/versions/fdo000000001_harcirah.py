"""servis: saha personeli yol harcırahı (2026-12-16 kullanıcı kararı)

İl grupları + il eşleşmeleri, tarihli harcırah tarifesi (günlük, konaklama,
km), servis işinin görevlendirmesi ve kişi hesap satırları; personel kartına
harcırah kademesi. Başlangıç il grupları: Büyük iller (İstanbul, Ankara,
İzmir), Diğer iller (varsayılan), Yurt dışı. Tarife boş başlar; yönetici
girer. Ayrıntı: `app/models/harcirah.py`.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdo000000001"
down_revision = "fdn000000001"
branch_labels = None
depends_on = None


def _zaman() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def _aktor() -> list[sa.Column]:
    return [
        sa.Column("created_by", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.BigInteger, sa.ForeignKey("users.id", ondelete="SET NULL")),
    ]


def upgrade() -> None:
    op.add_column("users", sa.Column("harcirah_kademesi", sa.String(12)))
    op.create_check_constraint(
        "ck_users_harcirah_kademesi",
        "users",
        "harcirah_kademesi IS NULL OR harcirah_kademesi IN ('TEKNISYEN', 'SEF', 'MUHENDIS')",
    )

    op.create_table(
        "harcirah_il_gruplari",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("kod", sa.String(20), nullable=False, unique=True),
        sa.Column("ad", sa.String(60), nullable=False),
        sa.Column("sira", sa.Integer, nullable=False, server_default="0"),
        sa.Column("varsayilan", sa.Boolean, nullable=False, server_default=sa.false()),
        *_zaman(),
    )
    op.create_index(
        "uq_harcirah_il_grubu_varsayilan",
        "harcirah_il_gruplari",
        ["varsayilan"],
        unique=True,
        postgresql_where=sa.text("varsayilan"),
    )
    op.create_table(
        "harcirah_il_eslesmeleri",
        sa.Column("il", sa.String(60), primary_key=True),
        sa.Column(
            "grup_id",
            sa.BigInteger,
            sa.ForeignKey("harcirah_il_gruplari.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
    )
    op.create_table(
        "harcirah_tarifeleri",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("kalem", sa.String(12), nullable=False),
        sa.Column(
            "il_grubu_id",
            sa.BigInteger,
            sa.ForeignKey("harcirah_il_gruplari.id", ondelete="RESTRICT"),
        ),
        sa.Column("kademe", sa.String(12)),
        sa.Column("tutar", sa.Numeric(12, 2), nullable=False),
        sa.Column("valid_from", sa.Date, nullable=False),
        sa.Column("valid_to", sa.Date),
        sa.Column("gerekce", sa.String(300)),
        *_zaman(),
        *_aktor(),
        sa.CheckConstraint(
            "kalem IN ('GUNLUK', 'KONAKLAMA', 'KM')", name="ck_harcirah_tarife_kalem"
        ),
        sa.CheckConstraint(
            "kademe IS NULL OR kademe IN ('TEKNISYEN', 'SEF', 'MUHENDIS')",
            name="ck_harcirah_tarife_kademe",
        ),
        sa.CheckConstraint("tutar >= 0", name="ck_harcirah_tarife_tutar"),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from", name="ck_harcirah_tarife_aralik"
        ),
        sa.CheckConstraint(
            "(kalem = 'KM' AND il_grubu_id IS NULL AND kademe IS NULL)"
            " OR (kalem <> 'KM' AND il_grubu_id IS NOT NULL AND kademe IS NOT NULL)",
            name="ck_harcirah_tarife_anahtar",
        ),
    )
    op.create_index(
        "ix_harcirah_tarife_anahtar",
        "harcirah_tarifeleri",
        ["kalem", "il_grubu_id", "kademe", "valid_from"],
    )

    op.create_table(
        "servis_gorevlendirmeleri",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "service_order_id",
            sa.BigInteger,
            sa.ForeignKey("service_orders.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("il", sa.String(60), nullable=False),
        sa.Column("lokasyon_metni", sa.String(300)),
        sa.Column("gidis_tarihi", sa.Date, nullable=False),
        sa.Column("donus_tarihi", sa.Date, nullable=False),
        sa.Column("ulasim_turu", sa.String(14), nullable=False),
        sa.Column("arac_km", sa.Integer),
        sa.Column("bilet_tutari", sa.Numeric(12, 2)),
        sa.Column("diger_tutar", sa.Numeric(12, 2)),
        sa.Column("diger_notu", sa.String(300)),
        sa.Column("notlar", sa.Text),
        sa.Column(
            "il_grubu_id",
            sa.BigInteger,
            sa.ForeignKey("harcirah_il_gruplari.id", ondelete="SET NULL"),
        ),
        sa.Column("km_birim", sa.Numeric(12, 2)),
        sa.Column("ulasim_toplam", sa.Numeric(14, 2), nullable=False),
        sa.Column("toplam", sa.Numeric(14, 2), nullable=False),
        sa.Column("hesaplandi_at", sa.DateTime(timezone=True), nullable=False),
        *_zaman(),
        *_aktor(),
        sa.Column("version", sa.Integer, nullable=False, server_default="1"),
        sa.CheckConstraint("donus_tarihi >= gidis_tarihi", name="ck_gorev_tarih"),
        sa.CheckConstraint(
            "ulasim_turu IN ('SIRKET_ARACI', 'UCAK', 'OTOBUS', 'METRO', 'YOK')",
            name="ck_gorev_ulasim",
        ),
        sa.CheckConstraint("arac_km IS NULL OR arac_km >= 0", name="ck_gorev_km"),
        sa.CheckConstraint("bilet_tutari IS NULL OR bilet_tutari >= 0", name="ck_gorev_bilet"),
        sa.CheckConstraint("diger_tutar IS NULL OR diger_tutar >= 0", name="ck_gorev_diger"),
        sa.CheckConstraint(
            "diger_tutar IS NULL OR diger_tutar = 0 OR diger_notu IS NOT NULL",
            name="ck_gorev_diger_notu",
        ),
    )
    op.create_table(
        "servis_gorevlendirme_kisileri",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column(
            "gorevlendirme_id",
            sa.BigInteger,
            sa.ForeignKey("servis_gorevlendirmeleri.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        ),
        sa.Column(
            "user_id",
            sa.BigInteger,
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        ),
        sa.Column("kademe", sa.String(12), nullable=False),
        sa.Column("gun", sa.Integer, nullable=False),
        sa.Column("gece", sa.Integer, nullable=False),
        sa.Column("gunluk_birim", sa.Numeric(12, 2), nullable=False),
        sa.Column("konaklama_birim", sa.Numeric(12, 2), nullable=False),
        sa.Column("bilet", sa.Numeric(12, 2), nullable=False),
        sa.Column("toplam", sa.Numeric(14, 2), nullable=False),
        sa.CheckConstraint(
            "kademe IN ('TEKNISYEN', 'SEF', 'MUHENDIS')", name="ck_gorev_kisi_kademe"
        ),
        sa.UniqueConstraint("gorevlendirme_id", "user_id", name="uq_gorev_kisi"),
    )

    # Başlangıç il grupları (yönetici değiştirebilir).
    op.execute(
        "INSERT INTO harcirah_il_gruplari (kod, ad, sira, varsayilan) VALUES "
        "('BUYUK', 'Büyük iller', 1, false), "
        "('DIGER', 'Diğer iller', 2, true), "
        "('YURT_DISI', 'Yurt dışı', 3, false)"
    )
    op.execute(
        "INSERT INTO harcirah_il_eslesmeleri (il, grup_id) "
        "SELECT il, g.id FROM (VALUES ('İstanbul'), ('Ankara'), ('İzmir')) v(il) "
        "JOIN harcirah_il_gruplari g ON g.kod = 'BUYUK'"
    )
    op.execute(
        "INSERT INTO harcirah_il_eslesmeleri (il, grup_id) "
        "SELECT 'Yurt dışı', id FROM harcirah_il_gruplari WHERE kod = 'YURT_DISI'"
    )


def downgrade() -> None:
    op.drop_table("servis_gorevlendirme_kisileri")
    op.drop_table("servis_gorevlendirmeleri")
    op.drop_index("ix_harcirah_tarife_anahtar", table_name="harcirah_tarifeleri")
    op.drop_table("harcirah_tarifeleri")
    op.drop_table("harcirah_il_eslesmeleri")
    op.drop_index("uq_harcirah_il_grubu_varsayilan", table_name="harcirah_il_gruplari")
    op.drop_table("harcirah_il_gruplari")
    op.drop_constraint("ck_users_harcirah_kademesi", "users", type_="check")
    op.drop_column("users", "harcirah_kademesi")
