"""personel zimmeti (İK ekleri 2026-12-16, kararlar Z1/Z2)

- `zimmet_kategorileri`: serbest kalemin türü (Telefon, Hat, Bilgisayar, Araç,
  Alet, Ölçü aleti, KKD/Kıyafet, Diğer); İK listeyi ayarlardan genişletir.
- `zimmet_teslimleri`: bir kişiye bir seferde verilenler = bir zimmet formu.
  Form "Bordro ve Belgeler" akışıyla ZIMMET türünde kişiye gider (`ik_belge_id`);
  kişinin onayı/itirazı oradaki değişmez olay zincirinde durur.
- `zimmetler`: teslimdeki her kalem; iadesi kalem kalem alınır.

`ik_gonderimler.tur` kısıtına ZIMMET eklenir (şablon türü DEĞİL).
Yeni izin `zimmet.yonet`: yalnız IK (2026-12-16 kullanıcı kararı; ADMIN hepsini taşır).
"""

import sqlalchemy as sa

from alembic import op

revision = "fdp000000001"
down_revision = "fdo000000001"
branch_labels = None
depends_on = None

_TURLER_ESKI = ("BORDRO", "FORM", "TALIMAT", "TAAHHUTNAME", "KVKK", "DIGER")
_TURLER_YENI = (*_TURLER_ESKI, "ZIMMET")
_IADE_DURUMLARI = ("SAGLAM", "HASARLI", "KAYIP")
_IZIN = "zimmet.yonet"
_IZIN_ROLLERI = ("IK",)
_KATEGORILER = (
    ("TELEFON", "Telefon", 10),
    ("HAT", "Hat (SIM)", 20),
    ("BILGISAYAR", "Bilgisayar / tablet", 30),
    ("ARAC", "Araç", 40),
    ("ALET", "Alet / alet çantası", 50),
    ("OLCU", "Ölçü aleti", 60),
    ("KKD", "KKD / iş kıyafeti", 70),
    ("DIGER", "Diğer", 99),
)


def _in(sutun: str, degerler: tuple[str, ...]) -> str:
    return f"{sutun} IN (" + ", ".join(f"'{d}'" for d in degerler) + ")"


def _zaman_aktor() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
    ]


def upgrade() -> None:
    op.drop_constraint("ck_ik_gonderim_tur", "ik_gonderimler", type_="check")
    op.create_check_constraint("ck_ik_gonderim_tur", "ik_gonderimler", _in("tur", _TURLER_YENI))

    op.create_table(
        "zimmet_kategorileri",
        sa.Column("kod", sa.String(20), primary_key=True),
        sa.Column("ad", sa.String(80), nullable=False),
        sa.Column("sira", sa.Integer(), server_default=sa.text("50"), nullable=False),
        sa.Column("aktif", sa.Boolean(), server_default=sa.text("true"), nullable=False),
    )
    op.bulk_insert(
        sa.table(
            "zimmet_kategorileri",
            sa.column("kod", sa.String),
            sa.column("ad", sa.String),
            sa.column("sira", sa.Integer),
        ),
        [{"kod": k, "ad": a, "sira": s} for k, a, s in _KATEGORILER],
    )

    op.create_table(
        "zimmet_teslimleri",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("teslim_tarihi", sa.Date(), nullable=False),
        sa.Column("aciklama", sa.Text()),
        sa.Column(
            "ik_belge_id", sa.BigInteger(), sa.ForeignKey("ik_belgeler.id", ondelete="SET NULL")
        ),
        *_zaman_aktor(),
    )
    op.create_index("ix_zimmet_teslim_kisi", "zimmet_teslimleri", ["user_id"])

    op.create_table(
        "zimmetler",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "teslim_id",
            sa.BigInteger(),
            sa.ForeignKey("zimmet_teslimleri.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "kategori_kod",
            sa.String(20),
            sa.ForeignKey("zimmet_kategorileri.kod", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("tanim", sa.String(200), nullable=False),
        sa.Column("seri_no", sa.String(100)),
        sa.Column("adet", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("deger", sa.Numeric(12, 2)),
        sa.Column("cihaz_id", sa.BigInteger(), sa.ForeignKey("devices.id", ondelete="SET NULL")),
        sa.Column("arac_id", sa.BigInteger(), sa.ForeignKey("vehicles.id", ondelete="SET NULL")),
        sa.Column("iade_tarihi", sa.Date()),
        sa.Column("iade_alan_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("iade_durumu", sa.String(10)),
        sa.Column("iade_notu", sa.Text()),
        *_zaman_aktor(),
        sa.CheckConstraint("adet >= 1", name="ck_zimmet_adet"),
        sa.CheckConstraint("deger IS NULL OR deger >= 0", name="ck_zimmet_deger"),
        sa.CheckConstraint(
            "iade_durumu IS NULL OR " + _in("iade_durumu", _IADE_DURUMLARI),
            name="ck_zimmet_iade_durumu",
        ),
        sa.CheckConstraint(
            "(iade_tarihi IS NULL) = (iade_durumu IS NULL)", name="ck_zimmet_iade_birlikte"
        ),
    )
    op.create_index("ix_zimmet_kisi_acik", "zimmetler", ["user_id", "iade_tarihi"])
    op.create_index("ix_zimmet_teslim", "zimmetler", ["teslim_id"])

    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        {
            "k": _IZIN,
            "m": "Personel Zimmeti",
            "a": "Personele zimmet verir, iade alır, bütün zimmetleri görür",
        },
    )
    for rol in _IZIN_ROLLERI:
        baglanti.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_code) "
                "SELECT id, :k FROM roles WHERE code = :r ON CONFLICT DO NOTHING"
            ),
            {"k": _IZIN, "r": rol},
        )
    baglanti.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_code) "
            "SELECT id, :k FROM roles WHERE code = 'ADMIN' ON CONFLICT DO NOTHING"
        ),
        {"k": _IZIN},
    )


def downgrade() -> None:
    baglanti = op.get_bind()
    baglanti.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_code = :k"), {"k": _IZIN}
    )
    baglanti.execute(sa.text("DELETE FROM permissions WHERE code = :k"), {"k": _IZIN})
    op.drop_table("zimmetler")
    op.drop_table("zimmet_teslimleri")
    op.drop_table("zimmet_kategorileri")
    op.drop_constraint("ck_ik_gonderim_tur", "ik_gonderimler", type_="check")
    op.create_check_constraint("ck_ik_gonderim_tur", "ik_gonderimler", _in("tur", _TURLER_ESKI))
