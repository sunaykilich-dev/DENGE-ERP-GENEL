"""Kiralık P.O.C. listesi: fdk'da atlandıysa yeniden işle — veri adımı.

Revision ID: fdt000000001
Revises: fds000000001

`fdk000000001` listeyi güncel ORM modelleriyle işler. Sunucu fdk'yı sonraki
göçlerle aynı dağıtımda alırsa `users` tablosunda henüz olmayan sütunlar
(fdn/fdo) seçilir, sorgu hata verir ve liste sessizce atlanır. Bu adım o
sütunlar açıldıktan sonra koşar.

Liste daha önce işlendiyse (kısmen bile olsa) HİÇBİR ŞEY yapmaz: arada
ekrandan düzeltilen cihaz (ör. bulunan kayıp) yeniden işlenmesin. Dağıtımı
durdurmaz; hata yalnız loglanır. Downgrade veriyi geri almaz.

DİKKAT: aynı tuzak bu adım için de geçerli. `users`, `accounts` ya da kiralama
tablolarına sütun ekleyen sonraki bir göç bununla aynı dağıtımda giderse liste
yine atlanır; elle: python -m app.migration.kiralik_poc --uygula
"""

import logging

from alembic import op

revision = "fdt000000001"
down_revision = "fds000000001"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")


async def _isle(baglanti) -> list[str]:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.migration.kiralik_poc import daha_once_islendi, isle, yonetici_bul

    # Göç bağlantısının açık transaction'ına savepoint ile katılır (bkz. fdk).
    async with AsyncSession(
        bind=baglanti, join_transaction_mode="create_savepoint", expire_on_commit=False
    ) as db:
        if await daha_once_islendi(db):
            return ["liste daha önce işlenmiş; dokunulmadı"]
        user = await yonetici_bul(db)
        if user is None:
            return ["etkin yönetici yok; P.O.C. listesi işlenmedi"]
        rapor = await isle(db, user)
        await db.commit()
        return rapor


def upgrade() -> None:
    from sqlalchemy.ext.asyncio import AsyncConnection
    from sqlalchemy.util import await_only

    baglanti = AsyncConnection._retrieve_proxy_for_target(op.get_bind())  # noqa: SLF001
    if baglanti is None:
        log.warning("Kiralık P.O.C.: async bağlantı yok (çevrimdışı göç?); atlandı")
        return
    try:
        rapor = await_only(_isle(baglanti))
    except Exception:  # noqa: BLE001 — veri adımı dağıtımı düşürmez
        log.exception(
            "Kiralık P.O.C. işlenemedi; atlandı (elle: python -m app.migration.kiralik_poc)"
        )
        return
    for satir in rapor:
        log.info("Kiralık P.O.C.: %s", satir)


def downgrade() -> None:
    pass
