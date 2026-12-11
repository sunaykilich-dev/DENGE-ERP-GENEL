"""stok: depo lokasyonu ve alt stok amacı (KARARLAR 2026-12-11 K1–K5)

Stok kurgusunun 1. adımı. Fiziksel yer (lokasyon) ile alt stok (depo satırı =
lokasyon × şirket × amaç) ayrılır:

1. `depo_lokasyonlari`: KBK Küçükbakkalköy (merkez), SRF Ümraniye Şerif Ali,
   YLV Yalova.
2. `warehouses.lokasyon_id` (araç deposunda NULL) ve `warehouses.amac`
   (SATIS / KIRALIK / SERVIS_PARCA / DEMO / IKINCI_EL). Mevcut satırlar
   bayraklardan doldurulur, hepsi Küçükbakkalköy'e bağlanır (bugünkü bütün
   depolar orada). Amaç ↔ eski bayraklar `ck_warehouse_uyum_amac` ile kilitli.
3. Şerif Ali ve Yalova bariyer kiralık depoları (SRF-KRL-BAR, YLV-KRL-BAR,
   birim BARIYER): orada yalnız bariyer var (K2); adetler canlıda sayımla (K3).

GERİ ALMA: Şerif Ali/Yalova depolarında hareket varsa durur (stok kaybolurdu).

Revision ID: fdi000000001
Revises: fdh000000001
Create Date: 2026-12-11

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fdi000000001"
down_revision: str | None = "fdh000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AMACLAR = ("SATIS", "KIRALIK", "SERVIS_PARCA", "DEMO", "IKINCI_EL")
AMAC_BAYRAK_KISITI = (
    "(amac = 'SERVIS_PARCA') = servis_deposu "
    "AND (amac IN ('KIRALIK', 'IKINCI_EL')) = kiralama_deposu "
    "AND (amac = 'IKINCI_EL') = ikinci_el"
)
LOKASYONLAR = (
    ("KBK", "Küçükbakkalköy", True),
    ("SRF", "Ümraniye Şerif Ali", False),
    ("YLV", "Yalova", False),
)
BARIYER_DEPOLARI = (
    ("SRF-KRL-BAR", "Şerif Ali Bariyer Kiralama Deposu", "SRF"),
    ("YLV-KRL-BAR", "Yalova Bariyer Kiralama Deposu", "YLV"),
)


def upgrade() -> None:
    op.create_table(
        "depo_lokasyonlari",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("kod", sa.String(12), nullable=False),
        sa.Column("ad", sa.String(100), nullable=False),
        sa.Column("adres", sa.String(300)),
        sa.Column("merkez", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("kod", name="uq_depo_lokasyon_kod"),
    )
    op.create_index(
        "uq_depo_lokasyon_merkez",
        "depo_lokasyonlari",
        ["merkez"],
        unique=True,
        postgresql_where=sa.text("merkez"),
    )
    lokasyon = sa.table(
        "depo_lokasyonlari",
        sa.column("kod", sa.String),
        sa.column("ad", sa.String),
        sa.column("merkez", sa.Boolean),
    )
    op.bulk_insert(lokasyon, [{"kod": k, "ad": a, "merkez": m} for k, a, m in LOKASYONLAR])

    op.add_column(
        "warehouses",
        sa.Column(
            "lokasyon_id",
            sa.BigInteger(),
            sa.ForeignKey(
                "depo_lokasyonlari.id", ondelete="RESTRICT", name="fk_warehouse_lokasyon"
            ),
        ),
    )
    op.add_column("warehouses", sa.Column("amac", sa.String(16)))
    op.execute(
        """
        UPDATE warehouses SET amac = CASE
            WHEN servis_deposu THEN 'SERVIS_PARCA'
            WHEN kiralama_deposu AND ikinci_el THEN 'IKINCI_EL'
            WHEN kiralama_deposu THEN 'KIRALIK'
            ELSE 'SATIS' END
        """
    )
    op.execute(
        """
        UPDATE warehouses SET lokasyon_id = (SELECT id FROM depo_lokasyonlari WHERE kod = 'KBK')
        WHERE location_type IS DISTINCT FROM 'TEKNISYEN'
        """
    )
    op.alter_column("warehouses", "amac", nullable=False)
    op.create_check_constraint(
        "ck_warehouse_amac",
        "warehouses",
        "amac IN (" + ", ".join(f"'{a}'" for a in AMACLAR) + ")",
    )
    op.create_check_constraint("ck_warehouse_uyum_amac", "warehouses", AMAC_BAYRAK_KISITI)
    op.create_index("ix_warehouse_lokasyon", "warehouses", ["lokasyon_id"])
    # Ham SQL ile depo açan yollar (içe aktarma betikleri, eski testler) amaç ve
    # lokasyon vermez: BEFORE INSERT bayraklardan amaç, merkezden lokasyon yazar.
    # ORM yolu aynı işi `models.stock._depo_varsayilanlari` ile Python'da yapar.
    op.execute(
        """
        CREATE FUNCTION trg_warehouse_alt_stok() RETURNS trigger AS $$
        BEGIN
            IF NEW.amac IS NULL THEN
                NEW.amac := CASE
                    WHEN NEW.servis_deposu THEN 'SERVIS_PARCA'
                    WHEN NEW.kiralama_deposu AND NEW.ikinci_el THEN 'IKINCI_EL'
                    WHEN NEW.kiralama_deposu THEN 'KIRALIK'
                    ELSE 'SATIS' END;
            END IF;
            IF NEW.lokasyon_id IS NULL AND NEW.location_type IS DISTINCT FROM 'TEKNISYEN' THEN
                NEW.lokasyon_id := (SELECT id FROM depo_lokasyonlari WHERE merkez LIMIT 1);
            END IF;
            RETURN NEW;
        END
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        "CREATE TRIGGER trg_warehouse_alt_stok BEFORE INSERT ON warehouses "
        "FOR EACH ROW EXECUTE FUNCTION trg_warehouse_alt_stok()"
    )

    for kod, ad, lok in BARIYER_DEPOLARI:
        op.execute(
            sa.text(
                """
                INSERT INTO warehouses (code, name, location_type, is_active, birim,
                    kiralama_deposu, servis_deposu, ikinci_el, amac, lokasyon_id)
                SELECT :kod, :ad, 'BOLGE_DEPO', true, 'BARIYER', true, false, false, 'KIRALIK',
                       (SELECT id FROM depo_lokasyonlari WHERE kod = :lok)
                WHERE NOT EXISTS (SELECT 1 FROM warehouses WHERE code = :kod)
                """
            ).bindparams(kod=kod, ad=ad, lok=lok)
        )


def downgrade() -> None:
    kodlar = tuple(k for k, _, _ in BARIYER_DEPOLARI)
    bag = op.get_bind()
    hareket = bag.execute(
        sa.text(
            """
            SELECT count(*) FROM rental_inventory_movements m
            JOIN warehouses w ON w.id IN (m.from_warehouse_id, m.to_warehouse_id)
            WHERE w.code IN :kodlar
            """
        ).bindparams(sa.bindparam("kodlar", expanding=True)),
        {"kodlar": list(kodlar)},
    ).scalar()
    if hareket:
        raise RuntimeError(
            f"Şerif Ali/Yalova depolarında {hareket} kiralık hareket var; geri alma durduruldu."
        )
    op.execute(
        sa.text("DELETE FROM warehouses WHERE code IN :kodlar").bindparams(
            sa.bindparam("kodlar", value=list(kodlar), expanding=True)
        )
    )
    op.execute("DROP TRIGGER IF EXISTS trg_warehouse_alt_stok ON warehouses")
    op.execute("DROP FUNCTION IF EXISTS trg_warehouse_alt_stok()")
    op.drop_index("ix_warehouse_lokasyon", table_name="warehouses")
    op.drop_constraint("ck_warehouse_uyum_amac", "warehouses", type_="check")
    op.drop_constraint("ck_warehouse_amac", "warehouses", type_="check")
    op.drop_column("warehouses", "amac")
    op.drop_column("warehouses", "lokasyon_id")
    op.drop_index("uq_depo_lokasyon_merkez", table_name="depo_lokasyonlari")
    op.drop_table("depo_lokasyonlari")
