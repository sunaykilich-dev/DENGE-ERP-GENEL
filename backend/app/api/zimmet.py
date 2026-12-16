"""Personel zimmeti uçları (İK ekleri 2026-12-16; kurallar `services/zimmet.py`).

- `GET /api/zimmet/kategoriler`: herkes.
- `GET /api/zimmet?kapsam=benim|ekibim|tum`: kendi / doğrudan bağlılar /
  hepsi (`zimmet.yonet`).
- `POST /api/zimmet/teslimler`: zimmet ver (`zimmet.yonet`); form kişiye
  hemen gönderilmeye çalışılır, gönderilemezse kayıt yine yapılır ve yanıt
  nedenini `form_hatasi` ile söyler.
- `POST /api/zimmet/teslimler/{id}/onaya-gonder`: formu (yeniden) gönder.
- `GET /api/zimmet/teslimler/{id}/form`: yazdırılabilir form (HTML) —
  ERP girişi olmayan personelin ıslak imzası için.
- `POST /api/zimmet/{id}/iade`: kalemi iade al (`zimmet.yonet`).
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.api.deps import ClockDep, CurrentUser, DbDep, client_ip, require_permission
from app.models import User
from app.models.zimmet import Zimmet, ZimmetTeslimi
from app.services import ik_belge
from app.services import zimmet as svc

router = APIRouter(prefix="/api/zimmet", tags=["zimmet"])

Yonetici = Annotated[User, Depends(require_permission(svc.IZIN))]


class KalemIn(BaseModel):
    kategori_kod: str = Field(min_length=1, max_length=20)
    tanim: str = Field(min_length=2, max_length=200)
    seri_no: str | None = Field(default=None, max_length=100)
    adet: int = Field(default=1, ge=1, le=10000)
    deger: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class TeslimIn(BaseModel):
    user_id: int
    teslim_tarihi: date
    aciklama: str | None = Field(default=None, max_length=2000)
    kalemler: list[KalemIn] = Field(min_length=1, max_length=50)
    onaya_gonder: bool = True


class IadeIn(BaseModel):
    durum: Literal["SAGLAM", "HASARLI", "KAYIP"]
    tarih: date
    notu: str | None = Field(default=None, max_length=2000)


def _istek(request: Request, clock) -> ik_belge.Istek:
    return ik_belge.Istek(
        an=clock.now(), ip=client_ip(request), user_agent=request.headers.get("user-agent")
    )


def _hata(exc: svc.ZimmetHatasi) -> HTTPException:
    return HTTPException(exc.kod, str(exc))


async def _teslim(db, teslim_id: int) -> ZimmetTeslimi:
    t = await db.get(ZimmetTeslimi, teslim_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zimmet teslimi bulunamadı")
    return t


@router.get("/kategoriler")
async def kategoriler(db: DbDep, user: CurrentUser) -> list[dict[str, Any]]:
    return [{"kod": k.kod, "ad": k.ad} for k in await svc.kategoriler(db)]


@router.get("")
async def listele(
    db: DbDep,
    user: CurrentUser,
    kapsam: str = Query(default="benim"),
    kisi_id: int | None = None,
    durum: str | None = Query(default=None, description="ACIK | IADE"),
    q: str | None = Query(default=None, max_length=100),
) -> list[dict[str, Any]]:
    try:
        return await svc.liste(db, user, kapsam=kapsam, kisi_id=kisi_id, durum=durum, q=q)
    except svc.ZimmetHatasi as exc:
        raise _hata(exc) from exc


@router.post("/teslimler", status_code=status.HTTP_201_CREATED)
async def ver(
    payload: TeslimIn, request: Request, db: DbDep, clock: ClockDep, user: Yonetici
) -> dict[str, Any]:
    kisi = await db.get(User, payload.user_id)
    if kisi is None or kisi.account_id is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Personel bulunamadı")
    istek = _istek(request, clock)
    try:
        teslim = await svc.ver(
            db,
            kisi=kisi,
            teslim_tarihi=payload.teslim_tarihi,
            aciklama=payload.aciklama,
            kalemler=[svc.KalemGirdisi(**k.model_dump()) for k in payload.kalemler],
            aktor=user,
            istek=istek,
        )
    except svc.ZimmetHatasi as exc:
        raise _hata(exc) from exc
    form_hatasi = None
    if payload.onaya_gonder:
        form_hatasi = await _formu_dene(db, teslim, user, istek)
    await db.commit()
    return {"teslim_id": teslim.id, "teslim_no": f"ZMT-{teslim.id:06d}", "form_hatasi": form_hatasi}


async def _formu_dene(db, teslim: ZimmetTeslimi, user: User, istek) -> str | None:
    """Formu gönderir; olmazsa yalnız form adımını geri alır (SAVEPOINT)."""
    nokta = await db.begin_nested()
    try:
        await svc.onaya_gonder(db, teslim, aktor=user, istek=istek)
    except svc.ZimmetHatasi as exc:
        await nokta.rollback()
        return str(exc)
    await nokta.commit()
    return None


@router.post("/teslimler/{teslim_id}/onaya-gonder")
async def onaya_gonder(
    teslim_id: int, request: Request, db: DbDep, clock: ClockDep, user: Yonetici
) -> dict[str, Any]:
    teslim = await _teslim(db, teslim_id)
    try:
        belge = await svc.onaya_gonder(db, teslim, aktor=user, istek=_istek(request, clock))
    except svc.ZimmetHatasi as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await db.commit()
    return {"teslim_id": teslim.id, "ik_belge_id": belge.id}


@router.get("/teslimler/{teslim_id}/form", response_class=HTMLResponse)
async def form(teslim_id: int, db: DbDep, user: CurrentUser) -> HTMLResponse:
    teslim = await _teslim(db, teslim_id)
    kisi = await db.get(User, teslim.user_id)
    if not svc.gorebilir_mi(user, kisi):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zimmet teslimi bulunamadı")
    return HTMLResponse(await svc.form_html(db, teslim))


@router.post("/{zimmet_id}/iade")
async def iade(
    zimmet_id: int, payload: IadeIn, request: Request, db: DbDep, clock: ClockDep, user: Yonetici
) -> dict[str, Any]:
    kalem = await db.get(Zimmet, zimmet_id)
    if kalem is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Zimmet kalemi bulunamadı")
    try:
        await svc.iade_al(
            db,
            kalem,
            durum=payload.durum,
            tarih=payload.tarih,
            notu=payload.notu,
            aktor=user,
            istek=_istek(request, clock),
        )
    except svc.ZimmetHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
    return {"id": kalem.id, "iade_tarihi": kalem.iade_tarihi.isoformat()}
