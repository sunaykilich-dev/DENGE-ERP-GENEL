"""Kiralama geliştirmeleri (2026-12-04 sahip belgesi "DENGE ERP GELİŞTİRME")

Kullanıcı isteği: kiralamada cihaz başına aksesuar seçimi ve şirketin
"Kiralama Teslim Tutanağı" biçimi; elden/kargo işareti; kiralık envanterde
yalnız teknik servis (kiralık) cihazları, ikinci el malzeme ayrı "Kiralama
Depo" sekmesinde; satılan ya da yedek parçaya ayrılan ürün envanterden
gerekçeli düşsün; hatalı kayıt yönetici tarafından silinebilsin.

YALNIZ EKLEME + kısıt genişletme:
- `rentals.teslim_sekli` (NULL | ELDEN | KARGO).
- `rental_items.aksesuarlar` (varchar[]; kalemdeki cihazların aksesuarları).
- `warehouses.ikinci_el` (yalnız kiralama deposunda true olabilir).
- Kiralık durum `CIKTI` (envanterden çıktı) ve hareket türü `CIKIS`;
  `rental_inventory_movements.cikis_nedeni` (CIKIS'ta zorunlu).
- İzin `kiralama.sil` → SERVIS_YONETICI (ADMIN bütün izinlere sahiptir).

Mevcut kayıtlar değişmez. BEDEL / GERİ ALMA: defter ekleme-yalnız olduğundan
CIKIS hareketi varsa downgrade durur; yoksa aksesuar, teslim şekli ve ikinci
el bayrağı kaybolur.

Revision ID: fda000000001
Revises: fcz000000001
Create Date: 2026-12-04

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "fda000000001"
down_revision: str | None = "fcz000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_DURUM_ESKI = ("HAZIR", "HAZIR_DEGIL", "KONTROLDE", "KIRADA", "KAYIP", "ATOLYEDE", "HURDA")
_DURUM_YENI = (*_DURUM_ESKI, "CIKTI")
_TUR_ESKI = (
    "GIRIS",
    "TRANSFER",
    "TAHSIS",
    "TAHSIS_COZ",
    "SEVK",
    "IADE",
    "KAYIP",
    "BULUNDU",
    "KONTROL",
    "ATOLYE",
    "DUZENLEME",
    "SAYIM",
    "DUZELTME",
    "DEGISIM",
    "HURDA",
)
_TUR_YENI = (*_TUR_ESKI, "CIKIS")
_NEDENLER = ("CIHAZ_SATISI", "YEDEK_PARCA", "DIGER")
_IZIN = "kiralama.sil"


def _in(sutun: str, degerler: tuple[str, ...], *, bos: bool = False) -> str:
    liste = ", ".join(f"'{d}'" for d in degerler)
    return f"{sutun} IS NULL OR {sutun} IN ({liste})" if bos else f"{sutun} IN ({liste})"


def _durumlar(degerler: tuple[str, ...]) -> str:
    return f"({_in('from_durum', degerler, bos=True)}) AND ({_in('to_durum', degerler, bos=True)})"


def upgrade() -> None:
    op.add_column("rentals", sa.Column("teslim_sekli", sa.String(10), nullable=True))
    op.create_check_constraint(
        "ck_rental_teslim_sekli", "rentals", _in("teslim_sekli", ("ELDEN", "KARGO"), bos=True)
    )
    op.add_column(
        "rental_items",
        sa.Column(
            "aksesuarlar",
            postgresql.ARRAY(sa.String(60)),
            server_default=sa.text("'{}'::varchar[]"),
            nullable=False,
        ),
    )
    op.add_column(
        "warehouses",
        sa.Column("ikinci_el", sa.Boolean(), server_default=sa.text("false"), nullable=False),
    )
    op.create_check_constraint(
        "ck_warehouse_ikinci_el_kiralama", "warehouses", "NOT ikinci_el OR kiralama_deposu"
    )

    op.drop_constraint("ck_rasset_durum", "rental_assets", type_="check")
    op.create_check_constraint("ck_rasset_durum", "rental_assets", _in("durum", _DURUM_YENI))
    op.drop_constraint("ck_rhareket_tur", "rental_inventory_movements", type_="check")
    op.create_check_constraint(
        "ck_rhareket_tur", "rental_inventory_movements", _in("kind", _TUR_YENI)
    )
    op.drop_constraint("ck_rhareket_durumlar", "rental_inventory_movements", type_="check")
    op.create_check_constraint(
        "ck_rhareket_durumlar", "rental_inventory_movements", _durumlar(_DURUM_YENI)
    )
    op.add_column(
        "rental_inventory_movements", sa.Column("cikis_nedeni", sa.String(20), nullable=True)
    )
    op.create_check_constraint(
        "ck_rhareket_cikis_nedeni",
        "rental_inventory_movements",
        f"(kind <> 'CIKIS' OR reverses_id IS NOT NULL OR cikis_nedeni IS NOT NULL) "
        f"AND ({_in('cikis_nedeni', _NEDENLER, bos=True)})",
    )

    baglanti = op.get_bind()
    baglanti.execute(
        sa.text(
            "INSERT INTO permissions (code, module, description) VALUES (:k, :m, :a) "
            "ON CONFLICT (code) DO NOTHING"
        ),
        {
            "k": _IZIN,
            "m": "Kiralama",
            "a": "Hatalı girilen kiralama kaydını ve kiralık envanter girişini siler",
        },
    )
    baglanti.execute(
        sa.text(
            "INSERT INTO role_permissions (role_id, permission_code) "
            "SELECT id, :k FROM roles WHERE code = 'SERVIS_YONETICI' ON CONFLICT DO NOTHING"
        ),
        {"k": _IZIN},
    )


def downgrade() -> None:
    baglanti = op.get_bind()
    cikis = baglanti.scalar(
        sa.text("SELECT count(*) FROM rental_inventory_movements WHERE kind = 'CIKIS'")
    )
    if cikis:
        raise RuntimeError("CIKIS hareketi var; defter ekleme-yalnız olduğu için geri alınamaz")
    for sql in (
        "DELETE FROM role_permissions WHERE permission_code = :k",
        "DELETE FROM user_permissions WHERE permission_code = :k",
    ):
        baglanti.execute(sa.text(sql), {"k": _IZIN})
    baglanti.execute(sa.text("DELETE FROM permissions WHERE code = :k"), {"k": _IZIN})
    op.drop_constraint("ck_rhareket_cikis_nedeni", "rental_inventory_movements", type_="check")
    op.drop_column("rental_inventory_movements", "cikis_nedeni")
    op.drop_constraint("ck_rhareket_durumlar", "rental_inventory_movements", type_="check")
    op.create_check_constraint(
        "ck_rhareket_durumlar", "rental_inventory_movements", _durumlar(_DURUM_ESKI)
    )
    op.drop_constraint("ck_rhareket_tur", "rental_inventory_movements", type_="check")
    op.create_check_constraint(
        "ck_rhareket_tur", "rental_inventory_movements", _in("kind", _TUR_ESKI)
    )
    op.drop_constraint("ck_rasset_durum", "rental_assets", type_="check")
    op.create_check_constraint("ck_rasset_durum", "rental_assets", _in("durum", _DURUM_ESKI))
    op.drop_constraint("ck_warehouse_ikinci_el_kiralama", "warehouses", type_="check")
    op.drop_column("warehouses", "ikinci_el")
    op.drop_column("rental_items", "aksesuarlar")
    op.drop_constraint("ck_rental_teslim_sekli", "rentals", type_="check")
    op.drop_column("rentals", "teslim_sekli")
