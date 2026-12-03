"""DENGE ELEKTRONİK ürün modelleri: servis/bakım formunun marka-model listesi

2026-12-03 sahip listesi: Powerguard ve Dahua X-ray, kapı ve el dedektörü
modelleri iş açılırken seçilebilsin. Liste `atolye_modelleri`'ne eklenir
(form `cihaz_notlari.marka_modelleri`'nden okur; telsiz dışı markalar yalnız
Telekom dışı birimlerde, yani Güvenlik ve Set Bariyer'de görünür). Yazım
sahibin listesindeki gibidir; yalnız fazla boşluk ve "KİNG" → "KING"
düzeltildi. "Super Scanner" Garrett'ın el dedektörüdür, Garrett altına girer.

Var olan model (büyük/küçük harf duyarsız) tekrar eklenmez. GERİ ALMA bu
listedeki satırları siler (serbest metin; hiçbir kayıt bu satıra bağlı değil).

Revision ID: fcw000000001
Revises: fcv000000001
Create Date: 2026-12-03

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fcw000000001"
down_revision: str | None = "fcv000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MODELLER: dict[str, tuple[str, ...]] = {
    "POWERGUARD": (
        # PG PLUS X-ray
        "5030 A PLUS",
        "5030 C PLUS",
        "6040 PLUS",
        "6550 PLUS",
        "8065 PLUS",
        "10080 PLUS",
        "100100 PLUS",
        "150150 PLUS",
        # SC X-ray
        "AT5030 A",
        "SC5030 A",
        "SC 5030 C",
        "SC6040 A (80 KV)",
        "SC6040",
        "SC6550 A (80 KV)",
        "SC6550",
        "SC8065",
        "SC10080",
        "SC100100",
        # Kapı dedektörü
        "PG-2000 KING",
        "PG-3000 KING",
        "PG-4000 KING",
        "PG-9001",
        "PG 1800 WP",
        # El dedektörü
        "PD-900",
    ),
    "DAHUA": (
        # X-ray
        "PG&DH 5030 AC",
        "PG&DH 5030 A",
        "PG&DH 5030 C",
        "PG&DH 6040",
        "PG&DH 6550 A",
        "PG&DH 6550",
        "PG&DH 8065",
        "PG&DH 100100",
        # Kapı dedektörü
        "PG&DH D106",
        "PG&DH D109",
        "PG&DH D118",
        "PG&DH D733",
        # El dedektörü
        "DH&PG - H001",
        "DH&PG - H002",
    ),
    "Garrett": ("SUPER SCANNER",),
}


def _satirlar() -> list[dict[str, str]]:
    return [{"marka": m, "model": mdl} for m, liste in MODELLER.items() for mdl in liste]


def upgrade() -> None:
    baglanti = op.get_bind()
    ekle = sa.text(
        "INSERT INTO atolye_modelleri (marka, model, created_at, updated_at) "
        "SELECT CAST(:marka AS varchar), CAST(:model AS varchar), now(), now() "
        "WHERE NOT EXISTS (SELECT 1 FROM atolye_modelleri "
        "WHERE lower(marka) = lower(:marka) AND lower(model) = lower(:model))"
    )
    for satir in _satirlar():
        baglanti.execute(ekle, satir)


def downgrade() -> None:
    baglanti = op.get_bind()
    sil = sa.text(
        "DELETE FROM atolye_modelleri WHERE lower(marka) = lower(:marka) "
        "AND lower(model) = lower(:model)"
    )
    for satir in _satirlar():
        baglanti.execute(sil, satir)
