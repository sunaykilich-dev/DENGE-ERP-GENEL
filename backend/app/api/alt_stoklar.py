"""Depo lokasyonları ve alt stoklar (KARARLAR 2026-12-11 K1–K5, K9).

Alt stok = depo satırı: lokasyon × şirket (birimden) × amaç. Okuma, alt stok
görüntüleyebilen herkese açıktır ama yalnız GÖRDÜĞÜ alt stoklar döner
(`services/alt_stok.alt_stok_kosulu`, tek kural). Tanım (lokasyon ve alt stok
açma, ad/aktiflik) `sistem.ayar`. Alt stok açma/düzenleme `depo.tanim` ile de
yapılır (2026-12-21); o izinle yalnız kendi biriminde, lokasyon tanımı yok.

- Teknisyen araç deposu burada açılmaz (Yedek Parça → Depolar; sahibi ve
  birimi orada denetlenir). Burada açılan her alt stok bir lokasyona bağlıdır.
- Mobilite ve Araç Takip birimlerinde yalnız Satış ve Demo (K9; kiralık ve
  servis parça yok).
- Birim etkin şirkette olmalı (şirket bazlı görünürlük, K4).
- Hareketi olan alt stoğun lokasyonu değiştirilemez: yer değişimi transfer
  belgesiyle yapılır (2. adım), depoyu taşımak geçmişi de taşırdı.
- Merkez lokasyon pasifleştirilemez (yeri belirtilmeden açılan depolar oraya
  bağlanır).
"""

from __future__ import annotations

import re
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import exists, or_, select

from app.api.deps import DISA_AKTARIM, DbDep, client_ip, require_any_permission, require_permission
from app.models import (
    BirimSirketi,
    DepoLokasyonu,
    RentalInventoryMovement,
    StockMovement,
    User,
    Warehouse,
)
from app.models.rbac import BIRIM_KODLARI
from app.models.stock import DEPO_AMACLARI, amac_bayraklari
from app.permissions import BIRIMLER, SIRKETLER
from app.services import audit, liste_excel, sirketler
from app.services.alt_stok import alt_stok_kosulu
from app.services.teknik_servis import kapsam

router = APIRouter(prefix="/api/alt-stoklar", tags=["alt-stok"])

Okuyucu = Annotated[User, Depends(require_any_permission("cihaz.gor", "kiralama.gor", "parca.gor"))]
Tanimci = Annotated[User, Depends(require_permission("sistem.ayar"))]
AltStokTanimci = Annotated[User, Depends(require_any_permission("sistem.ayar", "depo.tanim"))]

MOBILITE_BIRIMLERI = ("MOBILITE", "ARAC_TAKIP")
_KOD = re.compile(r"^[A-Z0-9][A-Z0-9-]{0,19}$")


def _kod(deger: str, uzunluk: int) -> str:
    deger = (deger or "").strip().upper()
    if not deger or len(deger) > uzunluk or not _KOD.match(deger):
        raise ValueError(f"Kod büyük harf, rakam ve '-' olmalı (en çok {uzunluk} karakter)")
    return deger


def _metin(deger: str | None) -> str | None:
    deger = (deger or "").strip()
    return deger or None


# --- Lokasyonlar ----------------------------------------------------------------------


class LokasyonIn(BaseModel):
    kod: str
    ad: str = Field(min_length=1, max_length=100)
    adres: str | None = Field(default=None, max_length=300)

    @field_validator("kod")
    @classmethod
    def _kod_dogrula(cls, v: str) -> str:
        return _kod(v, 12)

    @field_validator("ad")
    @classmethod
    def _ad(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Ad boş olamaz")
        return v.strip()


class LokasyonPatch(BaseModel):
    ad: str | None = Field(default=None, min_length=1, max_length=100)
    adres: str | None = Field(default=None, max_length=300)
    is_active: bool | None = None


def _lokasyon_cikti(lk: DepoLokasyonu) -> dict[str, Any]:
    return {
        "id": lk.id,
        "kod": lk.kod,
        "ad": lk.ad,
        "adres": lk.adres,
        "merkez": lk.merkez,
        "is_active": lk.is_active,
    }


@router.get("/lokasyonlar")
async def lokasyonlar(db: DbDep, user: Okuyucu) -> list[dict[str, Any]]:
    satirlar = (
        await db.scalars(
            select(DepoLokasyonu).order_by(DepoLokasyonu.merkez.desc(), DepoLokasyonu.ad)
        )
    ).all()
    return [_lokasyon_cikti(lk) for lk in satirlar]


@router.post("/lokasyonlar", status_code=status.HTTP_201_CREATED)
async def lokasyon_ekle(
    payload: LokasyonIn, request: Request, db: DbDep, user: Tanimci
) -> dict[str, Any]:
    if await db.scalar(select(DepoLokasyonu.id).where(DepoLokasyonu.kod == payload.kod)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu lokasyon kodu zaten kayıtlı")
    lok = DepoLokasyonu(kod=payload.kod, ad=payload.ad, adres=_metin(payload.adres))
    db.add(lok)
    await db.flush()
    await audit.log(
        db,
        "depo_lokasyonlari",
        "lokasyon.ekle",
        entity_id=lok.id,
        new_value=_lokasyon_cikti(lok),
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return _lokasyon_cikti(lok)


@router.patch("/lokasyonlar/{lokasyon_id}")
async def lokasyon_guncelle(
    lokasyon_id: int, payload: LokasyonPatch, request: Request, db: DbDep, user: Tanimci
) -> dict[str, Any]:
    lok = await db.get(DepoLokasyonu, lokasyon_id)
    if lok is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lokasyon bulunamadı")
    degisen = payload.model_dump(exclude_unset=True)
    if "ad" in degisen:
        if degisen["ad"] is None or not degisen["ad"].strip():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ad boş olamaz")
        degisen["ad"] = degisen["ad"].strip()
    if "adres" in degisen:
        degisen["adres"] = _metin(degisen["adres"])
    if degisen.get("is_active") is False:
        if lok.merkez:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Merkez lokasyon pasifleştirilemez")
        if await db.scalar(
            select(exists().where(Warehouse.lokasyon_id == lok.id, Warehouse.is_active.is_(True)))
        ):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Lokasyonda aktif alt stok var; önce alt stokları pasifleştirin",
            )
    if degisen.get("is_active") is None:
        degisen.pop("is_active", None)
    eski = _lokasyon_cikti(lok)
    for alan, deger in degisen.items():
        setattr(lok, alan, deger)
    await db.flush()
    await audit.log(
        db,
        "depo_lokasyonlari",
        "lokasyon.guncelle",
        entity_id=lok.id,
        old_value=eski,
        new_value=_lokasyon_cikti(lok),
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return _lokasyon_cikti(lok)


# --- Alt stoklar ----------------------------------------------------------------------


class AltStokIn(BaseModel):
    lokasyon_id: int
    birim: str
    amac: str
    code: str
    name: str = Field(min_length=1, max_length=100)

    @field_validator("code")
    @classmethod
    def _kod_dogrula(cls, v: str) -> str:
        return _kod(v, 20)

    @field_validator("name")
    @classmethod
    def _ad(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("Ad boş olamaz")
        return v.strip()

    @field_validator("birim")
    @classmethod
    def _birim(cls, v: str) -> str:
        if v not in BIRIM_KODLARI:
            raise ValueError("Geçersiz birim")
        return v

    @field_validator("amac")
    @classmethod
    def _amac(cls, v: str) -> str:
        if v not in DEPO_AMACLARI:
            raise ValueError("Geçersiz amaç")
        return v


class AltStokPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    is_active: bool | None = None
    lokasyon_id: int | None = None


async def _sirket_haritasi(db) -> dict[str, str]:
    return dict((await db.execute(select(BirimSirketi.birim, BirimSirketi.sirket_kod))).all())


def _alt_stok_cikti(
    d: Warehouse,
    lokasyonlar: dict[int, DepoLokasyonu],
    sirketi: dict[str, str],
    sahipler: dict[int, str],
) -> dict[str, Any]:
    lok = lokasyonlar.get(d.lokasyon_id) if d.lokasyon_id else None
    sirket = sirketi.get(d.birim) if d.birim else None
    return {
        "id": d.id,
        "code": d.code,
        "name": d.name,
        "lokasyon": _lokasyon_cikti(lok) if lok else None,
        "arac": d.location_type == "TEKNISYEN",
        "arac_sahibi": sahipler.get(d.user_id) if d.user_id else None,
        "birim": d.birim,
        "birim_adi": BIRIMLER.get(d.birim, d.birim) if d.birim else "Ortak",
        "sirket": sirket,
        "sirket_adi": SIRKETLER.get(sirket, sirket) if sirket else "Ortak",
        "amac": d.amac,
        "amac_adi": DEPO_AMACLARI.get(d.amac, d.amac),
        "is_active": d.is_active,
    }


async def _ciktilar(db, depolar: list[Warehouse]) -> list[dict[str, Any]]:
    lok = {lk.id: lk for lk in (await db.scalars(select(DepoLokasyonu))).all()}
    sirketi = await _sirket_haritasi(db)
    sahip_idler = {d.user_id for d in depolar if d.user_id}
    sahipler = (
        dict(
            (
                await db.execute(select(User.id, User.full_name).where(User.id.in_(sahip_idler)))
            ).all()
        )
        if sahip_idler
        else {}
    )
    return [_alt_stok_cikti(d, lok, sirketi, sahipler) for d in depolar]


@router.get("/liste.xlsx", dependencies=[DISA_AKTARIM])
async def liste_excel_alt_stoklar(
    request: Request,
    db: DbDep,
    user: Okuyucu,
    pasifler: bool = False,
    lokasyon_id: int | None = None,
    amac: str | None = None,
) -> Response:
    """Depolar Excel'i — kullanıcının gördüğü alt stoklar, ekrandaki süzgeçle."""
    kayitlar = await alt_stoklar(db, user, pasifler=pasifler, lokasyon_id=lokasyon_id, amac=amac)
    return await liste_excel.yanit(
        request,
        db,
        user,
        varlik="warehouses",
        dosya_adi="depolar.xlsx",
        sayfa_adi="Depolar",
        kolonlar=[
            liste_excel.Kolon("Kod", "code"),
            liste_excel.Kolon("Ad", "name"),
            liste_excel.Kolon("Lokasyon", "lokasyon.ad"),
            liste_excel.Kolon("Şirket", "sirket_adi"),
            liste_excel.Kolon("Birim", "birim_adi"),
            liste_excel.Kolon("Amaç", "amac_adi"),
            liste_excel.Kolon("Araç deposu", "arac"),
            liste_excel.Kolon("Aktif", "is_active"),
        ],
        satirlar=kayitlar,
        suzgec={"pasifler": pasifler, "lokasyon_id": lokasyon_id, "amac": amac},
    )


@router.get("")
async def alt_stoklar(
    db: DbDep,
    user: Okuyucu,
    pasifler: Annotated[bool, Query()] = False,
    lokasyon_id: Annotated[int | None, Query()] = None,
    amac: Annotated[str | None, Query()] = None,
) -> list[dict[str, Any]]:
    """Kullanıcının GÖRDÜĞÜ alt stoklar (tek kural); lokasyon ve amaç süzgeci."""
    stmt = select(Warehouse).where(alt_stok_kosulu(user))
    if not pasifler:
        stmt = stmt.where(Warehouse.is_active.is_(True))
    if lokasyon_id is not None:
        stmt = stmt.where(Warehouse.lokasyon_id == lokasyon_id)
    if amac is not None:
        stmt = stmt.where(Warehouse.amac == amac)
    depolar = list((await db.scalars(stmt.order_by(Warehouse.code))).all())
    return await _ciktilar(db, depolar)


async def _hareketi_var_mi(db, depo_id: int) -> bool:
    return bool(
        await db.scalar(select(exists().where(StockMovement.warehouse_id == depo_id)))
        or await db.scalar(
            select(
                exists().where(
                    or_(
                        RentalInventoryMovement.from_warehouse_id == depo_id,
                        RentalInventoryMovement.to_warehouse_id == depo_id,
                    )
                )
            )
        )
    )


async def _aktif_lokasyon(db, lokasyon_id: int) -> DepoLokasyonu:
    lok = await db.get(DepoLokasyonu, lokasyon_id)
    if lok is None or not lok.is_active:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lokasyon bulunamadı ya da pasif")
    return lok


@router.post("", status_code=status.HTTP_201_CREATED)
async def alt_stok_ekle(
    payload: AltStokIn, request: Request, db: DbDep, user: AltStokTanimci
) -> dict[str, Any]:
    # `depo.tanim` ile yalnız kullanıcının kendi birimine alt stok açılır.
    if not user.has("sistem.ayar") and kapsam.birim_disinda_mi(
        user, payload.birim, birimsiz_gorunur=False
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Yalnız kendi biriminize alt stok açabilirsiniz"
        )
    if payload.birim in MOBILITE_BIRIMLERI and payload.amac not in ("SATIS", "DEMO"):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Mobilite ve Araç Takip birimlerinde yalnız Satış ve Demo alt stoğu açılır",
        )
    if not sirketler.birim_etkin_sirkette_mi(user, payload.birim):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, sirketler.sirket_disi_mesaji(user))
    await _aktif_lokasyon(db, payload.lokasyon_id)
    if await db.scalar(select(Warehouse.id).where(Warehouse.code == payload.code)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Bu depo kodu zaten kayıtlı")
    depo = Warehouse(
        code=payload.code,
        name=payload.name,
        birim=payload.birim,
        lokasyon_id=payload.lokasyon_id,
        amac=payload.amac,
        location_type="BOLGE_DEPO",
        **amac_bayraklari(payload.amac),
    )
    db.add(depo)
    await db.flush()
    await audit.log(
        db,
        "warehouses",
        "alt_stok.ekle",
        entity_id=depo.id,
        new_value=payload.model_dump(),
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return (await _ciktilar(db, [depo]))[0]


@router.patch("/{depo_id}")
async def alt_stok_guncelle(
    depo_id: int, payload: AltStokPatch, request: Request, db: DbDep, user: AltStokTanimci
) -> dict[str, Any]:
    depo = await db.scalar(select(Warehouse).where(Warehouse.id == depo_id, alt_stok_kosulu(user)))
    if depo is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Alt stok bulunamadı")
    if not user.has("sistem.ayar") and kapsam.birim_disinda_mi(
        user, depo.birim, birimsiz_gorunur=False
    ):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Yalnız kendi biriminizin alt stoğunu değiştirebilirsiniz"
        )
    degisen = payload.model_dump(exclude_unset=True)
    eski = {"name": depo.name, "is_active": depo.is_active, "lokasyon_id": depo.lokasyon_id}
    if "name" in degisen:
        if degisen["name"] is None or not degisen["name"].strip():
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Ad boş olamaz")
        depo.name = degisen["name"].strip()
    if degisen.get("is_active") is not None:
        depo.is_active = degisen["is_active"]
    if "lokasyon_id" in degisen and degisen["lokasyon_id"] != depo.lokasyon_id:
        if depo.location_type == "TEKNISYEN":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Araç deposu bir lokasyona bağlanmaz")
        if degisen["lokasyon_id"] is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Lokasyon boş bırakılamaz")
        await _aktif_lokasyon(db, degisen["lokasyon_id"])
        if await _hareketi_var_mi(db, depo.id):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Hareketi olan alt stoğun lokasyonu değiştirilemez; malı transferle taşıyın",
            )
        depo.lokasyon_id = degisen["lokasyon_id"]
    await db.flush()
    await audit.log(
        db,
        "warehouses",
        "alt_stok.guncelle",
        entity_id=depo.id,
        old_value=eski,
        new_value={"name": depo.name, "is_active": depo.is_active, "lokasyon_id": depo.lokasyon_id},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return (await _ciktilar(db, [depo]))[0]
