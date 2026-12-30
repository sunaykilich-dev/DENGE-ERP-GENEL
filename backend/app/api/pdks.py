"""PDKS uçları (aşama 1; kurallar `services/pdks.py`).

- `GET /api/pdks/bugun`: kendi bugünüm + sıradaki yön.
- `POST /api/pdks/basis`: giriş/çıkış (düğme ya da `qr_metni` ile kapı QR'ı).
- `GET /api/pdks/aydinlatma`, `POST /api/pdks/aydinlatma/okudum`.
- `GET /api/pdks/ay?yil&ay&kisi_id`: aylık gün özetleri (K5 kapsamı).
- `GET /api/pdks/kisiler`: görebildiğim kişiler (kendim, ekibim, İK'ya hepsi).
- `GET/POST/DELETE /api/pdks/kapilar`: kapı QR'ı (`pdks.yonet`).
- `PUT /api/pdks/kapilar/{id}/konum`: kapının yeri ve yarıçapı (`pdks.yonet`).
- `POST /api/pdks/kapilar/yeni-qr`: ERP adresli kapı QR'ı üretir (telefon kamerası; `pdks.yonet`).
- `GET /api/pdks/gun`, `/hafta`, `/ay-toplu`: görülebilen bütün personel (Tüm personel).
"""

from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.api.deps import (
    ClockDep,
    CurrentUser,
    DbDep,
    client_ip,
    require_permission,
    uygulama_oturumu_mu,
)
from app.models import User
from app.services import mesai_bildirim
from app.services import pdks as svc
from app.services import pdks_toplu as toplu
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


class KapiKonumIn(BaseModel):
    enlem: float = Field(ge=-90, le=90)
    boylam: float = Field(ge=-180, le=180)
    yaricap_m: int = Field(default=svc.VARSAYILAN_YARICAP_M, ge=50, le=2000)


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
    # Uygulama oturumu ofis ağı kısıtından muaftır; QR'sız (konumsuz) kayıt
    # kabul edilseydi elle gönderilen istekle evden giriş yazılabilirdi.
    if uygulama_oturumu_mu(user) and govde.qr_metni is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            {"mesaj": "Mesai kaydı için kapıdaki QR'ı okutun.", "neden": "QR_GEREKLI"},
        )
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
    return [{"id": k.id, "ad": k.full_name} for k in await toplu.gorunen_kisiler(db, user)]


@router.get("/gun")
async def gun(
    db: DbDep, user: CurrentUser, clock: ClockDep, gun: date | None = None
) -> dict[str, Any]:
    """Günlük takip: görülebilen bütün personelin o günkü giriş-çıkışı."""
    try:
        return await toplu.gun(db, user, gun or yerel_gun(clock.now()), clock.now())
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc


@router.get("/hafta")
async def hafta(
    db: DbDep, user: CurrentUser, clock: ClockDep, gun: date | None = None
) -> dict[str, Any]:
    """Haftalık takip: `gun`ün haftası, görülebilen bütün personel gün gün."""
    try:
        return await toplu.hafta(db, user, gun or yerel_gun(clock.now()), clock.now())
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc


@router.get("/ay-toplu")
async def ay_toplu(
    db: DbDep, user: CurrentUser, clock: ClockDep, yil: int, ay: int
) -> dict[str, Any]:
    """Görülebilen bütün personelin ay özeti (kişi başına bir satır)."""
    try:
        return await toplu.ay(db, user, yil, ay, clock.now())
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc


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
        sonuc = await svc.ay(
            db,
            kisi,
            yil or bugun_.year,
            ay or bugun_.month,
            clock.now(),
            koordinat=user.has(svc.IZIN),
        )
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc
    if gunler := sonuc["gunler"]:
        tarihler = [date.fromisoformat(g["gun"]) for g in gunler]
        t = await mesai_bildirim.takvim(db, tarihler[-1], tarihler[0], [kisi.id])
        for g, tarih in zip(gunler, tarihler, strict=True):
            toplu.nedeni_isle(g, t, kisi.id, tarih)
        sonuc["sayac"] = toplu.say(gunler)
    return sonuc


@router.get("/kapilar")
async def kapilar(db: DbDep, user: Yonetici) -> list[dict[str, Any]]:
    return [
        {
            "id": k.id,
            "ad": k.ad,
            "tanitildi": k.created_at.isoformat(),
            # ERP'nin ürettiği QR'da kod (yazdırma); dışarıdan tanıtılanda null.
            "qr_kodu": k.qr_kodu,
            **svc.kapi_yeri(k),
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


@router.put("/kapilar/{kapi_id}/konum")
async def kapi_konumu(
    kapi_id: int, govde: KapiKonumIn, request: Request, db: DbDep, user: Yonetici
) -> dict[str, Any]:
    try:
        kapi = await svc.kapi_konumu(
            db,
            user,
            kapi_id,
            konum=KonumOkuma(govde.enlem, govde.boylam),
            yaricap_m=govde.yaricap_m,
            ip=client_ip(request),
        )
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
    return {"id": kapi.id, "ad": kapi.ad, **svc.kapi_yeri(kapi)}


@router.delete("/kapilar/{kapi_id}", status_code=status.HTTP_204_NO_CONTENT)
async def kapi_kaldir(kapi_id: int, request: Request, db: DbDep, user: Yonetici) -> None:
    try:
        await svc.kapi_kaldir(db, user, kapi_id, ip=client_ip(request))
    except svc.PdksHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
