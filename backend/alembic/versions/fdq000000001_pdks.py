"""PDKS aşama 1 — basış kayıtları, kapı QR'ları, aydınlatma okumaları

Kararlar `.yerel_notlar/PDKS_KARARLAR_2026-12-16.md` (K1–K8).

- `pdks_kapilari`: kapıdaki QR'ın SHA-256 özeti + kapı adı. Metnin kendisi
  saklanmaz (fotoğrafı evden okutulsa bile kayıt "ofis ağı dışı" işaretlenir).
- `pdks_kayitlari`: her basış bir satır, değişmez. Kaynak DUGME / QR bugün;
  CIHAZ (kartlı cihaz ve bugünkü QR sisteminin aktarımı) örnek dosyalar gelince,
  DUZELTME aşama 2'de. `cihaz_kayit_anahtari` aynı dosyanın iki kez
  yüklenmesine karşı tekil.
- `pdks_aydinlatma_okumalari`: aydınlatma metni hangi sürümüyle ne zaman okundu.

Yeni izin `pdks.yonet`: IK (+ ADMIN) — kapı QR'ı tanıtır, herkesin devamını görür.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdq000000001"
down_revision = "fdp000000001"
branch_labels = None
depends_on = None

_YONLER = ("GIRIS", "CIKIS", "BILINMIYOR")
_KAYNAKLAR = ("CIHAZ", "QR", "DUGME", "DUZELTME")
_AG = ("OFIS", "DIS", "BILINMIYOR")
_KONUM = ("ALINDI", "ALINAMADI")
_IZIN = "pdks.yonet"


def _in(sutun: str, degerler: tuple[str, ...]) -> str:
    return f"{sutun} IN ({', '.join(repr(d) for d in degerler)})"


def _zaman_aktor() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="SET NULL")),
    ]


def upgrade() -> None:
    op.create_table(
        "pdks_kapilari",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("ad", sa.String(80), nullable=False),
        sa.Column("qr_ozeti", sa.String(64), nullable=False),
        sa.Column("aktif", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        *_zaman_aktor(),
        sa.UniqueConstraint("qr_ozeti", name="uq_pdks_kapi_qr_ozeti"),
    )

    op.create_table(
        "pdks_kayitlari",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("yon", sa.String(10), nullable=False),
        sa.Column("an", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kaynak", sa.String(10), nullable=False),
        sa.Column("cihaz_kayit_anahtari", sa.String(200)),
        sa.Column("ag_etiketi", sa.String(10), nullable=False),
        sa.Column("ip", sa.String(45)),
        sa.Column(
            "kapi_id", sa.BigInteger(), sa.ForeignKey("pdks_kapilari.id", ondelete="SET NULL")
        ),
        sa.Column("konum_durumu", sa.String(10)),
        sa.Column("enlem", sa.Numeric(9, 6)),
        sa.Column("boylam", sa.Numeric(9, 6)),
        sa.Column("dogruluk_m", sa.Integer()),
        sa.Column("iptal_edildi", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        *_zaman_aktor(),
        sa.CheckConstraint(_in("yon", _YONLER), name="ck_pdks_kayit_yon"),
        sa.CheckConstraint(_in("kaynak", _KAYNAKLAR), name="ck_pdks_kayit_kaynak"),
        sa.CheckConstraint(_in("ag_etiketi", _AG), name="ck_pdks_kayit_ag"),
        sa.CheckConstraint(
            "konum_durumu IS NULL OR " + _in("konum_durumu", _KONUM), name="ck_pdks_kayit_konum"
        ),
        sa.CheckConstraint(
            "(enlem IS NULL) = (boylam IS NULL) AND (enlem IS NULL OR konum_durumu = 'ALINDI')",
            name="ck_pdks_kayit_koordinat",
        ),
        sa.UniqueConstraint("cihaz_kayit_anahtari", name="uq_pdks_cihaz_kayit"),
    )
    op.create_index("ix_pdks_kayit_kisi_an", "pdks_kayitlari", ["user_id", "an"])

    op.create_table(
        "pdks_aydinlatma_okumalari",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column(
            "user_id",
            sa.BigInteger(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("metin_surumu", sa.String(20), nullable=False),
        sa.Column("okundu_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ip", sa.String(45)),
        sa.UniqueConstraint("user_id", "metin_surumu", name="uq_pdks_aydinlatma"),
    )

    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        {
            "k": _IZIN,
            "m": "PDKS",
            "a": "Kapı QR'ını tanıtır, bütün personelin giriş-çıkışını görür",
        },
    )
    for rol in ("IK", "ADMIN"):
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
    op.drop_table("pdks_aydinlatma_okumalari")
    op.drop_table("pdks_kayitlari")
    op.drop_table("pdks_kapilari")
