"""servis işi türü: FREKANS_AYARLAMA (Telekom)

2026-12-02 sahip kararı: Telekom birimlerinde (Haberleşme, POC) "Frekans
Ayarlama" iş türü. Birim kısıtı uygulamadadır
(`is_emirleri.TUR_KURALLARI`); burada yalnız `ck_so_tur` ve `ck_scr_tur`
yeni değeri kabul edecek şekilde yeniden kurulur.

GERİ ALMA: FREKANS_AYARLAMA türlü iş ya da yetkinlik şartı varsa kısıt eski
haline dönemez — downgrade sayar ve durur.

Revision ID: fcv000000001
Revises: fcu000000001
Create Date: 2026-12-02

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "fcv000000001"
down_revision: str | None = "fcu000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Göç anındaki kümeler (model sabitine bağlanmaz: göç geçmişi sabit kalmalı).
ESKI_TURLER = (
    "ARIZA",
    "PLANSIZ_BAKIM",
    "DESTEK",
    "PB",
    "ATOLYE",
    "KURULUM",
    "TOPLAMA",
    "KESIF",
    "DEMONTAJ",
    "TASIMA",
    "TESLIMAT",
)
YENI_TUR = "FREKANS_AYARLAMA"


def _in(sutun: str, degerler: Sequence[str]) -> str:
    return f"{sutun} IN (" + ", ".join(f"'{d}'" for d in degerler) + ")"


def _tur_kisitlari(turler: Sequence[str]) -> None:
    op.drop_constraint("ck_so_tur", "service_orders", type_="check")
    op.create_check_constraint("ck_so_tur", "service_orders", _in("tur", sorted(turler)))
    op.drop_constraint("ck_scr_tur", "service_competency_requirements", type_="check")
    op.create_check_constraint("ck_scr_tur", "service_competency_requirements", _in("tur", turler))


def upgrade() -> None:
    _tur_kisitlari((*ESKI_TURLER, YENI_TUR))


def downgrade() -> None:
    baglanti = op.get_bind()
    sorgu = sa.text(
        "SELECT (SELECT count(*) FROM service_orders WHERE tur = :t)"
        " + (SELECT count(*) FROM service_competency_requirements WHERE tur = :t)"
    )
    adet = baglanti.execute(sorgu, {"t": YENI_TUR}).scalar() or 0
    if adet:
        raise RuntimeError(
            f"{adet} kayıt {YENI_TUR} türünde; önce bu kayıtları taşıyın, sonra geri alın"
        )
    _tur_kisitlari(ESKI_TURLER)
