"""Bir modülün kendi ekranından yönetilen ayarları (2026-12-28).

Parametreler ekranı `sistem.ayar` ister; İK'nın mesai bildirim saatini
değiştirmesi için bütün sistem ayarlarına yetki vermek gerekmesin. Her modül
yalnız kendi beyaz listesindeki anahtarları okur ve yazar.
"""

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.services import audit
from app.services import settings as ayar_svc


async def oku(db: AsyncSession, anahtarlar: tuple[str, ...]) -> dict[str, Any]:
    hepsi = await ayar_svc.get_all(db)
    return {k: hepsi[k] for k in anahtarlar}


async def yaz(
    db: AsyncSession,
    anahtarlar: tuple[str, ...],
    degerler: dict[str, Any],
    user: User,
    ip: str | None,
) -> dict[str, Any]:
    if yabanci := set(degerler) - set(anahtarlar):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Bu ekrandan değiştirilemez: {', '.join(sorted(yabanci))}"
        )
    once = await oku(db, anahtarlar)
    try:
        await ayar_svc.set_many(db, degerler, user.id)
    except KeyError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, exc.args[0]) from exc
    sonra = await oku(db, anahtarlar)
    degisen = [k for k in anahtarlar if once[k] != sonra[k]]
    if degisen:
        await audit.log(
            db,
            "settings",
            "guncelle",
            old_value={k: once[k] for k in degisen},
            new_value={k: sonra[k] for k in degisen},
            user_id=user.id,
            ip=ip,
        )
    return sonra
