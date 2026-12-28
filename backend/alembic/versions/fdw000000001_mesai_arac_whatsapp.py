"""Mesai ve araç kuralı bildirimleri (WhatsApp), savunma süreci

2026-12-28 Genel Müdür talimatı. Tabloların anlamı `app/models/bildirim.py`'de.

Mesai saati: talimat 08:45–18:30 diyor; PDKS varsayılanı 08:30–18:00'di.
Varsayılan kodda değişti; Parametreler'den ESKİ varsayılan aynen kaydedilmişse
o satır da güncellenir. Elle başka saat girilmişse dokunulmaz.

Yeni izinler:
- `arac_takip.yonet`: IK (+ ADMIN) — araç kuralları ve ihlaller.
- `savunma.fesih_onay`: yalnız ADMIN; Genel Müdür'e kişi istisnasıyla verilir.
"""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision = "fdw000000001"
down_revision = "fdv000000001"
branch_labels = None
depends_on = None

_BILDIRIM = (
    "BEKLIYOR",
    "GONDERILIYOR",
    "GONDERILDI",
    "HATA",
    "DENEME",
    "NUMARA_YOK",
    "SURESI_GECTI",
)
_SAVUNMA = ("BEKLIYOR", "VERILDI", "IMTINA", "GM_ONAYINDA", "FESIH_ONAYLANDI", "KAPATILDI")
_IHLAL = ("MESAI_SONRASI", "GECE", "HAFTA_SONU", "SEHIR_DISI", "GUNLUK_KM")
_IZINLER = {
    "arac_takip.yonet": (
        "Araç Takibi",
        "Araç kullanım kurallarını belirler, bütün kural ihlallerini görür",
        ("IK", "ADMIN"),
    ),
    "savunma.fesih_onay": (
        "Savunma",
        "Savunma sürecinin sonunda fesih önerisini onaylar ya da reddeder (Genel Müdür)",
        ("ADMIN",),
    ),
}
_SAATLER = (("pdks_mesai_baslangic", "08:30", "08:45"), ("pdks_mesai_bitis", "18:00", "18:30"))


def _in(sutun: str, degerler: tuple[str, ...]) -> str:
    return f"{sutun} IN ({', '.join(repr(d) for d in degerler)})"


def _an(ad: str, *, bos: bool = True) -> sa.Column:
    return sa.Column(ad, sa.DateTime(timezone=True), nullable=bos)


def _id() -> sa.Column:
    return sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True)


def _fk(ad: str, hedef: str, sil: str, *, bos: bool = False) -> sa.Column:
    return sa.Column(ad, sa.BigInteger(), sa.ForeignKey(f"{hedef}.id", ondelete=sil), nullable=bos)


def _zaman() -> list[sa.Column]:
    return [
        sa.Column(ad, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False)
        for ad in ("created_at", "updated_at")
    ]


def _aktor() -> list[sa.Column]:
    return [_fk(ad, "users", "SET NULL", bos=True) for ad in ("created_by", "updated_by")]


def upgrade() -> None:
    op.create_table(
        "whatsapp_bildirimleri",
        _id(),
        sa.Column("modul", sa.String(10), nullable=False),
        sa.Column("sablon", sa.String(40), nullable=False),
        sa.Column("anahtar", sa.String(120), nullable=False),
        _fk("user_id", "users", "CASCADE"),
        sa.Column("telefon", sa.String(15)),
        sa.Column("parametreler", JSONB(), nullable=False),
        sa.Column("metin", sa.Text(), nullable=False),
        sa.Column("durum", sa.String(12), nullable=False),
        _an("olusturma_at", bos=False),
        _an("son_gecerlilik_at"),
        sa.Column("deneme", sa.Integer(), server_default=sa.text("0"), nullable=False),
        _an("sonraki_deneme_at"),
        _an("gonderildi_at"),
        sa.Column("saglayici_no", sa.String(200)),
        sa.Column("hata", sa.String(300)),
        *_zaman(),
        sa.CheckConstraint(_in("durum", _BILDIRIM), name="ck_wabildirim_durum"),
        sa.UniqueConstraint("anahtar", name="uq_wabildirim_anahtar"),
    )
    op.create_index("ix_wabildirim_durum", "whatsapp_bildirimleri", ["durum", "id"])
    op.create_index("ix_wabildirim_kisi", "whatsapp_bildirimleri", ["user_id", "id"])

    op.create_table(
        "resmi_tatiller",
        _id(),
        sa.Column("gun", sa.Date(), nullable=False),
        sa.Column("ad", sa.String(80), nullable=False),
        *_zaman(),
        *_aktor(),
        sa.UniqueConstraint("gun", name="uq_resmi_tatil_gun"),
    )
    op.create_table(
        "mesai_muafiyetleri",
        _id(),
        _fk("user_id", "users", "CASCADE"),
        sa.Column("neden", sa.String(200), nullable=False),
        *_zaman(),
        *_aktor(),
        sa.UniqueConstraint("user_id", name="uq_mesai_muafiyet_kisi"),
    )
    op.create_table(
        "savunma_surecleri",
        _id(),
        _fk("user_id", "users", "RESTRICT"),
        sa.Column("donem", sa.String(7), nullable=False),
        sa.Column("gec_gunler", JSONB(), nullable=False),
        sa.Column("durum", sa.String(16), server_default=sa.text("'BEKLIYOR'"), nullable=False),
        sa.Column("talep_metni", sa.Text(), nullable=False),
        _an("gonderildi_at", bos=False),
        sa.Column("sure_gun", sa.Integer(), nullable=False),
        sa.Column("son_tarih", sa.Date(), nullable=False),
        _an("goruldu_at"),
        sa.Column("savunma_metni", sa.Text()),
        _an("savunma_at"),
        _fk("savunmayi_giren_id", "users", "SET NULL", bos=True),
        sa.Column("imtina_metni", sa.Text()),
        _an("imtina_at"),
        sa.Column("teblig_tarihi", sa.Date()),
        sa.Column("ik_notu", sa.Text()),
        _fk("gm_karar_veren_id", "users", "SET NULL", bos=True),
        _an("gm_karar_at"),
        sa.Column("gm_notu", sa.Text()),
        sa.Column("version", sa.Integer(), server_default=sa.text("1"), nullable=False),
        *_zaman(),
        *_aktor(),
        sa.CheckConstraint(_in("durum", _SAVUNMA), name="ck_savunma_durum"),
        sa.CheckConstraint("donem ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="ck_savunma_donem"),
        sa.CheckConstraint(
            "durum <> 'VERILDI' OR savunma_metni IS NOT NULL", name="ck_savunma_metin"
        ),
        sa.CheckConstraint(
            "durum NOT IN ('GM_ONAYINDA', 'FESIH_ONAYLANDI') OR teblig_tarihi IS NOT NULL",
            name="ck_savunma_teblig",
        ),
        sa.UniqueConstraint("user_id", "donem", name="uq_savunma_kisi_donem"),
    )
    op.create_index("ix_savunma_durum", "savunma_surecleri", ["durum"])

    op.create_table(
        "arac_kullanim_kayitlari",
        _id(),
        _fk("service_vehicle_id", "service_vehicles", "CASCADE"),
        _an("an", bos=False),
        sa.Column("kontak", sa.Boolean()),
        sa.Column("hiz", sa.Integer()),
        sa.Column("enlem", sa.Numeric(9, 6)),
        sa.Column("boylam", sa.Numeric(9, 6)),
        sa.Column("km_sayaci", sa.Numeric(10, 1)),
        sa.Column("il", sa.String(60)),
        sa.CheckConstraint("(enlem IS NULL) = (boylam IS NULL)", name="ck_arackul_koordinat"),
        sa.UniqueConstraint("service_vehicle_id", "an", name="uq_arackul_arac_an"),
    )
    op.create_index("ix_arackul_an", "arac_kullanim_kayitlari", ["an"])
    op.create_table(
        "arac_ihlalleri",
        _id(),
        _fk("service_vehicle_id", "service_vehicles", "CASCADE"),
        _fk("user_id", "users", "SET NULL", bos=True),
        sa.Column("tur", sa.String(15), nullable=False),
        sa.Column("gun", sa.Date(), nullable=False),
        _an("an", bos=False),
        sa.Column("ayrinti", sa.String(200), nullable=False),
        *_zaman(),
        sa.CheckConstraint(_in("tur", _IHLAL), name="ck_aracihlal_tur"),
        sa.UniqueConstraint("service_vehicle_id", "tur", "gun", name="uq_aracihlal_gun"),
    )
    op.create_index("ix_aracihlal_gun", "arac_ihlalleri", ["gun"])
    op.create_index("ix_aracihlal_kisi", "arac_ihlalleri", ["user_id", "gun"])
    op.create_table(
        "arac_cikis_bildirimleri",
        _id(),
        _fk("service_vehicle_id", "service_vehicles", "CASCADE"),
        sa.Column("baslangic", sa.Date(), nullable=False),
        sa.Column("bitis", sa.Date(), nullable=False),
        sa.Column("yer", sa.String(120), nullable=False),
        sa.Column("neden", sa.String(300), nullable=False),
        *_zaman(),
        *_aktor(),
        sa.CheckConstraint("bitis >= baslangic", name="ck_araccikis_tarih"),
    )
    op.create_index(
        "ix_araccikis_arac", "arac_cikis_bildirimleri", ["service_vehicle_id", "baslangic"]
    )

    baglanti = op.get_bind()
    for kod, (modul, aciklama, roller) in _IZINLER.items():
        baglanti.execute(
            sa.text(
                "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
                "ON CONFLICT (code) DO NOTHING"
            ),
            {"k": kod, "m": modul, "a": aciklama},
        )
        for rol in roller:
            baglanti.execute(
                sa.text(
                    "INSERT INTO role_permissions (role_id, permission_code) "
                    "SELECT id, :k FROM roles WHERE code = :r ON CONFLICT DO NOTHING"
                ),
                {"k": kod, "r": rol},
            )
    for anahtar, eski, yeni in _SAATLER:
        baglanti.execute(
            sa.text(
                "UPDATE settings SET value = to_jsonb(CAST(:y AS text)) "
                "WHERE key = :a AND value = to_jsonb(CAST(:e AS text))"
            ),
            {"a": anahtar, "e": eski, "y": yeni},
        )


def downgrade() -> None:
    baglanti = op.get_bind()
    for kod in _IZINLER:
        for tablo in ("user_permissions", "role_permissions"):
            baglanti.execute(
                sa.text(f"DELETE FROM {tablo} WHERE permission_code = :k"),  # noqa: S608
                {"k": kod},
            )
        baglanti.execute(sa.text("DELETE FROM permissions WHERE code = :k"), {"k": kod})
    for tablo in (
        "arac_cikis_bildirimleri",
        "arac_ihlalleri",
        "arac_kullanim_kayitlari",
        "savunma_surecleri",
        "mesai_muafiyetleri",
        "resmi_tatiller",
        "whatsapp_bildirimleri",
    ):
        op.drop_table(tablo)
