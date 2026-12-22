"""Saha personeli yol harcırahı uçları (2026-12-16).

- Görevlendirme (servis işine bağlı): şef planlarken personel, il, gidiş–dönüş,
  ulaşım girer; motor tahmini masrafı çıkarır. Yazma `servis.planla`; okuma
  `servis.planla` ya da `maliyet.gor` (tutar içerir). İş kapsamı planlama
  ekranıyla aynı: kapsam dışı iş 404.
- Tarife ve il grupları: okuma `servis.planla` ya da `maliyet.gor`; yazma
  `maliyet.gor` + `maliyet.yaz` (işçilik tarifesiyle aynı kapı).
- Onay ve kapanış (2026-12-21, `/gorevlendirmeler/...`): şef (`servis.planla`,
  iş kapsamı) onaya gönderir / geri alır / masrafı iade eder / kapanışa
  gönderir; müdür `harcirah.onayla`; finans `harcirah.finans` (onay, avans,
  kapanış, ödeme). Personel yalnız KENDİ satırını görür, masrafını fişiyle
  girer ve gönderir (izin değil kimlik). Tam görünüm: müdür, finans,
  `maliyet.gor` ya da işi kapsamında olan planlayıcı; gerisi 404.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import (
    ClockDep,
    DbDep,
    client_ip,
    current_user,
    require_any_permission,
    require_permission,
)
from app.models import Account, ServiceOrder, User
from app.models.harcirah import (
    GOREV_DURUM_ADLARI,
    GOREV_DURUMLARI,
    KADEME_ADLARI,
    KADEMELER,
    MASRAF_KALEM_ADLARI,
    TARIFE_KALEM_ADLARI,
    TARIFE_KALEMLERI,
    HarcirahIlGrubu,
    HarcirahMasrafi,
    ServisGorevlendirme,
    ServisGorevlendirmeKisisi,
)
from app.services import storage as depo
from app.services.teknik_servis import ek_kapsam, kapsam
from app.services.teknik_servis import harcirah as svc
from app.services.teknik_servis import harcirah_akis as akis
from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi

router = APIRouter(prefix="/api/teknik-servis/harcirah", tags=["harcirah"])

Okuyucu = Annotated[User, Depends(require_any_permission("servis.planla", "maliyet.gor"))]
Planlayici = Annotated[User, Depends(require_permission("servis.planla"))]
TarifeYazici = Annotated[User, Depends(require_permission("maliyet.gor", "maliyet.yaz"))]
Kullanici = Annotated[User, Depends(current_user)]
Mudur = Annotated[User, Depends(require_permission("harcirah.onayla"))]
Finans = Annotated[User, Depends(require_permission("harcirah.finans"))]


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


@router.delete("/isler/{is_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def gorevlendirme_sil(is_id: int, request: Request, db: DbDep, user: Planlayici) -> Any:
    so = await _kapsamli_is(db, user, is_id)
    try:
        await svc.sil(db, so, user=user, ip=client_ip(request))
    except ServisHatasi as exc:
        await db.rollback()
        return _hata(exc)
    await db.commit()
    return None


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


# --- Onay, avans, masraf ve kapanış (2026-12-21) -----------------------------------------
# Ayrı önek (`/api/harcirah`): personel uçları izin değil KİMLİK ile açılır
# (kendi yolculuğu), PDKS gibi. Teknik servis uç sözleşmesi (her uç izin
# kapısıyla) bu uçlara uymaz; erişim her uçta açıkça denetlenir.

akis_router = APIRouter(prefix="/api/harcirah", tags=["harcirah"])

_FIS_TIPLERI = depo.GORSEL_TIPLERI | {"application/pdf"}


def _genis_mi(user: User) -> bool:
    return any(user.has(k) for k in ("harcirah.onayla", "harcirah.finans", "maliyet.gor"))


async def _planlayici_mi(db, user: User, kayit: ServisGorevlendirme) -> bool:
    if not user.has("servis.planla"):
        return False
    so = await db.get(ServiceOrder, kayit.service_order_id)
    return so is not None and not so.is_deleted and not await kapsam.is_erisimi_yok_mu(db, user, so)


async def _gorev(db, gid: int) -> ServisGorevlendirme:
    kayit = await akis.gorev_getir(db, gid)
    if kayit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görevlendirme bulunamadı")
    return kayit


async def _tam_gorev(db, user: User, gid: int) -> ServisGorevlendirme:
    """Bütün kişileri görebilen (müdür, finans, maliyet, kapsamlı planlayıcı)."""
    kayit = await _gorev(db, gid)
    if not (_genis_mi(user) or await _planlayici_mi(db, user, kayit)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görevlendirme bulunamadı")
    return kayit


async def _sef_gorev(db, user: User, gid: int) -> ServisGorevlendirme:
    kayit = await _gorev(db, gid)
    if not await _planlayici_mi(db, user, kayit):
        if _genis_mi(user):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu adımı işi planlayan şef yapar")
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görevlendirme bulunamadı")
    return kayit


async def _uygula(db, islem) -> Any:
    try:
        await islem
    except (ServisHatasi, ServisGirdiHatasi) as exc:
        await db.rollback()
        return _hata(exc)
    await db.commit()
    return None


async def _is_bilgileri(db, so_idler: list[int]) -> dict[int, dict[str, Any]]:
    if not so_idler:
        return {}
    satirlar = (
        await db.execute(
            select(
                ServiceOrder.id,
                ServiceOrder.so_no,
                ServiceOrder.konu,
                ServiceOrder.customer_name_raw,
                Account.title,
            )
            .outerjoin(Account, Account.id == ServiceOrder.customer_id)
            .where(ServiceOrder.id.in_(so_idler))
        )
    ).all()
    return {
        i: {"so_no": no, "konu": konu, "musteri": unvan or ham}
        for i, no, konu, ham, unvan in satirlar
    }


def _kisi_ozeti_sozluk(oz: akis.KisiOzeti, s: ServisGorevlendirmeKisisi, ad: str) -> dict:
    return {
        "user_id": s.user_id,
        "ad": ad,
        "kademe": s.kademe,
        "kademe_adi": KADEME_ADLARI[s.kademe],
        "planlanan_gun": s.gun,
        "gece": s.gece,
        "gun": oz.gun,
        "gunluk_birim": oz.gunluk_birim,
        "gunluk_hak": oz.gunluk_hak,
        "masraf": oz.masraf,
        "reddedilen": oz.reddedilen,
        "hak": oz.hak,
        "avans": oz.avans,
        "avans_odendi_at": s.avans_odendi_at,
        "net": oz.net,
        "tahmini": oz.tahmini,
        "masraf_gonderildi_at": s.masraf_gonderildi_at,
        "iade_notu": s.iade_notu,
        "odeme_at": s.odeme_at,
    }


async def _tam_mi(db, user: User, kayit: ServisGorevlendirme) -> bool:
    return _genis_mi(user) or await _planlayici_mi(db, user, kayit)


async def _detay(db, user: User, kayit: ServisGorevlendirme, *, tam: bool) -> dict[str, Any]:
    satirlar = await akis.kisiler(db, kayit.id)
    if not tam:
        satirlar = [s for s in satirlar if s.user_id == user.id]
    adlar = dict(
        (
            await db.execute(
                select(User.id, User.full_name).where(
                    User.id.in_(
                        [s.user_id for s in satirlar]
                        + [i for i in (kayit.mudur_onaylayan_id, kayit.finans_onaylayan_id) if i]
                    )
                )
            )
        ).all()
    )
    tum_masraf = await akis.masraflar(db, kayit, None if tam else user.id)
    kisiler_ = []
    for s in satirlar:
        kendi = [m for m in tum_masraf if m.user_id == s.user_id]
        d = _kisi_ozeti_sozluk(akis.kisi_ozeti(s, kendi), s, adlar.get(s.user_id) or "")
        d["masraflar"] = [akis.masraf_sozlugu(m) for m in kendi]
        kisiler_.append(d)
    planlayici = await _planlayici_mi(db, user, kayit)
    benim = next((s for s in satirlar if s.user_id == user.id), None)
    d = kayit.durum
    is_ = (await _is_bilgileri(db, [kayit.service_order_id])).get(kayit.service_order_id, {})
    return {
        "id": kayit.id,
        "version": kayit.version,
        "is_id": kayit.service_order_id,
        **is_,
        "il": kayit.il,
        "lokasyon_metni": kayit.lokasyon_metni,
        "gidis_tarihi": kayit.gidis_tarihi,
        "donus_tarihi": kayit.donus_tarihi,
        "ulasim_turu": kayit.ulasim_turu,
        "ulasim_adi": svc.ULASIM_ADLARI[kayit.ulasim_turu],
        "durum": d,
        "durum_adi": GOREV_DURUM_ADLARI[d],
        "tahmini_toplam": kayit.toplam if tam else None,
        "mudur_onaylayan": adlar.get(kayit.mudur_onaylayan_id),
        "mudur_onay_at": kayit.mudur_onay_at,
        "finans_onaylayan": adlar.get(kayit.finans_onaylayan_id),
        "finans_onay_at": kayit.finans_onay_at,
        "red_gerekcesi": kayit.red_gerekcesi,
        "red_adimi": kayit.red_adimi,
        "red_at": kayit.red_at,
        "kapandi_at": kayit.kapandi_at,
        "tam": tam,
        "kisiler": kisiler_,
        "yetkiler": {
            "ben": user.id,
            "sef": planlayici,
            "mudur": user.has("harcirah.onayla"),
            "finans": user.has("harcirah.finans"),
            "uye": benim is not None,
            "masraf_girer": benim is not None
            and d == "ONAYLANDI"
            and benim.masraf_gonderildi_at is None,
        },
    }


@akis_router.get("/gorevlendirmeler")
async def gorevlendirmeler(
    db: DbDep, user: Kullanici, kapsam_: str = "benim", durum: str | None = None
) -> list[dict[str, Any]]:
    """`kapsam_=benim`: kişinin kendi yolculukları (kendi özetiyle).
    `kapsam_=tum`: müdür, finans, maliyet ya da planlayıcı (iş kapsamıyla)."""
    if durum is not None and durum not in GOREV_DURUMLARI:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bilinmeyen durum")
    q = select(ServisGorevlendirme).order_by(ServisGorevlendirme.gidis_tarihi.desc())
    if durum:
        q = q.where(ServisGorevlendirme.durum == durum)
    if kapsam_ == "benim":
        q = q.where(
            ServisGorevlendirme.id.in_(
                select(ServisGorevlendirmeKisisi.gorevlendirme_id).where(
                    ServisGorevlendirmeKisisi.user_id == user.id
                )
            )
        )
    elif kapsam_ == "tum":
        if not (_genis_mi(user) or user.has("servis.planla")):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu liste için yetkiniz yok")
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "kapsam_ benim ya da tum olmalı")
    kayitlar = list((await db.scalars(q.limit(300))).all())
    if kapsam_ == "tum" and not _genis_mi(user):
        kayitlar = [k for k in kayitlar if await _planlayici_mi(db, user, k)]
    isler = await _is_bilgileri(db, [k.service_order_id for k in kayitlar])
    sonuc = []
    for k in kayitlar:
        satirlar = await akis.kisiler(db, k.id)
        d: dict[str, Any] = {
            "id": k.id,
            "is_id": k.service_order_id,
            **isler.get(k.service_order_id, {}),
            "il": k.il,
            "gidis_tarihi": k.gidis_tarihi,
            "donus_tarihi": k.donus_tarihi,
            "durum": k.durum,
            "durum_adi": GOREV_DURUM_ADLARI[k.durum],
            "kisi_sayisi": len(satirlar),
            "gonderen_sayisi": sum(1 for s in satirlar if s.masraf_gonderildi_at),
            "red_gerekcesi": k.red_gerekcesi,
        }
        if kapsam_ == "tum":
            d["tahmini_toplam"] = k.toplam
            if k.durum == "KAPANDI":
                d["gerceklesen_toplam"] = (await akis.gerceklesen_toplamlar(db, [k.id]))[k.id]
                d["odenmeyen_sayisi"] = sum(1 for s in satirlar if s.odeme_at is None)
        else:
            benim = next(s for s in satirlar if s.user_id == user.id)
            oz = akis.kisi_ozeti(benim, await akis.masraflar(db, k, user.id))
            d["benim"] = _kisi_ozeti_sozluk(oz, benim, user.full_name or "")
        sonuc.append(d)
    return sonuc


@akis_router.get("/gorevlendirmeler/{gid}")
async def gorevlendirme_detay(gid: int, db: DbDep, user: Kullanici) -> dict[str, Any]:
    kayit = await _gorev(db, gid)
    tam = await _tam_mi(db, user, kayit)
    if not tam and await akis.kisi_satiri(db, kayit, user.id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görevlendirme bulunamadı")
    return await _detay(db, user, kayit, tam=tam)


class KararIn(BaseModel):
    onay: bool
    gerekce: str | None = Field(default=None, max_length=300)


class NotIn(BaseModel):
    notu: str | None = Field(default=None, max_length=300)


class AvansIn(BaseModel):
    tutar: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class KapanisIn(BaseModel):
    gercek_gunler: dict[int, int] = Field(default_factory=dict)


class OdemeIn(BaseModel):
    geri_al: bool = False


@akis_router.post("/gorevlendirmeler/{gid}/onaya-gonder", response_model=None)
async def onaya_gonder(
    gid: int, request: Request, db: DbDep, clock: ClockDep, user: Kullanici
) -> Any:
    kayit = await _sef_gorev(db, user, gid)
    hata = await _uygula(
        db, akis.onaya_gonder(db, kayit, user=user, clock=clock, ip=client_ip(request))
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/geri-al", response_model=None)
async def geri_al(gid: int, request: Request, db: DbDep, user: Kullanici) -> Any:
    kayit = await _sef_gorev(db, user, gid)
    hata = await _uygula(db, akis.geri_al(db, kayit, user=user, ip=client_ip(request)))
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/mudur-karari", response_model=None)
async def mudur_karari(
    gid: int, payload: KararIn, request: Request, db: DbDep, clock: ClockDep, user: Mudur
) -> Any:
    kayit = await _gorev(db, gid)
    hata = await _uygula(
        db,
        akis.mudur_karari(
            db,
            kayit,
            onay=payload.onay,
            gerekce=payload.gerekce,
            user=user,
            clock=clock,
            ip=client_ip(request),
        ),
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/finans-karari", response_model=None)
async def finans_karari(
    gid: int, payload: KararIn, request: Request, db: DbDep, clock: ClockDep, user: Finans
) -> Any:
    kayit = await _gorev(db, gid)
    hata = await _uygula(
        db,
        akis.finans_karari(
            db,
            kayit,
            onay=payload.onay,
            gerekce=payload.gerekce,
            user=user,
            clock=clock,
            ip=client_ip(request),
        ),
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.put("/gorevlendirmeler/{gid}/kisiler/{uid}/avans", response_model=None)
async def avans(
    gid: int,
    uid: int,
    payload: AvansIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: Finans,
) -> Any:
    kayit = await _gorev(db, gid)
    hata = await _uygula(
        db,
        akis.avans_yaz(
            db, kayit, uid, payload.tutar, user=user, clock=clock, ip=client_ip(request)
        ),
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/masraflar", response_model=None)
async def masraf_ekle(
    gid: int,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: Kullanici,
    kalem: Annotated[str, Form(max_length=12)],
    tarih: Annotated[date, Form()],
    tutar: Annotated[Decimal, Form(gt=0, max_digits=12, decimal_places=2)],
    fis: Annotated[UploadFile, File()],
    aciklama: Annotated[str | None, Form(max_length=300)] = None,
) -> Any:
    """Personel kendi masrafını fişiyle girer (fotoğraf ya da PDF)."""
    kayit = await _gorev(db, gid)
    if await akis.kisi_satiri(db, kayit, user.id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görevlendirme bulunamadı")
    try:
        icerik = await depo.sinirli_oku(fis)
        mime = depo.mime_coz(fis.content_type or "", fis.filename or "")
        if mime not in _FIS_TIPLERI:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Fiş fotoğraf (JPEG, PNG, HEIC) ya da PDF olmalı"
            )
        if not ek_kapsam._uyusuyor(icerik, mime):
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, "Dosya içeriği türüyle uyuşmuyor; dosya bozuk olabilir"
            )
        dosya = depo.yaz(icerik, mime_type=mime)
    except depo.DepoHatasi as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    try:
        await akis.masraf_ekle(
            db,
            kayit,
            akis.MasrafGirdisi(kalem=kalem, tarih=tarih, tutar=tutar, aciklama=aciklama),
            storage_path=dosya.storage_path,
            mime_type=mime,
            dosya_adi=depo.temiz_ad(fis.filename or "fis"),
            boyut=dosya.size_bytes,
            user=user,
            clock=clock,
            ip=client_ip(request),
        )
    except (ServisHatasi, ServisGirdiHatasi) as exc:
        await db.rollback()
        return _hata(exc)
    await db.commit()
    return await _detay(db, user, kayit, tam=await _tam_mi(db, user, kayit))


async def _masraf(db, mid: int) -> HarcirahMasrafi:
    m = await db.get(HarcirahMasrafi, mid)
    if m is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Masraf bulunamadı")
    return m


@akis_router.delete("/masraflar/{mid}", response_model=None)
async def masraf_sil(mid: int, request: Request, db: DbDep, user: Kullanici) -> Any:
    m = await _masraf(db, mid)
    if m.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Masraf bulunamadı")
    kayit = await _gorev(db, m.gorevlendirme_id)
    hata = await _uygula(db, akis.masraf_sil(db, m, user=user, ip=client_ip(request)))
    return hata or await _detay(db, user, kayit, tam=await _tam_mi(db, user, kayit))


@akis_router.get("/masraflar/{mid}/fis")
async def masraf_fisi(mid: int, db: DbDep, user: Kullanici) -> Response:
    m = await _masraf(db, mid)
    if m.user_id != user.id:
        await _tam_gorev(db, user, m.gorevlendirme_id)
    try:
        yol = depo.yol(m.storage_path)
    except depo.DepoHatasi as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    from app.api.attachments import _dosya_adi_basligi

    return Response(
        content=yol.read_bytes(),
        media_type=m.mime_type,
        headers={
            "Content-Disposition": f"inline; {_dosya_adi_basligi(m.dosya_adi)}",
            "Cache-Control": "no-store, private",
            "Pragma": "no-cache",
        },
    )


class MasrafRedIn(BaseModel):
    gerekce: str | None = Field(default=None, max_length=300)
    kaldir: bool = False


@akis_router.post("/masraflar/{mid}/red", response_model=None)
async def masraf_red(
    mid: int, payload: MasrafRedIn, request: Request, db: DbDep, clock: ClockDep, user: Kullanici
) -> Any:
    """Şef (Onaylandı'yken) ya da finans (Masraf finanstayken) tek satırı reddeder."""
    m = await _masraf(db, mid)
    kayit = await _tam_gorev(db, user, m.gorevlendirme_id)
    if kayit.durum == "ONAYLANDI":
        if not await _planlayici_mi(db, user, kayit):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu adımda masrafı şef kontrol eder")
    elif kayit.durum == "MASRAF_FINANSTA":
        if not user.has("harcirah.finans"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu adımda masrafı finans kontrol eder")
    else:
        return _hata(ServisHatasi("Bu durumda masraf satırı değiştirilemez"))
    hata = await _uygula(
        db,
        akis.masraf_reddet(
            db,
            m,
            payload.gerekce,
            kaldir=payload.kaldir,
            user=user,
            clock=clock,
            ip=client_ip(request),
        ),
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/masraf-gonder", response_model=None)
async def masraf_gonder(
    gid: int, request: Request, db: DbDep, clock: ClockDep, user: Kullanici
) -> Any:
    kayit = await _gorev(db, gid)
    if await akis.kisi_satiri(db, kayit, user.id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Görevlendirme bulunamadı")
    hata = await _uygula(
        db, akis.masraf_gonder(db, kayit, user=user, clock=clock, ip=client_ip(request))
    )
    return hata or await _detay(db, user, kayit, tam=await _tam_mi(db, user, kayit))


@akis_router.post("/gorevlendirmeler/{gid}/kisiler/{uid}/iade", response_model=None)
async def kisi_iade(
    gid: int, uid: int, payload: NotIn, request: Request, db: DbDep, user: Kullanici
) -> Any:
    kayit = await _sef_gorev(db, user, gid)
    hata = await _uygula(
        db, akis.kisi_iade(db, kayit, uid, payload.notu, user=user, ip=client_ip(request))
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/kapanisa-gonder", response_model=None)
async def kapanisa_gonder(
    gid: int, payload: KapanisIn, request: Request, db: DbDep, clock: ClockDep, user: Kullanici
) -> Any:
    kayit = await _sef_gorev(db, user, gid)
    hata = await _uygula(
        db,
        akis.kapanisa_gonder(
            db, kayit, payload.gercek_gunler, user=user, clock=clock, ip=client_ip(request)
        ),
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/kapanis-karari", response_model=None)
async def kapanis_karari(
    gid: int, payload: KararIn, request: Request, db: DbDep, clock: ClockDep, user: Finans
) -> Any:
    kayit = await _gorev(db, gid)
    hata = await _uygula(
        db,
        akis.kapanis_karari(
            db,
            kayit,
            onay=payload.onay,
            gerekce=payload.gerekce,
            user=user,
            clock=clock,
            ip=client_ip(request),
        ),
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.post("/gorevlendirmeler/{gid}/kisiler/{uid}/odeme", response_model=None)
async def odeme(
    gid: int,
    uid: int,
    payload: OdemeIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: Finans,
) -> Any:
    kayit = await _gorev(db, gid)
    hata = await _uygula(
        db,
        akis.odeme_yap(
            db, kayit, uid, geri_al=payload.geri_al, user=user, clock=clock, ip=client_ip(request)
        ),
    )
    return hata or await _detay(db, user, kayit, tam=True)


@akis_router.get("/masraf-secenekleri")
async def masraf_secenekleri(_: Kullanici) -> dict[str, Any]:
    return {
        "kalemler": [{"kod": k, "ad": a} for k, a in MASRAF_KALEM_ADLARI.items()],
        "durumlar": [{"kod": k, "ad": GOREV_DURUM_ADLARI[k]} for k in GOREV_DURUMLARI],
    }
