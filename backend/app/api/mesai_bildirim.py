"""Mesaiye geç kalma bildirimi ve savunma süreci.

Kurallar `services/mesai_bildirim.py` ve `services/savunma.py`'de. Takip, tatil,
muafiyet, ayar ve mesaj listesi `pdks.yonet` ister. Savunma dosyasını kişi
kendisi, İK ve Genel Müdür onayına gelmişse onaylayan görür; kapsam serviste.
"""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api import _modul_ayar
from app.api.deps import ClockDep, CurrentUser, DbDep, client_ip, require_permission
from app.models import MesaiMuafiyeti, ResmiTatil, SavunmaSureci, User
from app.services import audit, mesai_bildirim, pdks, savunma, whatsapp
from app.services import settings as ayar_svc
from app.services.teknik_servis.yerel_zaman import yerel_gun

router = APIRouter(prefix="/api/mesai-bildirim", tags=["mesai-bildirim"])

Yonetici = Annotated[User, Depends(require_permission(pdks.IZIN))]
Onaylayan = Annotated[User, Depends(require_permission(savunma.FESIH_IZNI))]
SistemYoneticisi = Annotated[User, Depends(require_permission("sistem.ayar"))]

AYARLAR = (
    "pdks_mesai_baslangic",
    "pdks_mesai_bitis",
    "pdks_tolerans_dk",
    "mesai_bildirim_acik",
    "mesai_bildirim_saat_1",
    "mesai_bildirim_saat_2",
    "mesai_savunma_acik",
    "mesai_savunma_esik_gun",
    "mesai_savunma_sure_gun",
    "savunma_talep_metni",
    "savunma_imtina_metni",
)


class TatilIn(BaseModel):
    gun: date
    ad: str = Field(min_length=2, max_length=80)


class MuafiyetIn(BaseModel):
    user_id: int
    neden: str = Field(min_length=3, max_length=200)


class SurumIn(BaseModel):
    version: int


class YanitIn(SurumIn):
    metin: str = Field(max_length=10_000)


class NotIn(SurumIn):
    notu: str = Field(default="", max_length=2000)


class TebligIn(SurumIn):
    tarih: date


class SureIn(SurumIn):
    gun: int = Field(ge=1, le=10)


class KararIn(NotIn):
    onay: bool


# ---------------------------------------------------------------- takip ve ayar


@router.get("/ay")
async def ay(
    db: DbDep,
    user: Yonetici,
    clock: ClockDep,
    yil: Annotated[int | None, Query(ge=2020, le=2100)] = None,
    ay: Annotated[int | None, Query(ge=1, le=12)] = None,
) -> dict[str, Any]:
    bugun = yerel_gun(clock.now())
    return await mesai_bildirim.ay_ozeti(db, yil or bugun.year, ay or bugun.month, clock)


async def _ayar_cevabi(db: DbDep, degerler: dict[str, Any]) -> dict[str, Any]:
    hepsi = await ayar_svc.get_all(db)
    return {
        "degerler": degerler,
        "whatsapp_acik": hepsi["whatsapp_acik"],
        "whatsapp_hazir": whatsapp.yapilandirildi_mi(hepsi),
        "yer_tutucular": savunma.YER_TUTUCULAR,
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


@router.get("/tatiller")
async def tatiller(db: DbDep, user: Yonetici) -> list[dict[str, Any]]:
    satirlar = await db.scalars(select(ResmiTatil).order_by(ResmiTatil.gun.desc()))
    return [{"id": t.id, "gun": t.gun.isoformat(), "ad": t.ad} for t in satirlar]


@router.post("/tatiller", status_code=status.HTTP_201_CREATED)
async def tatil_ekle(govde: TatilIn, request: Request, db: DbDep, user: Yonetici) -> dict[str, int]:
    t = ResmiTatil(gun=govde.gun, ad=govde.ad.strip(), created_by=user.id)
    db.add(t)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu gün zaten kayıtlı") from exc
    await audit.log(
        db, "resmi_tatil", "ekle", entity_id=t.id,
        new_value={"gun": govde.gun.isoformat(), "ad": t.ad},
        user_id=user.id, ip=client_ip(request),
    )  # fmt: skip
    await db.commit()
    return {"id": t.id}


@router.delete("/tatiller/{tatil_id}", status_code=status.HTTP_204_NO_CONTENT)
async def tatil_sil(tatil_id: int, request: Request, db: DbDep, user: Yonetici) -> None:
    t = await db.get(ResmiTatil, tatil_id)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kayıt bulunamadı")
    await audit.log(
        db, "resmi_tatil", "sil", entity_id=t.id,
        old_value={"gun": t.gun.isoformat(), "ad": t.ad}, user_id=user.id, ip=client_ip(request),
    )  # fmt: skip
    await db.delete(t)
    await db.commit()


@router.get("/muafiyetler")
async def muafiyetler(db: DbDep, user: Yonetici) -> list[dict[str, Any]]:
    satirlar = await db.execute(
        select(MesaiMuafiyeti, User.full_name)
        .join(User, User.id == MesaiMuafiyeti.user_id)
        .order_by(User.full_name)
    )
    return [{"id": m.id, "user_id": m.user_id, "ad": ad, "neden": m.neden} for m, ad in satirlar]


@router.post("/muafiyetler", status_code=status.HTTP_201_CREATED)
async def muafiyet_ekle(
    govde: MuafiyetIn, request: Request, db: DbDep, user: Yonetici
) -> dict[str, int]:
    kisi = await db.get(User, govde.user_id)
    if kisi is None or kisi.account_id is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kişi bulunamadı")
    if kisi.id == user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Kendinizi muaf tutamazsınız.")
    m = MesaiMuafiyeti(user_id=kisi.id, neden=govde.neden.strip(), created_by=user.id)
    db.add(m)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Kişi zaten muaf") from exc
    await audit.log(
        db, "mesai_muafiyeti", "ekle", entity_id=m.id, new_value={"user_id": kisi.id},
        user_id=user.id, ip=client_ip(request), is_personal_data=True,
    )  # fmt: skip
    await db.commit()
    return {"id": m.id}


@router.delete("/muafiyetler/{muafiyet_id}", status_code=status.HTTP_204_NO_CONTENT)
async def muafiyet_sil(muafiyet_id: int, request: Request, db: DbDep, user: Yonetici) -> None:
    m = await db.get(MesaiMuafiyeti, muafiyet_id)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Kayıt bulunamadı")
    await audit.log(
        db, "mesai_muafiyeti", "sil", entity_id=m.id, old_value={"user_id": m.user_id},
        user_id=user.id, ip=client_ip(request), is_personal_data=True,
    )  # fmt: skip
    await db.delete(m)
    await db.commit()


@router.get("/mesajlar")
async def mesajlar(db: DbDep, user: Yonetici) -> list[dict[str, Any]]:
    return await whatsapp.liste(db, (mesai_bildirim.MODUL, savunma.MODUL))


@router.get("/sablonlar")
async def sablonlar(db: DbDep, user: SistemYoneticisi) -> list[dict[str, str]]:
    """Meta'ya aynı ad ve metinle açılacak şablonlar."""
    return [
        {"ad": ad, "baslik": s.baslik, "metin": s.metin} for ad, s in whatsapp.SABLONLAR.items()
    ]


@router.post("/whatsapp-deneme", status_code=status.HTTP_202_ACCEPTED)
async def whatsapp_deneme(db: DbDep, user: SistemYoneticisi, clock: ClockDep) -> dict[str, str]:
    """Bağlantıyı denemek için yalnız isteyen kişinin kendi iş cebine mesaj."""
    if whatsapp.telefon_e164(user.is_cep) is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Önce kendi iş cebinizi kaydedin.")
    if not await ayar_svc.get(db, "whatsapp_acik"):
        raise HTTPException(status.HTTP_409_CONFLICT, "WhatsApp gönderimi kapalı.")
    an = clock.now()
    await whatsapp.ekle(
        db, user, modul="TEST", sablon="denge_deneme", parametreler=[user.full_name],
        anahtar=f"TEST:{user.id}:{an.isoformat(timespec='minutes')}", an=an,
    )  # fmt: skip
    await db.commit()
    return {"mesaj": "Deneme mesajı sıraya alındı"}


# ---------------------------------------------------------------- savunma


def _hata(exc: savunma.SavunmaHatasi) -> HTTPException:
    return HTTPException(exc.kod, str(exc))


async def _getir(db: DbDep, user: User, kimlik: int, *, kilitle: bool = True) -> SavunmaSureci:
    try:
        return await savunma.getir(db, user, kimlik, kilitle=kilitle)
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc


async def _bitir(db: DbDep, s: SavunmaSureci, user: User) -> dict[str, Any]:
    await db.commit()
    await db.refresh(s)
    return await savunma.cikti(db, s, user)


@router.get("/savunma")
async def savunma_listesi(db: DbDep, user: CurrentUser) -> list[dict[str, Any]]:
    return [await savunma.cikti(db, s, user) for s in await savunma.liste(db, user)]


@router.post("/savunma/{kimlik}/goruldu")
async def savunma_goruldu(
    kimlik: int, db: DbDep, user: CurrentUser, clock: ClockDep
) -> dict[str, Any]:
    s = await _getir(db, user, kimlik)
    await savunma.goruldu(db, s, user, clock.now())
    return await _bitir(db, s, user)


@router.post("/savunma/{kimlik}/yanit")
async def savunma_yanit(
    kimlik: int, govde: YanitIn, request: Request, db: DbDep, user: CurrentUser, clock: ClockDep
) -> dict[str, Any]:
    s = await _getir(db, user, kimlik)
    try:
        await savunma.savunma_yaz(
            db, s, user, metin=govde.metin, version=govde.version,
            an=clock.now(), ip=client_ip(request),
        )  # fmt: skip
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc
    return await _bitir(db, s, user)


@router.post("/savunma/{kimlik}/teblig")
async def savunma_teblig(
    kimlik: int, govde: TebligIn, request: Request, db: DbDep, user: Yonetici, clock: ClockDep
) -> dict[str, Any]:
    s = await _getir(db, user, kimlik)
    try:
        await savunma.teblig(
            db, s, user, tarih=govde.tarih, version=govde.version,
            an=clock.now(), ip=client_ip(request),
        )  # fmt: skip
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc
    return await _bitir(db, s, user)


@router.post("/savunma/{kimlik}/sure-uzat")
async def savunma_sure_uzat(
    kimlik: int, govde: SureIn, request: Request, db: DbDep, user: Yonetici, clock: ClockDep
) -> dict[str, Any]:
    s = await _getir(db, user, kimlik)
    try:
        await savunma.sure_uzat(
            db, s, user, gun=govde.gun, version=govde.version,
            an=clock.now(), ip=client_ip(request),
        )  # fmt: skip
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc
    return await _bitir(db, s, user)


@router.post("/savunma/{kimlik}/kapat")
async def savunma_kapat(
    kimlik: int, govde: NotIn, request: Request, db: DbDep, user: Yonetici
) -> dict[str, Any]:
    s = await _getir(db, user, kimlik)
    try:
        await savunma.kapat(
            db, s, user, notu=govde.notu, version=govde.version, ip=client_ip(request)
        )
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc
    return await _bitir(db, s, user)


@router.post("/savunma/{kimlik}/gm-gonder")
async def savunma_gm_gonder(
    kimlik: int, govde: NotIn, request: Request, db: DbDep, user: Yonetici
) -> dict[str, Any]:
    s = await _getir(db, user, kimlik)
    try:
        await savunma.gm_gonder(
            db, s, user, notu=govde.notu, version=govde.version, ip=client_ip(request)
        )
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc
    return await _bitir(db, s, user)


@router.post("/savunma/{kimlik}/gm-karar")
async def savunma_gm_karar(
    kimlik: int, govde: KararIn, request: Request, db: DbDep, user: Onaylayan, clock: ClockDep
) -> dict[str, Any]:
    s = await _getir(db, user, kimlik)
    try:
        await savunma.gm_karar(
            db, s, user, onay=govde.onay, notu=govde.notu, version=govde.version,
            an=clock.now(), ip=client_ip(request),
        )  # fmt: skip
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc
    return await _bitir(db, s, user)


@router.get("/savunma/{kimlik}/yazi", response_class=HTMLResponse)
async def savunma_yazisi(
    kimlik: int, db: DbDep, user: CurrentUser, tur: str = Query("talep", pattern="^(talep|imtina)$")
) -> HTMLResponse:
    """İmza karşılığı verilecek yazı (yazdırılır)."""
    s = await _getir(db, user, kimlik, kilitle=False)
    try:
        return HTMLResponse(await savunma.yazi_html(db, s, tur))
    except savunma.SavunmaHatasi as exc:
        raise _hata(exc) from exc
