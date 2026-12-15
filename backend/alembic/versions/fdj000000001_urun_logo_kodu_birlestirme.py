"""ürün: Logo kodu, eski kod defteri, mükerrer kart birleştirme (URUN_KODU_KARARLAR 2026-12-12)

1. `products.logo_kodu`: ürünün Logo'daki stok kartı kodu. Bütün kartlarda
   bugünkü `code` ile doldurulur (bugünkü kodlar Logo'dan gelmişti, U2);
   muhasebe dökümü artık bunu yazar. Silinmemiş kartlarda tekil.
2. `urun_eski_kodlari`: kartın bir zamanlar taşıdığı ya da birleşmeyle ona
   katılan kodlar. Kodla ürün arayan her yol (içe aktarma, arama)
   `services/urun_kodu.urun_bul` üzerinden önce `code`, sonra `logo_kodu`, sonra
   bu defteri dener: Excel'de eski kod yazan dosya yine aynı karta düşer.
3. Kullanıcının grup grup onayladığı mükerrer kartlar birleşir (`BIRLESMELER`):
   birleşen kartın bütün referansları (şemadan okunur) ana karta taşınır, kart
   silinmiş + pasif olur, kodu deftere `BIRLESTIRME` olarak yazılır. Ana kart
   yeni koda (TÜR-MARKA-MODEL, U1) geçer, eski kodu deftere `KOD_DEGISIMI`.
   Kategori kartları (HYT AKSESUAR gibi) birleşip pasife alınır.
   Bir grup GÜVENLE birleşemiyorsa (birleşen kartın stok/kiralık defteri
   satırı var — defterler değişmez —, kimlik tipi uymuyor ya da tekil anahtar
   çakışıyor) o grup ATLANIR ve uyarı yazılır; öteki gruplar sürer.
4. `YALNIZ_PASIF`: Elektronik'in Mobilite ürünleri için açılmış boş kartları
   pasife alınır (şirketler arası birleştirme yok, K4).
5. Marka toparlama (U3): HYT/HYTR → HYTERA, MTRL → MOTOROLA, KRSN → KIRISUN;
   markası boş kartta adın ilk kelimesi bilinen bir markaysa marka o olur.

GERİ ALMA: şema geri alınır; birleştirme ve kod değişimi GERİ ALINMAZ (eski
kodlar `urun_eski_kodlari`'nda kalır, tablo silinmeden önce okunmalıdır).

Revision ID: fdj000000001
Revises: fdi000000001
Create Date: 2026-12-15

"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fdj000000001"
down_revision: str | None = "fdi000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

log = logging.getLogger("alembic.runtime.migration")

# (ana kart kodu, yeni kod, birleşen kodlar, Logo kodu (None = ana kartın kodu), pasif)
BIRLESMELER: tuple[tuple[str, str, tuple[str, ...], str | None, bool], ...] = (
    (
        "HYTR.PNC360.0001",
        "CHZ-HYT-PNC360S",
        ("HYTR.PNC360.0003*", "E.HYTERA.PNC360S.0002"),
        None,
        False,
    ),
    ("HYTR.P30.0001", "CHZ-HYT-P30BASIC", ("HYTR.HYTP30.0001",), None, False),
    ("TLK.KRL.PNC370", "CHZ-HYT-PNC370", ("HYTR.PNC370.0001",), "HYTR.PNC370.0001", False),
    ("HYTR.KLPS.BC08.001", "AKS-HYT-BC08", ("HYTR.KLPS.BC08.002",), None, False),
    ("HYTR.HP789G.U.0001", "CHZ-HYT-HP789G-UV", ("HYTR.HP789G.U.001",), None, False),
    ("HYTR.HR65925W.U.001", "CHZ-HYT-HR659-25W", ("HYTR.HR65925W.U.002",), None, False),
    ("HYTR.RD985.U.0002", "CHZ-HYT-RD985-50W", ("HYTR.RD985.U.0001",), None, False),
    ("HYTR.PT580H.PLUS.0001", "CHZ-HYT-PT580HPLUS", ("00000015",), None, False),
    ("595", "AKS-HYT-SM26N3", ("HYTR.MIC.SM26N3.0001",), None, False),
    ("KRSN.T60.POC.0002", "CHZ-KRS-T60POC-2EL", ("KRSN.NPMR.PMR.0002",), None, False),
    (
        "DNG.ANTNÖZMAK.0001",
        "AKS-OZM-TX22",
        ("DNG.ANTÖZMAK.0001", "DNG.ÖZMKTX22UHF/VHF.0001"),
        None,
        False,
    ),
    ("TQJ.ANTN.006", "AKS-TQJ-400C", ("TQJ.ANTN.00018",), None, False),
    ("TQJ.ANTN.0016", "AKS-TQJ-400EIIAA-410", ("TQJ.ANTN.0008",), None, False),
    ("TQJ.ANTN.0017", "AKS-TQJ-400EIIAA-435", ("00000099",), None, False),
    ("YP-POE-8", "AKS-GNL-POE8", ("GUV.KMR.0159",), None, False),
    ("HQT.KS.446PLS.0001", "AKS-HQT-446", ("HQT.KS.T446PLS.0001",), None, False),
    ("HQT.KS.TH2800.0001", "AKS-HQT-2800", ("HQT.KLPS.TH2800.0002",), None, False),
    ("HYTERA.CMBNR.0001", "AKS-HYT-2CH", ("HYTERA.CMBNR.0003",), None, False),
    ("HYTR.ADA-01", "AKS-HYT-01", ("HYTR.ADA-01.0001",), None, False),
    ("HYT AKSESUAR", "AKS-HYT-0001", ("HYTERA AKSESUAR", "E_HYTERA AKSESUAR"), None, True),
    ("HYTR.ANTN.AN0435W07.001", "AKS-HYT-AN0435W07-400", ("585",), None, False),
    ("HYT BATARYALAR", "AKS-HYT-0002", ("HYTERA BATARYALAR", "E_HYTERA BATARYALAR"), None, True),
    ("HYTR.BP4005.001", "AKS-HYT-BP4005-4000", ("HYTR.BP4005.0003", "00000168"), None, False),
    ("HYTR.CH.CH10A07.002", "AKS-HYT-CH10A07", ("HYTR.CH.CH10A07MA.002",), None, False),
    ("HYTR.CH.CH10L30.001", "AKS-HYT-CH10L30", ("00000212",), None, False),
    ("HYT CIHAZLAR", "AKS-HYT-0003", ("HYTERA CIHAZLAR", "E_HYTERA CIHAZLAR"), None, True),
    ("HYTR.DPLXR.50W.0009", "AKS-HYT-DT23-157", ("DNG.HYTRDPLXR.00001",), None, False),
    ("HYTERA.BTANTN.0001", "AKS-HYT-HM780", ("HYTERA.SBTANTN.0002",), None, False),
    ("HYTR.HP569.KS.0001", "AKS-HYT-HP569", ("HYTERA.HP569.KASA.0003",), None, False),
    ("HYTR.HP689G.V.001", "CHZ-HYT-HP689G", ("HYTR.HP689G.V.0001",), None, False),
    ("HYTERA.EKRNFLM.0002", "AKS-HYT-MD625", ("00000152",), None, False),
    ("HYTERA.PNLFLX.0001", "AKS-HYT-MD785", ("HYTERA.MD785ONPNL.0004",), None, False),
    ("HYTR.P30PRO.0001", "AKS-HYT-P30", ("HYTR.HYTP30 PRO.0001",), None, False),
    ("HYTERA.PD355LF.ANAKART", "AKS-HYT-PD355LF", ("00000056",), None, False),
    ("HYTR.PD605.U.001", "CHZ-HYT-PD605G", ("HYTR.PD605G.U.0001",), None, False),
    ("HYTERA.HPR.0004", "AKS-HYT-PD6-HPR", ("HYTERA.HPRLR.0010",), None, False),
    ("HYTERA.KNLKNB.0006", "AKS-HYT-PD6-KNB", ("HYTERA.KNLKNB.0001",), None, False),
    ("HYTR.ANTNKNNKTR.0001", "AKS-HYT-PD785", ("HYTERA.ANTNKNNKTR.0001",), None, False),
    ("DNG.PDC680.00001", "AKS-HYT-PDC680-4000MAH", ("DNG.İ.PDC680.00001",), None, False),
    ("DNG.PDC680.00002", "AKS-HYT-PDC680", ("DNG.İ.PDC680.00002",), None, False),
    ("HYTR.PDM680.UPB1.0001", "AKS-HYT-PDM680-UPB1", ("00000171", "00000170"), None, False),
    ("HYTERA.MKRFN.0004", "AKS-HYT-PNC370", ("HYTERA.PNC370MİK.0001",), None, False),
    ("HYTR.PNC380.0001", "AKS-HYT-PNC380", ("HYTR.PNC380.0002*",), None, False),
    (
        "HYTR.PNC550.LITE.0001",
        "AKS-HYT-PNC550",
        ("HYTR.PNC550.LITE.0002*", "E_HYTR.PNC550.LITE.0001"),
        None,
        False,
    ),
    ("HYTR.PSU623.0001", "AKS-HYT-623", ("HYTR.PSU623.U.0001",), None, False),
    ("HYTR.PWC31.0001", "AKS-HYT-PWC31", ("HYTR.PWC10.0003",), None, False),
    ("HYTR.RCC33.0001", "AKS-HYT-RCC33-3M", ("HYTR.PNL.RC333.0001",), None, False),
    ("HYTR.RD625.U.0002", "AKS-HYT-RD625", ("00000061",), None, False),
    ("HYTERA.BRK36.0002", "AKS-HYT-0004", ("HYTERA.STTBACKT.0001",), None, False),
    ("HYT.ANTN.0002", "AKS-HYT-508", ("HYT.ANTNTL.0002",), None, False),
    ("HYT YEDEK PARÇA", "AKS-HYT-0005", ("HYTERA YEDEK PARÇA", "E_HYTERA YEDEK PARÇA"), None, True),
    ("KRSN.ANKRT.0002", "AKS-KRS-0002", ("KRSN.ANKRT.0001",), None, False),
    ("KRSN.KS.001", "AKS-KRS-PT568", ("KRSN.KS.0005",), None, False),
    ("KIRISUN YEDEK PARÇA", "AKS-KRS-0003", ("E_KIRISUN YEDEK PARÇA",), None, True),
    ("MTRL.AMTMKLF.0001", "AKS-MTR-0001", ("00000041",), None, False),
    ("MTRL.PS.XTNI.0001", "AKS-MTR-0002", ("MTRL.XTNI.ADPTR.0002",), None, False),
    ("DNG.IPKMR.00001", "AKS-GNL-2MP-2", ("DNG.KMRSTM.00001",), None, False),
    ("GUV.000343", "AKS-GNL-48V", ("GUV.000382",), None, False),
    ("GUV.000308", "AKS-GNL-6040", ("GUV.000375",), None, False),
    ("DNG.KMRSTM.0002", "AKS-GNL-8-1U", ("DNG.VIDEOKYDC.0001",), None, False),
    ("DNG.AS.ALMD.0001", "AKS-GNL-0001", ("DNG.SLS.ALMD.0001", "DNG.ALS.ALMD.0001"), None, False),
    ("DNG.İ.ARÇTANTN.00001", "AKS-GNL-0003", ("DNG.İ.ARÇTANTN.00004",), None, False),
    ("BARİYERLER", "CHZ-GNL-0001", ("E_BARİYERLER",), None, True),
    ("DGR.BNCKNKTR.001", "AKS-GNL-RG58", ("DNG.BNCKNKTR.0001",), None, False),
    ("GUV.000379", "AKS-GNL-0006", ("GUV.000354",), None, False),
    ("DGR.DPLXR.50W.0003", "AKS-GNL-442-447", ("DGR.DPLXR.50W.0002",), None, False),
    ("DNG.İ.ETŞRCH.00001", "AKS-GNL-0007", ("DNG.İ.ETŞRCH.00003",), None, False),
    ("DNG.EDDK.0001", "CHZ-GNL-0002", ("00000243",), None, False),
    ("DGR.TPRKKBL.0001", "AKS-GNL-01-1", ("DGR.TPRKKBL.0002",), None, False),
    ("GUV.000383", "AKS-GNL-0008", ("GUV.000335",), None, False),
    ("DNG.AS.HB.0001", "AKS-GNL-150W", ("DNG.AS.HB.0002", "DNG.SLS.HB.0002"), None, False),
    ("GUV.000338", "CHZ-GNL-0003", ("GÜVENLİK.YDP.015",), None, False),
    ("00000199", "CHZ-GNL-BD505UHF", ("00000198", "00000200"), None, False),
    ("DGR.KLCFRFCABLE.001", "AKS-GNL-0009", ("DNG.LCFRFCABLE.001",), None, False),
    ("DNG.AS.MTL.0001", "AKS-GNL-0010", ("DNG.AS.MTL.0002",), None, False),
    ("GUV.000323", "AKS-GNL-0012", ("DAHUA.LCY002.001",), None, False),
    ("PASİF ELEMANLAR", "AKS-GNL-0013", ("E_PASİF ELEMANLAR",), None, False),
    ("TRNK.0010", "CHZ-GNL-0004", ("GUV.TURNİKE.0003",), None, False),
    ("GUV.000188", "CHZ-GNL-5030A", ("GUV.000425",), None, False),
    ("GUV.000424", "AKS-GNL-5030C", ("GUV.000470",), None, False),
    ("GUV.000194", "CHZ-GNL-3000", ("PG3000 KING",), None, False),
    ("DGR.KIZILAY.0003", "AKS-GNL-16U", ("619",), None, False),
    ("DGR.CH.ARC.001", "AKS-GNL-0015", ("DNG.V.ŞRJADPTR.0001",), None, False),
    ("DGR.SMAERKKNKTR.003", "AKS-GNL-0017", ("00000034",), None, False),
    ("DNG.TLO.00002", "CHZ-GNL-580", ("00000080",), None, False),
    ("DGR.TLO.T518.0001", "AKS-GNL-T518", ("DNG.TLO.0001", "DNG.TLO.T518.0001"), None, False),
    ("GUV.000378", "AKS-GNL-0019", ("GUV.000336",), None, False),
    ("TRNST", "AKS-GNL-0020", ("E_TRNST",), None, True),
    ("GUV.MOBIL.00006", "AKS-GNL-CDR8213", ("GUV.MOBIL.00028",), None, False),
)
YALNIZ_PASIF = ("GUV.KMR.0162", "GUV.KMR.0163", "GUV.KMR.0166", "GUV.MOBIL.00024")

MARKA_ESLERI = {"HYT": "HYTERA", "HYTR": "HYTERA", "MTRL": "MOTOROLA", "KRSN": "KIRISUN"}
# Birleşen kartın satırı varsa grubu atlatan değişmez defterler.
DEFTERLER = ("stock_movements", "rental_inventory_movements")


def _referanslar(baglanti) -> list[tuple[str, str]]:
    """products.id'ye bakan tek kolonlu FK'ler (kimlik tipi bileşik FK'nin
    `identity_kind` ayağı hariç)."""
    satirlar = baglanti.execute(
        sa.text(
            """
            SELECT c.conrelid::regclass::text, a.attname
            FROM pg_constraint c
            JOIN unnest(c.conkey, c.confkey) AS k(yerel, uzak) ON true
            JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = k.yerel
            JOIN pg_attribute u ON u.attrelid = c.confrelid AND u.attnum = k.uzak
            WHERE c.contype = 'f' AND c.confrelid = 'products'::regclass
              AND u.attname = 'id'
            ORDER BY 1, 2
            """
        )
    ).all()
    # Eski kod defteri kendi `eski_urun_id`sini korur.
    return sorted({(t, k) for t, k in satirlar if t != "urun_eski_kodlari"})


def _birlestir(baglanti, referanslar, ana_kod, yeni_kod, birlesen, logo_kodu, pasif) -> str | None:
    kimlik = dict(
        baglanti.execute(
            sa.text("SELECT code, id FROM products WHERE code = ANY(:k) AND NOT is_deleted"),
            {"k": [ana_kod, *birlesen]},
        ).all()
    )
    if ana_kod not in kimlik:
        return "ana kart yok"
    ana = kimlik[ana_kod]
    kaynaklar = [kimlik[k] for k in birlesen if k in kimlik]
    if baglanti.scalar(
        sa.text("SELECT 1 FROM products WHERE code = :y AND id <> :a"), {"y": yeni_kod, "a": ana}
    ):
        return f"yeni kod {yeni_kod} başka kartta"
    for defter in DEFTERLER:
        if kaynaklar and baglanti.scalar(
            sa.text(f"SELECT 1 FROM {defter} WHERE product_id = ANY(:k) LIMIT 1"),  # noqa: S608 — sabit tablo adı
            {"k": kaynaklar},
        ):
            return f"birleşen kartın {defter} satırı var"
    ic = baglanti.begin_nested()
    try:
        for tablo, kolon in referanslar:
            if kaynaklar and tablo not in DEFTERLER:
                baglanti.execute(
                    sa.text(f"UPDATE {tablo} SET {kolon} = :a WHERE {kolon} = ANY(:k)"),  # noqa: S608 — adlar katalogdan
                    {"a": ana, "k": kaynaklar},
                )
        for k in birlesen:
            if k in kimlik:
                baglanti.execute(
                    sa.text(
                        "INSERT INTO urun_eski_kodlari (kod, product_id, eski_urun_id, neden) "
                        "VALUES (:k, :a, :e, 'BIRLESTIRME') ON CONFLICT (kod) DO NOTHING"
                    ),
                    {"k": k, "a": ana, "e": kimlik[k]},
                )
        if kaynaklar:
            baglanti.execute(
                sa.text(
                    "UPDATE products SET is_deleted = true, deleted_at = now(), "
                    "is_active = false, logo_kodu = NULL, version = version + 1 "
                    "WHERE id = ANY(:k)"
                ),
                {"k": kaynaklar},
            )
        if ana_kod != yeni_kod:
            baglanti.execute(
                sa.text(
                    "INSERT INTO urun_eski_kodlari (kod, product_id, neden) "
                    "VALUES (:k, :a, 'KOD_DEGISIMI') ON CONFLICT (kod) DO NOTHING"
                ),
                {"k": ana_kod, "a": ana},
            )
        baglanti.execute(
            sa.text(
                "UPDATE products SET code = :y, logo_kodu = :l, version = version + 1, "
                "is_active = CASE WHEN :p THEN false ELSE is_active END WHERE id = :a"
            ),
            {"y": yeni_kod, "l": logo_kodu or ana_kod, "p": pasif, "a": ana},
        )
        ic.commit()
    except sa.exc.DBAPIError as hata:  # kimlik tipi / tekil anahtar çakışması
        ic.rollback()
        return f"veritabanı reddetti: {str(hata.orig).splitlines()[0]}"
    return None


def _markalar(baglanti) -> None:
    for es, asil in MARKA_ESLERI.items():
        baglanti.execute(
            sa.text("UPDATE products SET brand = :a WHERE upper(brand) = :e"), {"a": asil, "e": es}
        )
    bilinen = {
        m.upper(): m
        for (m,) in baglanti.execute(
            sa.text("SELECT DISTINCT brand FROM products WHERE brand IS NOT NULL")
        )
    }
    bilinen.update(MARKA_ESLERI)
    bos = baglanti.execute(
        sa.text("SELECT id, name FROM products WHERE brand IS NULL OR btrim(brand) = ''")
    ).all()
    for uid, ad in bos:
        kelimeler = ad.strip().removeprefix("E_").removeprefix("E ").split()
        if kelimeler and (marka := bilinen.get(kelimeler[0].upper())):
            baglanti.execute(
                sa.text("UPDATE products SET brand = :m WHERE id = :i"), {"m": marka, "i": uid}
            )


def upgrade() -> None:
    op.add_column("products", sa.Column("logo_kodu", sa.String(40), nullable=True))
    op.create_index(
        "uq_products_logo_kodu",
        "products",
        ["logo_kodu"],
        unique=True,
        postgresql_where=sa.text("logo_kodu IS NOT NULL AND NOT is_deleted"),
    )
    op.create_table(
        "urun_eski_kodlari",
        sa.Column("id", sa.BigInteger, sa.Identity(), primary_key=True),
        sa.Column("kod", sa.String(40), nullable=False),
        sa.Column(
            "product_id",
            sa.BigInteger,
            sa.ForeignKey("products.id", name="fk_urun_eski_kod_urun"),
            nullable=False,
        ),
        sa.Column(
            "eski_urun_id",
            sa.BigInteger,
            sa.ForeignKey("products.id", name="fk_urun_eski_kod_eski_urun"),
        ),
        sa.Column("neden", sa.String(16), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("kod", name="uq_urun_eski_kod"),
        sa.CheckConstraint(
            "neden IN ('BIRLESTIRME', 'KOD_DEGISIMI')", name="ck_urun_eski_kod_neden"
        ),
    )
    op.create_index("ix_urun_eski_kod_urun", "urun_eski_kodlari", ["product_id"])

    baglanti = op.get_bind()
    # Bugünkü kodlar Logo kodudur; silinmiş kartlarda boş kalır (tekillik).
    baglanti.execute(sa.text("UPDATE products SET logo_kodu = code WHERE NOT is_deleted"))
    referanslar = _referanslar(baglanti)
    atlanan = 0
    for ana_kod, yeni_kod, birlesen, logo_kodu, pasif in BIRLESMELER:
        neden = _birlestir(baglanti, referanslar, ana_kod, yeni_kod, birlesen, logo_kodu, pasif)
        if neden:
            atlanan += 1
            log.warning("Ürün birleştirme atlandı: %s → %s (%s)", ana_kod, yeni_kod, neden)
    log.info("Ürün birleştirme: %d grup, %d atlandı", len(BIRLESMELER), atlanan)
    baglanti.execute(
        sa.text(
            "UPDATE products SET is_active = false, version = version + 1 "
            "WHERE code = ANY(:k) AND NOT is_deleted"
        ),
        {"k": list(YALNIZ_PASIF)},
    )
    _markalar(baglanti)


def downgrade() -> None:
    op.drop_index("ix_urun_eski_kod_urun", table_name="urun_eski_kodlari")
    op.drop_table("urun_eski_kodlari")
    op.drop_index("uq_products_logo_kodu", table_name="products")
    op.drop_column("products", "logo_kodu")
