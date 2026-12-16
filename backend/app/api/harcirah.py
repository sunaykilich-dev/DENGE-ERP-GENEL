"""Saha personeli yol harcırahı uçları (2026-12-16).

- Görevlendirme (servis işine bağlı): şef planlarken personel, il, gidiş–dönüş,
  ulaşım girer; motor tahmini masrafı çıkarır. Yazma `servis.planla`; okuma
  `servis.planla` ya da `maliyet.gor` (tutar içerir). İş kapsamı planlama
  ekranıyla aynı: kapsam dışı iş 404.
- Tarife ve il grupları: okuma `servis.planla` ya da `maliyet.gor`; yazma
  `maliyet.gor` + `maliyet.yaz` (işçilik tarifesiyle aynı kapı).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import ClockDep, DbDep, client_ip, require_any_permission, require_permission
from app.models import ServiceOrder, User
from app.models.harcirah import (
    KADEME_ADLARI,
    KADEMELER,
    TARIFE_KALEM_ADLARI,
    TARIFE_KALEMLERI,
    HarcirahIlGrubu,
)
from app.services.teknik_servis import harcirah as svc
from app.services.teknik_servis import kapsam
from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi

router = APIRouter(prefix="/api/teknik-servis/harcirah", tags=["harcirah"])

Okuyucu = Annotated[User, Depends(require_any_permission("servis.planla", "maliyet.gor"))]
Planlayici = Annotated[User, Depends(require_permission("servis.planla"))]
TarifeYazici = Annotated[User, Depends(require_permission("maliyet.gor", "maliyet.yaz"))]


def _hata(exc: Exception) -> JSONResponse:
    if isinstance(exc, svc.HarcirahTarifeEksik):
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"detail": str(exc), "kod": "TARIFE_EKSIK", "eksikler": exc.eksikler},
        )
    if isinstance(exc, ServisHatasi):
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})
    return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"detail": str(exc)})


async def _kapsamli_is(db, user: User, is_id: int) -> ServiceOrder:
    so = await db.get(ServiceOrder, is_id)
    if so is None or so.is_deleted or await kapsam.is_erisimi_yok_mu(db, user, so):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Servis işi bulunamadı")
    return so


class GorevIn(BaseModel):
    personel_idler: list[int] = Field(min_length=1, max_length=svc.AZAMI_KISI)
    il: str = Field(min_length=1, max_length=80)
    lokasyon_metni: str | None = Field(default=None, max_length=300)
    gidis_tarihi: date
    donus_tarihi: date
    ulasim_turu: str = Field(max_length=14)
    arac_km: int | None = None
    bilet_tutari: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    diger_tutar: Decimal | None = Field(default=None, max_digits=12, decimal_places=2)
    diger_notu: str | None = Field(default=None, max_length=300)
    notlar: str | None = Field(default=None, max_length=2000)
    version: int | None = None

    def girdi(self) -> svc.GorevGirdisi:
        return svc.GorevGirdisi(
            personel_idler=self.personel_idler,
            il=self.il,
            lokasyon_metni=self.lokasyon_metni,
            gidis_tarihi=self.gidis_tarihi,
            donus_tarihi=self.donus_tarihi,
            ulasim_turu=self.ulasim_turu,
            arac_km=self.arac_km,
            bilet_tutari=self.bilet_tutari,
            diger_tutar=self.diger_tutar,
            diger_notu=self.diger_notu,
            notlar=self.notlar,
        )


@router.get("/secenekler")
async def secenekler(_: Okuyucu) -> dict[str, Any]:
    return {
        "kademeler": [{"kod": k, "ad": KADEME_ADLARI[k]} for k in KADEMELER],
        "kalemler": [{"kod": k, "ad": TARIFE_KALEM_ADLARI[k]} for k in TARIFE_KALEMLERI],
        "ulasim_turleri": [{"kod": k, "ad": a} for k, a in svc.ULASIM_ADLARI.items()],
    }


@router.get("/isler/{is_id}")
async def gorevlendirme_getir(is_id: int, db: DbDep, user: Okuyucu) -> dict[str, Any]:
    """İşin görevlendirmesi (yoksa null) + yeni kayıt için il/lokasyon önerisi."""
    so = await _kapsamli_is(db, user, is_id)
    kayit = await svc.gorevlendirme(db, so.id)
    return {
        "gorevlendirme": await svc.cikti(db, kayit) if kayit else None,
        "oneri": await svc.oneri(db, so),
    }


@router.post("/isler/{is_id}/hesapla", response_model=None)
async def hesapla(is_id: int, payload: GorevIn, db: DbDep, user: Planlayici) -> Any:
    """Kaydetmeden ön hesap (form değiştikçe)."""
    await _kapsamli_is(db, user, is_id)
    try:
        sonuc = await svc.hesapla(db, payload.girdi())
    except (ServisHatasi, ServisGirdiHatasi) as exc:
        return _hata(exc)
    return sonuc.sozluk()


@router.put("/isler/{is_id}", response_model=None)
async def gorevlendirme_yaz(
    is_id: int, payload: GorevIn, request: Request, db: DbDep, clock: ClockDep, user: Planlayici
) -> Any:
    so = await _kapsamli_is(db, user, is_id)
    try:
        kayit = await svc.kaydet(
            db,
            so,
            payload.girdi(),
            user=user,
            clock=clock,
            version=payload.version,
            ip=client_ip(request),
        )
    except (ServisHatasi, ServisGirdiHatasi) as exc:
        await db.rollback()
        return _hata(exc)
    await db.commit()
    return await svc.cikti(db, kayit)


@router.delete("/isler/{is_id}", status_code=status.HTTP_204_NO_CONTENT)
async def gorevlendirme_sil(is_id: int, request: Request, db: DbDep, user: Planlayici) -> None:
    so = await _kapsamli_is(db, user, is_id)
    await svc.sil(db, so, user=user, ip=client_ip(request))
    await db.commit()


# --- Tarife ve il grupları ----------------------------------------------------------


class TarifeIn(BaseModel):
    kalem: str = Field(max_length=12)
    il_grubu_id: int | None = None
    kademe: str | None = Field(default=None, max_length=12)
    tutar: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    gecerlilik: date
    gerekce: str | None = Field(default=None, max_length=300)


class IllerIn(BaseModel):
    grup_id: int
    iller: list[str] = Field(default_factory=list, max_length=90)


@router.get("/tarifeler")
async def tarifeler(db: DbDep, _: Okuyucu) -> list[dict[str, Any]]:
    gruplar = dict((await db.execute(select(HarcirahIlGrubu.id, HarcirahIlGrubu.ad))).all())
    giren_idler = {t.created_by for t in await svc.tarifeler(db) if t.created_by}
    adlar = (
        dict(
            (
                await db.execute(select(User.id, User.full_name).where(User.id.in_(giren_idler)))
            ).all()
        )
        if giren_idler
        else {}
    )
    return [
        {
            "id": t.id,
            "kalem": t.kalem,
            "kalem_adi": TARIFE_KALEM_ADLARI[t.kalem],
            "il_grubu_id": t.il_grubu_id,
            "il_grubu": gruplar.get(t.il_grubu_id) if t.il_grubu_id else None,
            "kademe": t.kademe,
            "kademe_adi": KADEME_ADLARI.get(t.kademe) if t.kademe else None,
            "tutar": t.tutar,
            "valid_from": t.valid_from,
            "valid_to": t.valid_to,
            "gerekce": t.gerekce,
            "giren": adlar.get(t.created_by),
        }
        for t in await svc.tarifeler(db)
    ]


@router.post("/tarifeler", status_code=status.HTTP_201_CREATED, response_model=None)
async def tarife_ekle(payload: TarifeIn, request: Request, db: DbDep, user: TarifeYazici) -> Any:
    try:
        t = await svc.tarife_ekle(
            db,
            kalem=payload.kalem,
            il_grubu_id=payload.il_grubu_id,
            kademe=payload.kademe,
            tutar=payload.tutar,
            gecerlilik=payload.gecerlilik,
            gerekce=payload.gerekce,
            user=user,
            ip=client_ip(request),
        )
    except (ServisHatasi, ServisGirdiHatasi) as exc:
        await db.rollback()
        return _hata(exc)
    await db.commit()
    return {"id": t.id}


@router.get("/il-gruplari")
async def il_gruplari(db: DbDep, _: Okuyucu) -> list[dict[str, Any]]:
    return await svc.il_gruplari(db)


@router.put("/il-gruplari", response_model=None)
async def il_grubu_yaz(payload: IllerIn, request: Request, db: DbDep, user: TarifeYazici) -> Any:
    """Bir grubun illerini yazar (global katalog; birim kapsamı yok)."""
    try:
        await svc.il_grubu_illeri_yaz(
            db, payload.grup_id, payload.iller, user=user, ip=client_ip(request)
        )
    except (ServisHatasi, ServisGirdiHatasi) as exc:
        await db.rollback()
        return _hata(exc)
    await db.commit()
    return await svc.il_gruplari(db)
