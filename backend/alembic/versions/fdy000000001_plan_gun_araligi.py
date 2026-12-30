"""Planlama: gün/saat/dakika birimi, tarih aralığı; ekipsiz planlı iş "tayin edildi" değil

2026-12-30 sahip isteği:

1. Plan gün bazlı yapılır, bir iş için tarih aralığı seçilir; istenirse saat ya
   da dakika bazlı plan da yapılır.
   - `service_plans.duration_unit` ('DK' | 'SAAT' | 'GUN'; mevcut satırlar 'DK').
   - `service_plans.end_date`: çok günlük planın son günü (dahil); tek günde NULL.
   - `duration_min` günlük planda NULL (uydurma dakika yazılmaz).
2. Ekibe tayin edilmemiş iş planlanınca "Tayin edildi" (PLANLANDI) oluyordu.
   Aktif planı olup aktif ekibi OLMAYAN PLANLANDI işler PLANLAMADA
   ("Planlanıyor") durumuna alınır; her iş için geçmişe DURUM olayı yazılır.
   Atölye işine dokunulmaz (durumu atölye akışından yürür).

BEDEL / GERİ ALMA: downgrade'de günlük planların dakikası 480'e (tek gün)
çevrilir ve bitiş tarihleri KAYBOLUR. İş durumları geri alınmaz (eski durum
yanlıştı; hangi işlerin değiştiği geçmiş olaylarında durur).

Revision ID: fdy000000001
Revises: fdx000000001
Create Date: 2026-12-30

"""

import sqlalchemy as sa

from alembic import op

revision = "fdy000000001"
down_revision = "fdx000000001"
branch_labels = None
depends_on = None

_TABLO = "service_plans"


def ekipsizleri_duzelt(baglanti: sa.Connection) -> int:
    """Ekipsiz PLANLANDI işleri PLANLAMADA yapar; düzeltilen iş sayısını döner."""
    return len(
        baglanti.execute(
            sa.text(
                """
                WITH duzelen AS (
                    UPDATE service_orders so
                       SET status = 'PLANLAMADA', version = so.version + 1, updated_at = now()
                     WHERE so.status = 'PLANLANDI' AND NOT so.is_deleted AND so.tur <> 'ATOLYE'
                       AND EXISTS (SELECT 1 FROM service_plans p
                                    WHERE p.service_order_id = so.id
                                      AND p.is_active AND NOT p.is_deleted)
                       AND NOT EXISTS (SELECT 1 FROM service_order_assignments a
                                        WHERE a.service_order_id = so.id
                                          AND a.removed_at IS NULL)
                    RETURNING so.id
                )
                INSERT INTO service_order_events
                    (service_order_id, olay_turu, eski_durum, yeni_durum, ozet, olusma_zamani)
                SELECT id, 'DURUM', 'PLANLANDI', 'PLANLAMADA',
                       'Planlandı → Planlamada — düzeltme: iş planlı ama ekibe tayin edilmemiş',
                       now()
                  FROM duzelen
                RETURNING service_order_id
                """
            )
        ).all()
    )


def upgrade() -> None:
    op.add_column(_TABLO, sa.Column("end_date", sa.Date(), nullable=True))
    op.add_column(
        _TABLO,
        sa.Column("duration_unit", sa.String(4), nullable=False, server_default=sa.text("'DK'")),
    )
    op.alter_column(_TABLO, "duration_min", existing_type=sa.Integer(), nullable=True)
    op.create_check_constraint(
        "ck_svcplan_sure_turu", _TABLO, "duration_unit IN ('DK', 'SAAT', 'GUN')"
    )
    op.create_check_constraint(
        "ck_svcplan_gunluk",
        _TABLO,
        "(duration_unit = 'GUN') = (duration_min IS NULL) "
        "AND (duration_unit <> 'GUN' OR start_time IS NULL)",
    )
    op.create_check_constraint(
        "ck_svcplan_bitis",
        _TABLO,
        "end_date IS NULL OR (duration_unit = 'GUN' AND end_date > plan_date)",
    )
    ekipsizleri_duzelt(op.get_bind())


def downgrade() -> None:
    for kisit in ("ck_svcplan_bitis", "ck_svcplan_gunluk", "ck_svcplan_sure_turu"):
        op.drop_constraint(kisit, _TABLO, type_="check")
    op.execute(f"UPDATE {_TABLO} SET duration_min = 480 WHERE duration_min IS NULL")
    op.alter_column(_TABLO, "duration_min", existing_type=sa.Integer(), nullable=False)
    op.drop_column(_TABLO, "duration_unit")
    op.drop_column(_TABLO, "end_date")
