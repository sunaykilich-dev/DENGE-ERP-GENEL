"""Haberleşme kiralama deposu tekleştirme: KRL-HAB → KIR-HAB (2026-12-11).

Excel içe aktarımı dosyadaki "KRL-HAB" kodunu bulamayınca ikinci bir
"Haberleşme Kiralama Deposu" açmıştı; envanter girişinde iki depo görünüyordu.
Kullanıcı kararı (2026-12-11): mevcut kayıtlar tek depoda birleşir.

Yalnız iki depo da aktif kiralama deposuysa ve KRL-HAB'da açık sayım yoksa
çalışır; aksi halde hiçbir şey yapmaz. Defter ekleme-yalnız olduğundan geçmiş
hareketler değişmez: KRL-HAB'da duran her seri cihaz ve her toplu bakiye
(Hazır / Kontrolde / Hazır değil) KIR-HAB'a bir TRANSFER hareketiyle taşınır,
sevk bekleyen tahsisler KIR-HAB'a çevrilir, KRL-HAB pasife alınır.
Aynı işlem uygulamada "Depoları birleştir" (`kiralik_envanter.depo_birlestir`).

Downgrade veri geri almaz (transfer hareketleri ters hareketle düzeltilir).
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision: str = "fdc000000001"
down_revision: str | None = "fdb000000001"
branch_labels = None
depends_on = None

KAYNAK, HEDEF = "KRL-HAB", "KIR-HAB"
NOT = "Depo birleştirme: KRL-HAB → KIR-HAB (migration fdc000000001)"


def upgrade() -> None:
    baglanti = op.get_bind()
    depolar = dict(
        baglanti.execute(
            sa.text(
                "SELECT code, id FROM warehouses WHERE code IN (:k, :h) "
                "AND is_active AND kiralama_deposu AND NOT ikinci_el"
            ),
            {"k": KAYNAK, "h": HEDEF},
        ).all()
    )
    if KAYNAK not in depolar or HEDEF not in depolar:
        return
    kaynak, hedef = depolar[KAYNAK], depolar[HEDEF]
    acik_sayim = baglanti.execute(
        sa.text(
            "SELECT 1 FROM rental_counts WHERE warehouse_id = :k AND durum = 'ACIK' "
            "AND NOT is_deleted"
        ),
        {"k": kaynak},
    ).first()
    if acik_sayim is not None:
        return
    p = {"k": kaynak, "h": hedef, "n": NOT}
    # Seri cihazlar: depodaki her cihaz bir TRANSFER (durum korunur).
    baglanti.execute(
        sa.text(
            """
            INSERT INTO rental_inventory_movements
                (at, kind, product_id, asset_id, qty, from_warehouse_id, to_warehouse_id,
                 from_durum, to_durum, note)
            SELECT now(), 'TRANSFER', a.product_id, a.id, 1, :k, :h, a.durum, a.durum, :n
            FROM rental_assets a
            WHERE a.warehouse_id = :k AND NOT a.is_deleted
              AND a.durum IN ('HAZIR', 'KONTROLDE', 'HAZIR_DEGIL')
            """
        ),
        p,
    )
    baglanti.execute(
        sa.text(
            "UPDATE rental_assets SET warehouse_id = :h WHERE warehouse_id = :k "
            "AND durum IN ('HAZIR', 'KONTROLDE', 'HAZIR_DEGIL') AND NOT is_deleted"
        ),
        p,
    )
    # Toplu bakiyeler: Σ giriş − Σ çıkış > 0 olan her (ürün, durum) bir TRANSFER.
    baglanti.execute(
        sa.text(
            """
            INSERT INTO rental_inventory_movements
                (at, kind, product_id, qty, from_warehouse_id, to_warehouse_id,
                 from_durum, to_durum, note)
            SELECT now(), 'TRANSFER', b.product_id, b.adet, :k, :h, b.durum, b.durum, :n
            FROM (
                SELECT product_id, durum, SUM(adet) AS adet FROM (
                    SELECT product_id, to_durum AS durum, qty AS adet
                    FROM rental_inventory_movements
                    WHERE asset_id IS NULL AND to_warehouse_id = :k
                    UNION ALL
                    SELECT product_id, from_durum, -qty
                    FROM rental_inventory_movements
                    WHERE asset_id IS NULL AND from_warehouse_id = :k
                ) h
                WHERE durum IN ('HAZIR', 'KONTROLDE', 'HAZIR_DEGIL')
                GROUP BY product_id, durum
            ) b
            WHERE b.adet > 0
            """
        ),
        p,
    )
    baglanti.execute(
        sa.text(
            "UPDATE rental_allocations SET from_warehouse_id = :h "
            "WHERE from_warehouse_id = :k AND durum = 'AKTIF' AND sevk_adet < qty"
        ),
        p,
    )
    baglanti.execute(sa.text("UPDATE warehouses SET is_active = false WHERE id = :k"), p)


def downgrade() -> None:
    # Veri birleştirmesi geri alınmaz; gerekirse ters TRANSFER hareketiyle düzeltilir.
    pass
