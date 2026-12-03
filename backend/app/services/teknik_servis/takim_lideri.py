"""Birimin takım lideri = "Saha ve Operasyon Takım Lideri" rolü (2026-12-03).

Sahip kararı: takım lideri için yeni rol ya da `users.yonetici_id` değil,
mevcut `SAHA_OPERASYON_LIDERI` rolü kullanılır; rolün izinleri DEĞİŞTİRİLMEZ.
Bir kişi, rolü bu ve ilgili birimin üyesiyse o birimin takım lideridir.

Kullananlar: Haberleşme kiralamasının kapanış onayı (`kiralama_kapanis`) ve
bakım işinin açılışta takım liderine tayini (`api/teknik_servis`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from app.models import Role, User
from app.models.rbac import UserUnit

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

LIDER_ROLU = "SAHA_OPERASYON_LIDERI"
LIDER_ROL_ADI = "Saha ve Operasyon Takım Lideri"


def takim_lideri_mi(user: User, birim: str) -> bool:
    return (
        user.role is not None
        and user.role.code == LIDER_ROLU
        and bool(user.is_active)
        and birim in user.birim_kodlari
    )


async def takim_liderleri(db: AsyncSession, birim: str) -> list[User]:
    """Birimin aktif takım liderleri (ad sırasıyla)."""
    return list(
        (
            await db.scalars(
                select(User)
                .join(Role, Role.id == User.role_id)
                .join(UserUnit, UserUnit.user_id == User.id)
                .where(Role.code == LIDER_ROLU, User.is_active.is_(True), UserUnit.birim == birim)
                .order_by(User.full_name)
            )
        )
        .unique()
        .all()
    )
