"""servis işi: çalışma yeri (saha / atölye-laboratuvar), 2026-12-15 kullanıcı kararı

Servis İşleri ve Planlama saha ve atölye/laboratuvar diye ikiye ayrılır.
`service_orders.calisma_yeri` SAHA ya da ATOLYE'dir:

- Atölye kabul işi (tur ATOLYE) her zaman ATOLYE (`is_emirleri.calisma_yeri_dogrula`).
- Frekans ayarlama işleri laboratuvar işidir; mevcutlar ATOLYE yapılır,
  yenilerde varsayılan ATOLYE'dir (ekranda değiştirilebilir).
- Öteki bütün işler SAHA başlar; laboratuvarda yapılan iş (ör. P.O.C.
  programlama) ekrandan ATOLYE'ye çevrilir.

Liste süzgeci (`alan`) ayrıca şu an atölyede duran saha işini (ATOLYEDE)
atölye tarafında sayar; bu alan değişmez.
"""

import sqlalchemy as sa

from alembic import op

revision = "fdl000000001"
down_revision = "fdk000000001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "service_orders",
        sa.Column("calisma_yeri", sa.String(10), nullable=False, server_default="SAHA"),
    )
    op.execute(
        "UPDATE service_orders SET calisma_yeri = 'ATOLYE'"
        " WHERE tur IN ('ATOLYE', 'FREKANS_AYARLAMA')"
    )
    op.create_check_constraint(
        "ck_so_calisma_yeri", "service_orders", "calisma_yeri IN ('SAHA', 'ATOLYE')"
    )


def downgrade() -> None:
    op.drop_constraint("ck_so_calisma_yeri", "service_orders", type_="check")
    op.drop_column("service_orders", "calisma_yeri")
