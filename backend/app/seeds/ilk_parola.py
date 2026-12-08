"""Tek seferlik: hiç giriş yapmamış kullanıcılara ortak ilk parola (2026-12-08).

Hedef: aktif, girişi açık, ADMIN olmayan ve HİÇ giriş yapmamış
(`son_giris_at` boş) kullanıcılar. Kendi parolasını kullanan kimseye
dokunulmaz.

Parola GEÇİCİDİR (`auth.gecici_parola_ata` kuralı): ilk girişte değiştirmek
zorunludur ve süresi dolunca geçersizleşir (varsayılan 7 gün; o sürede
girmeyen kişiye Kullanıcılar ekranından yeni geçici parola verilir).

Parola KODDA ve komut satırında YOKTUR (depoya ya da kabuk geçmişine
düşmesin): `--uygula` ile çalışırken klavyeden iki kez sorulur ya da
`ILK_PAROLA` ortam değişkeninden okunur. Denetime yalnız kim ve ne zaman
yazılır, parola yazılmaz.

    docker compose exec api python -m app.seeds.ilk_parola            # önizleme
    docker compose exec api python -m app.seeds.ilk_parola --uygula   # parola sorar, yazar
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock, RealClock
from app.db import get_session_factory
from app.models import Role, User
from app.services import audit
from app.services import auth as auth_service
from app.services.auth import PAROLA_ASGARI_UZUNLUK

VARSAYILAN_GUN = 7


async def hedefler(db: AsyncSession) -> list[User]:
    """Hiç giriş yapmamış, girişi açık, ADMIN olmayan aktif kullanıcılar."""
    admin = select(Role.id).where(Role.code == "ADMIN")
    sorgu = (
        select(User)
        .where(
            User.is_active.is_(True),
            User.giris_acik.is_(True),
            User.son_giris_at.is_(None),
            User.role_id.not_in(admin),
        )
        .order_by(User.full_name)
    )
    return list((await db.scalars(sorgu)).all())


async def ilk_parola_ata(
    db: AsyncSession, parola: str | None, *, clock: Clock, gun: int = VARSAYILAN_GUN
) -> list[str]:
    """Satır satır rapor döner; `parola=None` önizlemedir, hiçbir şey yazmaz."""
    if parola is not None and len(parola) < PAROLA_ASGARI_UZUNLUK:
        return [f"HATA: parola en az {PAROLA_ASGARI_UZUNLUK} karakter olmalı"]
    kisiler = await hedefler(db)
    if not kisiler:
        return ["Hiç giriş yapmamış kullanıcı yok; değişiklik gerekmiyor."]
    etiket = "ATANDI  " if parola is not None else "ATANACAK"
    rapor = [f"{etiket} {k.full_name} ({k.username})" for k in kisiler]
    if parola is None:
        return rapor
    bitis = timedelta(days=gun)
    for k in kisiler:
        auth_service.gecici_parola_ata(k, parola, clock)
        k.gecici_parola_bitis = clock.now() + bitis
        await auth_service.revoke_all_sessions(db, k.id)
        await audit.log(
            db,
            "users",
            "kullanici.ilk_parola",
            entity_id=k.id,
            new_value={"gecerlilik_gun": gun, "kaynak": "ilk_parola"},
        )
    await db.commit()
    return rapor


def _parola_oku() -> str | None:
    ortam = os.environ.get("ILK_PAROLA")
    if ortam:
        return ortam
    birinci = getpass.getpass("İlk parola: ")
    ikinci = getpass.getpass("İlk parola (tekrar): ")
    if birinci != ikinci:
        print("HATA: iki giriş aynı değil; hiçbir şey yazılmadı.")
        return None
    return birinci


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hiç giriş yapmamışlara ortak ilk parola")
    parser.add_argument("--uygula", action="store_true", help="Parolayı sor ve yaz")
    parser.add_argument(
        "--gun", type=int, default=VARSAYILAN_GUN, help="Geçici parolanın geçerlilik günü"
    )
    args = parser.parse_args(argv)
    parola = None
    if args.uygula:
        parola = _parola_oku()
        if parola is None:
            return 1
    async with get_session_factory()() as db:
        rapor = await ilk_parola_ata(db, parola, clock=RealClock(), gun=args.gun)
    print("\n".join(rapor))
    if not args.uygula:
        print("\nÖnizleme: hiçbir şey yazılmadı. Yazmak için --uygula ekleyin.")
    return 1 if any(s.startswith("HATA") for s in rapor) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
