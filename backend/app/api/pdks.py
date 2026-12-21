"""PDKS uçları (aşama 1; kurallar `services/pdks.py`).

- `GET /api/pdks/bugun`: kendi bugünüm + sıradaki yön.
- `POST /api/pdks/basis`: giriş/çıkış (düğme ya da `qr_metni` ile kapı QR'ı).
- `GET /api/pdks/aydinlatma`, `POST /api/pdks/aydinlatma/okudum`.
- `GET /api/pdks/ay?yil&ay&kisi_id`: aylık gün özetleri (K5 kapsamı).
- `GET /api/pdks/kisiler`: görebildiğim kişiler (kendim, ekibim, İK'ya hepsi).
- `GET/POST/DELETE /api/pdks/kapilar`: kapı QR'ı (`pdks.yonet`).
- `POST /api/pdks/kapilar/yeni-qr`: ERP adresli kapı QR'ı üretir (telefon kamerası; `pdks.yonet`).
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import or_, select

from app.api.deps import ClockDep, CurrentUser, DbDep, client_ip, require_permission
from app.models import User
from app.services import pdks as svc
from app.services.teknik_servis.yerel_zaman import yerel_gun
from app.services.teknik_servis.zaman import KonumOkuma

router = APIRouter(prefix="/api/pdks", tags=["pdks"])

Yonetici = Annotated[User, Depends(require_permission(svc.IZIN))]


class KonumIn(BaseModel):
    enlem: float | None = None
    boylam: float | None = None
    dogruluk_m: float | None = None


class BasisIn(BaseModel):
    yon: Literal["GIRIS", "CIKIS"]
    qr_metni: str | None = Field(default=None, max_length=2000)
    konum: KonumIn | None = None


class YeniKapiIn(BaseModel):
    ad: str = Field(min_length=2, max_length=80)


class KapiIn(BaseModel):
    ad: str = Field(min_length=2, max_length=80)
    qr_metni: str = Field(min_length=1, max_length=2000)


def _hata(exc: svc.PdksHatasi) -> HTTPException:
    if exc.neden:
        return HTTPException(exc.kod, {"mesaj": str(exc), "neden": exc.neden})
    return HTTPException(exc.kod, str(exc))


@router.get("/bugun")
async def bugun(db: DbDep, user: CurrentUser, clock: ClockDep) -> dict[str, Any]:
    return await svc.bugun(db, user, clock.now())


@router.post("/basis", status_code=status.HTTP_201_CREATED)
async def basis(
    govde: BasisIn, request: Request, db: DbDep, user: CurrentUser, clock: ClockDep
) -> dict[str, Any]:
    konum = (
        KonumOkuma(govde.konum.enlem, govde.konum.boylam, govde.konum.dogruluk_m)
        if govde.konum is not None
        else None
    )
    try:
        kayit = await svc.basis(
            db,
            user,
            yon=govde.yon,
            an=clock.now(),
            ip=client_ip(request),
            qr_metni=govde.qr_metni,
            konum=konum,
        )
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
    adlar = {k.id: k.ad for k in await svc.kapilar(db)}
    return svc.kayit_satiri(kayit, adlar, koordinat=False)


@router.get("/aydinlatma")
async def aydinlatma(db: DbDep, user: CurrentUser) -> dict[str, Any]:
    return {
        "surum": svc.AYDINLATMA_SURUMU,
        "metin": svc.AYDINLATMA_METNI,
        "okundu": await svc.aydinlatma_okundu_mu(db, user.id),
    }


@router.post("/aydinlatma/okudum")
async def aydinlatma_okudum(
    request: Request, db: DbDep, user: CurrentUser, clock: ClockDep
) -> dict[str, bool]:
    await svc.aydinlatma_oku(db, user, clock.now(), client_ip(request))
    await db.commit()
    return {"okundu": True}


@router.get("/kisiler")
async def kisiler(db: DbDep, user: CurrentUser) -> list[dict[str, Any]]:
    sorgu = select(User.id, User.full_name).where(
        User.is_active.is_(True), User.ayrilis_tarihi.is_(None), User.account_id.is_(None)
    )
    if not user.has(svc.IZIN):
        sorgu = sorgu.where(or_(User.id == user.id, User.yonetici_id == user.id))
    satirlar = (await db.execute(sorgu.order_by(User.full_name))).all()
    return [{"id": i, "ad": ad} for i, ad in satirlar]


@router.get("/ay")
async def ay(
    db: DbDep,
    user: CurrentUser,
    clock: ClockDep,
    yil: int | None = None,
    ay: int | None = None,
    kisi_id: int | None = None,
) -> dict[str, Any]:
    kisi = user if kisi_id is None or kisi_id == user.id else await db.get(User, kisi_id)
    if kisi is None or not svc.gorebilir_mi(user, kisi):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kişi bulunamadı")
    bugun_ = yerel_gun(clock.now())
    try:
        return await svc.ay(
            db,
            kisi,
            yil or bugun_.year,
            ay or bugun_.month,
            clock.now(),
            koordinat=user.has(svc.IZIN),
        )
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc


@router.get("/kapilar")
async def kapilar(db: DbDep, user: Yonetici) -> list[dict[str, Any]]:
    return [
        {
            "id": k.id,
            "ad": k.ad,
            "tanitildi": k.created_at.isoformat(),
            # ERP'nin ürettiği QR'da kod (yazdırma); dışarıdan tanıtılanda null.
            "qr_kodu": k.qr_kodu,
        }
        for k in await svc.kapilar(db)
    ]


@router.post("/kapilar", status_code=status.HTTP_201_CREATED)
async def kapi_tanit(govde: KapiIn, request: Request, db: DbDep, user: Yonetici) -> dict[str, Any]:
    try:
        kapi = await svc.kapi_tanit(
            db, user, ad=govde.ad, qr_metni=govde.qr_metni, ip=client_ip(request)
        )
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
    return {"id": kapi.id, "ad": kapi.ad}


@router.post("/kapilar/yeni-qr", status_code=status.HTTP_201_CREATED)
async def kapi_olustur(
    govde: YeniKapiIn, request: Request, db: DbDep, user: Yonetici
) -> dict[str, Any]:
    """Telefon kamerasıyla okutulacak, ERP adresli yeni kapı QR'ı."""
    try:
        kapi = await svc.kapi_olustur(db, user, ad=govde.ad, ip=client_ip(request))
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
    return {"id": kapi.id, "ad": kapi.ad, "qr_kodu": kapi.qr_kodu}


@router.delete("/kapilar/{kapi_id}", status_code=status.HTTP_204_NO_CONTENT)
async def kapi_kaldir(kapi_id: int, request: Request, db: DbDep, user: Yonetici) -> None:
    try:
        await svc.kapi_kaldir(db, user, kapi_id, ip=client_ip(request))
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
