"""Denetim izi görüntüleme (izin: sistem.denetim)."""

import json
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select

from app.api.deps import DISA_AKTARIM, DbDep, require_permission
from app.models import AuditLog, User
from app.services import liste_excel

router = APIRouter(prefix="/api/denetim", tags=["denetim"])

AuditReader = Annotated[User, Depends(require_permission("sistem.denetim"))]


@router.get("/liste.xlsx", dependencies=[DISA_AKTARIM])
async def liste_excel_denetim(
    request: Request,
    db: DbDep,
    user: AuditReader,
    entity: str | None = None,
    entity_id: str | None = None,
    user_id: int | None = None,
    action: str | None = None,
    since: datetime | None = None,
) -> Response:
    """Denetim kaydı Excel'i — ekrandaki süzgeçle; kullanıcı adları çözülür.
    IP ve değişiklik içeriği kişisel veri sayılır (KVKK izi)."""
    kayitlar = await list_audit(
        db,
        user,
        entity=entity,
        entity_id=entity_id,
        user_id=user_id,
        action=action,
        since=since,
        limit=liste_excel.AZAMI_SATIR + 1,
        before_id=None,
    )
    kimlikler = {k["user_id"] for k in kayitlar if k.get("user_id")}
    adlar = (
        dict(
            (await db.execute(select(User.id, User.full_name).where(User.id.in_(kimlikler)))).all()
        )
        if kimlikler
        else {}
    )

    def _degisiklik(s: dict[str, Any]) -> str:
        parca = []
        if s.get("old_value"):
            parca.append("önce: " + json.dumps(s["old_value"], ensure_ascii=False, default=str))
        if s.get("new_value"):
            parca.append("sonra: " + json.dumps(s["new_value"], ensure_ascii=False, default=str))
        return " | ".join(parca)[:30_000]

    return await liste_excel.yanit(
        request,
        db,
        user,
        varlik="audit_logs",
        dosya_adi="denetim-kaydi.xlsx",
        sayfa_adi="Denetim Kaydı",
        kolonlar=[
            liste_excel.Kolon("Zaman", "created_at", "zaman"),
            liste_excel.Kolon(
                "Kullanıcı", lambda s: adlar.get(s.get("user_id")) or s.get("user_id")
            ),
            liste_excel.Kolon("Kayıt türü", "entity"),
            liste_excel.Kolon("Kayıt no", "entity_id"),
            liste_excel.Kolon("Eylem", "action"),
            liste_excel.Kolon("Değişiklik", _degisiklik),
            liste_excel.Kolon("Kişisel veri", "is_personal_data"),
            liste_excel.Kolon("IP", "ip"),
        ],
        satirlar=kayitlar,
        suzgec={
            "entity": entity,
            "entity_id": entity_id,
            "user_id": user_id,
            "action": action,
            "since": since and since.isoformat(),
        },
        kisisel=True,
    )


@router.get("")
async def list_audit(
    db: DbDep,
    _: AuditReader,
    entity: str | None = None,
    entity_id: str | None = None,
    user_id: int | None = None,
    action: str | None = None,
    since: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    before_id: int | None = Query(default=None, description="Sayfalama: bu id'den eskiler"),
) -> list[dict[str, Any]]:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if action:
        stmt = stmt.where(AuditLog.action.startswith(action))
    if since:
        stmt = stmt.where(AuditLog.created_at >= since)
    if before_id:
        stmt = stmt.where(AuditLog.id < before_id)

    rows = (await db.scalars(stmt)).all()
    return [
        {
            "id": r.id,
            "user_id": r.user_id,
            "entity": r.entity,
            "entity_id": r.entity_id,
            "action": r.action,
            "old_value": r.old_value,
            "new_value": r.new_value,
            "is_personal_data": r.is_personal_data,
            "ip": r.ip,
            "created_at": r.created_at,
        }
        for r in rows
    ]
