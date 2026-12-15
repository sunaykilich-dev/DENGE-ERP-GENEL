"""Kiralık P.O.C. listesini (12.12.2026) kiralık envantere işler — veri adımı.

Revision ID: fdk000000001
Revises: fdj000000001

Kullanıcı kararı 2026-12-15: taslaktaki önerilen işlemler
(.yerel_notlar/veri_aktarim/13_kiralik_poc_taslak.xlsx) dağıtımda
kendiliğinden işlensin. İşin kendisi `app.migration.kiralik_poc.isle`:
uygulamanın kiralama / çıkış / kontrol servisleri, ilk etkin yönetici adına.

Bu adım dağıtımı DURDURMAZ: cihazı ya da carisi bulunmayan grup (ör. boş test
veritabanı) atlanır, her grup kendi savepoint'inde; beklenmedik bir hata
yalnız uyarı olarak loglanır. Tekrar koşu güvenli (işlenmiş cihaz atlanır).
Downgrade veriyi geri almaz (kiralama/çıkış ekrandan geri alınır).
"""

import logging

from alembic import op

revision = "fdk000000001"
down_revision = "fdj000000001"
branch_labels = None
depends_on = None

log = logging.getLogger("alembic.runtime.migration")


async def _isle(baglanti) -> list[str]:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.migration.kiralik_poc import isle, yonetici_bul

    # Göç bağlantısının açık transaction'ına savepoint ile katılır; commit'i
    # alembic yapar (env.py), hata olursa göçün tamamıyla birlikte geri döner.
    async with AsyncSession(
        bind=baglanti, join_transaction_mode="create_savepoint", expire_on_commit=False
    ) as db:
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
