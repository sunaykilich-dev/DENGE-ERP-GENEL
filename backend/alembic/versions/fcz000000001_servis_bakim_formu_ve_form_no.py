"""Cihaz başına Servis Bakım Formu ve otomatik form sıra no (2026-12-03 sahip kararı)

Kullanıcı isteği: toplu bakımda her cihazın kapanışında Denge "Servis Bakım
Formu" (PR.07-FR.08) maddeleri açılsın, hepsi birden işaretlenebilsin;
"Teknik Servis Formu" ve "Servis Bakım Formu" kâğıttaki gibi otomatik sıra
numarası alsın.

- `service_order_serials.bakim_formu` JSONB: cihazın form cevapları
  (`servis_bakim_formu`). NULL = bu cihaza form istenmiyor (eski kayıtlar).
- `service_orders.teknik_servis_formu` JSONB: Güvenlik işinin Teknik Servis
  Formu alanları (servis türü kutuları, saatler, yapılan işlem, sonuç, not;
  `guvenlik_formlari`).
- `service_orders.form_no` (6 hane, `servis_form_no_seq`): iş açılırken
  verilir; bakım fişinde "Servis Bakım Formu", onarım fişinde "Teknik Servis
  Formu" sıra numarası olarak basılır. Eski işler NULL kalır (geriye
  numara verilmez). Başlangıç kâğıt defterlerinden sonra istenirse canlıda
  `SELECT setval('servis_form_no_seq', N)` ile ayarlanır.

BEDEL / GERİ ALMA: downgrade sütunları ve sequence'i düşürür; form
cevapları ve verilen numaralar kaybolur.

Revision ID: fcz000000001
Revises: fcy000000001
Create Date: 2026-12-03

"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from alembic import op

revision: str = "fcz000000001"
down_revision: str | None = "fcy000000001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("service_order_serials", sa.Column("bakim_formu", JSONB))
    op.add_column("service_orders", sa.Column("form_no", sa.String(10)))
    op.add_column("service_orders", sa.Column("teknik_servis_formu", JSONB))
    op.create_index(
        "uq_so_form_no",
        "service_orders",
        ["form_no"],
        unique=True,
        postgresql_where=sa.text("form_no IS NOT NULL"),
    )
    op.execute("CREATE SEQUENCE servis_form_no_seq OWNED BY service_orders.form_no")


def downgrade() -> None:
    op.execute("DROP SEQUENCE IF EXISTS servis_form_no_seq")
    op.drop_index("uq_so_form_no", table_name="service_orders")
    op.drop_column("service_orders", "teknik_servis_formu")
    op.drop_column("service_orders", "form_no")
    op.drop_column("service_order_serials", "bakim_formu")
