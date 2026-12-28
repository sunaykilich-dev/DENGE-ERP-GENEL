"""Araç kullanım kuralları (kurallar `services/arac_takip.py`).

- `POST /api/arac-takip/veri`: araç takip sistemi kendi anahtarıyla gönderir
  (`X-Arac-Anahtari`); kullanıcı oturumu istemez.
- `GET /api/arac-takip/ihlaller`: kendim, ekibim; `arac_takip.yonet` hepsi.
- `GET/POST/DELETE /api/arac-takip/cikislar`: şehir dışı / uzun yol bildirimi.
- `GET/PATCH /api/arac-takip/ayarlar`, `POST .../anahtar`: `arac_takip.yonet`.
"""

import secrets
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import AwareDatetime, BaseModel, Field, model_validator
from sqlalchemy import select

from app.api import _modul_ayar
from app.api.deps import ClockDep, CurrentUser, DbDep, client_ip, require_permission
from app.models import User
from app.services import arac_takip as svc
from app.services import audit, whatsapp
from app.services import settings as ayar_svc

router = APIRouter(prefix="/api/arac-takip", tags=["arac-takip"])

Yonetici = Annotated[User, Depends(require_permission(svc.IZIN))]

AYARLAR = (
    "arac_bildirim_acik",
    "arac_aksam_saati",
    "arac_gece_saati",
    "arac_sabah_saati",
    "arac_cumartesi_saati",
    "arac_gunluk_km_siniri",
    "arac_izinli_iller",
    "arac_merkez_enlem",
    "arac_merkez_boylam",
    "arac_sehir_yaricap_km",
    "arac_bildirim_yonetici_idleri",
    "arac_veri_saklama_gun",
)


class OkumaIn(BaseModel):
    plaka: str = Field(min_length=2, max_length=20)
    zaman: AwareDatetime
    kontak: bool | None = None
    hiz: int | None = Field(default=None, ge=0, le=400)
    enlem: float | None = Field(default=None, ge=-90, le=90)
    boylam: float | None = Field(default=None, ge=-180, le=180)
    km_sayaci: float | None = Field(default=None, ge=0, le=9_999_999)
    il: str | None = Field(default=None, max_length=60)

    @model_validator(mode="after")
    def _koordinat(self) -> "OkumaIn":
        if (self.enlem is None) != (self.boylam is None):
            raise ValueError("enlem ve boylam birlikte gönderilmeli")
        return self


class VeriIn(BaseModel):
    kayitlar: list[OkumaIn] = Field(min_length=1, max_length=1000)


class CikisIn(BaseModel):
    arac_id: int
    baslangic: date
    bitis: date
    yer: str = Field(min_length=2, max_length=120)
    neden: str = Field(min_length=3, max_length=300)


def _hata(exc: svc.AracTakipHatasi) -> HTTPException:
    return HTTPException(exc.kod, str(exc))


@router.post("/veri", status_code=status.HTTP_202_ACCEPTED)
async def veri(
    govde: VeriIn,
    db: DbDep,
    clock: ClockDep,
    x_arac_anahtari: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    if not svc.anahtar_uygun(x_arac_anahtari, await ayar_svc.get(db, "arac_takip_anahtari")):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Araç takip anahtarı geçersiz")
    try:
        sonuc = await svc.veri_al(
            db,
            [
                svc.Okuma(
                    plaka=k.plaka,
                    an=k.zaman,
                    kontak=k.kontak,
                    hiz=k.hiz,
                    enlem=k.enlem,
                    boylam=k.boylam,
                    km_sayaci=k.km_sayaci,
                    il=k.il,
                )
                for k in govde.kayitlar
            ],
            clock,
        )
    except svc.AracTakipHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
    return sonuc


@router.get("/ihlaller")
async def ihlaller(db: DbDep, user: CurrentUser, ilk: date, son: date) -> list[dict[str, Any]]:
    return await svc.ihlaller(db, user, ilk, son)


@router.get("/araclar")
async def araclar(db: DbDep, user: CurrentUser) -> list[dict[str, Any]]:
    return await svc.araclar(db, user)


@router.get("/cikislar")
async def cikislar(db: DbDep, user: CurrentUser) -> list[dict[str, Any]]:
    return await svc.cikislar(db, user)


@router.post("/cikislar", status_code=status.HTTP_201_CREATED)
async def cikis_ekle(
    govde: CikisIn, request: Request, db: DbDep, user: CurrentUser, clock: ClockDep
) -> dict[str, int]:
    try:
        c = await svc.cikis_ekle(
            db,
            user,
            arac_id=govde.arac_id,
            baslangic=govde.baslangic,
            bitis=govde.bitis,
            yer=govde.yer,
            neden=govde.neden,
            an=clock.now(),
            ip=client_ip(request),
        )
    except svc.AracTakipHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()
    return {"id": c.id}


@router.delete("/cikislar/{cikis_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cikis_sil(
    cikis_id: int, request: Request, db: DbDep, user: CurrentUser, clock: ClockDep
) -> None:
    try:
        await svc.cikis_sil(db, user, cikis_id, an=clock.now(), ip=client_ip(request))
    except svc.AracTakipHatasi as exc:
        raise _hata(exc) from exc
    await db.commit()


async def _ayar_cevabi(db: DbDep, degerler: dict[str, Any]) -> dict[str, Any]:
    kisiler = await db.execute(
        select(User.id, User.full_name)
        .where(User.is_active.is_(True), User.ayrilis_tarihi.is_(None), User.account_id.is_(None))
        .order_by(User.full_name)
    )
    return {
        "degerler": degerler,
        "anahtar_var": bool(await ayar_svc.get(db, "arac_takip_anahtari")),
        "whatsapp_acik": await ayar_svc.get(db, "whatsapp_acik"),
        "son_veri": await svc.son_veri(db),
        "kisiler": [{"id": i, "ad": ad} for i, ad in kisiler],
    }


@router.get("/ayarlar")
async def ayarlar(db: DbDep, user: Yonetici) -> dict[str, Any]:
    return await _ayar_cevabi(db, await _modul_ayar.oku(db, AYARLAR))


@router.patch("/ayarlar")
async def ayar_yaz(
    degerler: dict[str, Any], request: Request, db: DbDep, user: Yonetici
) -> dict[str, Any]:
    sonra = await _modul_ayar.yaz(db, AYARLAR, degerler, user, client_ip(request))
    await db.commit()
    return await _ayar_cevabi(db, sonra)


@router.post("/anahtar")
async def anahtar_uret(request: Request, db: DbDep, user: Yonetici) -> dict[str, str]:
    """Yeni anahtar üretir; yalnız bu yanıtta görünür, eskisi geçersiz olur."""
    anahtar = secrets.token_urlsafe(32)
    await ayar_svc.set_many(db, {"arac_takip_anahtari": anahtar}, user.id)
    await audit.log(
        db, "settings", "arac_takip_anahtari_yenile", user_id=user.id, ip=client_ip(request)
    )
    await db.commit()
    return {"anahtar": anahtar}


@router.get("/mesajlar")
async def mesajlar(db: DbDep, user: Yonetici) -> list[dict[str, Any]]:
    return await whatsapp.liste(db, (svc.MODUL,))
