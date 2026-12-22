"""Saha personeli yol harcırahı: hesap motoru, görevlendirme ve tarife (2026-12-16).

Kurallar (kararlar: `.yerel_notlar/HARCIRAH_KARARLAR_2026-12-16.md`):

- gece = dönüş − gidiş; gün = gece + 1 (gidiş ve dönüş günü dahil). Aynı gün
  dönüş: 1 gün harcırah, 0 gece.
- Kişi başı: günlük harcırah × gün + konaklama × gece + bilet (uçak / otobüs /
  metro). Şirket aracı km × km başı maliyet, araç başına BİR kez (kişiye
  bölünmez). Diğer: tek tutar, açıklama zorunlu.
- Tarife, gidiş tarihinde geçerli olandır; il grubu × kişinin kademesi.
  Eksik tarife hesabı durdurur ve hangi (grup, kademe, kalem) eksik söylenir.
- Sonuç kayda o günkü tutarlarla yazılır; tarife değişse kayıt değişmez.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import Address, ServiceOrder, User
from app.models.harcirah import (
    GOREV_DURUM_ADLARI,
    GOREV_ULASIM_TURLERI,
    KADEME_ADLARI,
    KADEMELER,
    TARIFE_KALEM_ADLARI,
    TARIFE_KALEMLERI,
    VARSAYILAN_KADEME,
    HarcirahIlEslesmesi,
    HarcirahIlGrubu,
    HarcirahTarifesi,
    ServisGorevlendirme,
    ServisGorevlendirmeKisisi,
)
from app.services import audit
from app.services.teknik_servis.ana_veri import YURT_DISI, AnaVeriHatasi, il_dogrula
from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi

ULASIM_ADLARI = {
    "SIRKET_ARACI": "Şirket aracı",
    "UCAK": "Uçak",
    "OTOBUS": "Otobüs",
    "METRO": "Metro / toplu taşıma",
    "YOK": "Ulaşım masrafı yok",
}
BILETLI = frozenset({"UCAK", "OTOBUS", "METRO"})
AZAMI_GUN = 90
AZAMI_KISI = 30
AZAMI_KM = 100_000
_KURUS = Decimal("0.01")


class HarcirahTarifeEksik(ServisHatasi):
    """Gerekli tarife yok → 409; `eksikler` ekranda listelenir."""

    def __init__(self, eksikler: list[str]) -> None:
        self.eksikler = eksikler
        super().__init__("Harcırah tarifesi eksik: " + "; ".join(eksikler))


def _tl(deger: Decimal | int | float | str | None) -> Decimal:
    if deger is None:
        return Decimal("0.00")
    return Decimal(str(deger)).quantize(_KURUS, rounding=ROUND_HALF_UP)


def gun_gece(gidis: date, donus: date) -> tuple[int, int]:
    gece = (donus - gidis).days
    return gece + 1, gece


# --- Girdi -------------------------------------------------------------------------------


@dataclass
class GorevGirdisi:
    personel_idler: list[int]
    il: str
    gidis_tarihi: date
    donus_tarihi: date
    ulasim_turu: str
    lokasyon_metni: str | None = None
    arac_km: int | None = None
    bilet_tutari: Decimal | None = None
    diger_tutar: Decimal | None = None
    diger_notu: str | None = None
    notlar: str | None = None

    def dogrula(self) -> None:
        if not self.personel_idler:
            raise ServisGirdiHatasi("Görevlendirmeye en az bir personel seçilmeli")
        if len(set(self.personel_idler)) != len(self.personel_idler):
            raise ServisGirdiHatasi("Aynı personel iki kez seçilmiş")
        if len(self.personel_idler) > AZAMI_KISI:
            raise ServisGirdiHatasi(f"Bir görevlendirmede en çok {AZAMI_KISI} kişi olabilir")
        if self.donus_tarihi < self.gidis_tarihi:
            raise ServisGirdiHatasi("Dönüş tarihi gidiş tarihinden önce olamaz")
        if gun_gece(self.gidis_tarihi, self.donus_tarihi)[0] > AZAMI_GUN:
            raise ServisGirdiHatasi(f"Görevlendirme en çok {AZAMI_GUN} gün olabilir")
        if self.ulasim_turu not in GOREV_ULASIM_TURLERI:
            raise ServisGirdiHatasi("Bilinmeyen ulaşım türü")
        if self.ulasim_turu == "SIRKET_ARACI":
            if self.arac_km is None:
                raise ServisGirdiHatasi(
                    "Şirket aracıyla gidişte toplam km (gidiş + dönüş) girilmeli"
                )
            if not 0 <= self.arac_km <= AZAMI_KM:
                raise ServisGirdiHatasi("Km 0 ile 100.000 arasında olmalı")
        elif self.arac_km is not None:
            self.arac_km = None
        if self.ulasim_turu in BILETLI:
            if self.bilet_tutari is None:
                raise ServisGirdiHatasi("Kişi başı bilet tutarı girilmeli")
            if self.bilet_tutari < 0:
                raise ServisGirdiHatasi("Bilet tutarı negatif olamaz")
        else:
            self.bilet_tutari = None
        if self.diger_tutar is not None:
            if self.diger_tutar < 0:
                raise ServisGirdiHatasi("Diğer masraf negatif olamaz")
            if self.diger_tutar > 0 and not (self.diger_notu or "").strip():
                raise ServisGirdiHatasi("Diğer masraf için açıklama yazılmalı")
        try:
            il = il_dogrula(self.il)
        except AnaVeriHatasi as exc:
            raise ServisGirdiHatasi(str(exc)) from exc
        if not il:
            raise ServisGirdiHatasi("Gidilecek il seçilmeli")
        self.il = il
        self.lokasyon_metni = (self.lokasyon_metni or "").strip()[:300] or None
        self.diger_notu = (self.diger_notu or "").strip()[:300] or None
        self.notlar = (self.notlar or "").strip() or None


# --- İl grubu ve tarife ------------------------------------------------------------------


def il_anahtari(il: str) -> str:
    """ "Yurt dışı (Almanya)" → "Yurt dışı"; il aynen."""
    return YURT_DISI if il.startswith(YURT_DISI) else il


async def il_grubu(db: AsyncSession, il: str) -> HarcirahIlGrubu:
    grup = await db.scalar(
        select(HarcirahIlGrubu)
        .join(HarcirahIlEslesmesi, HarcirahIlEslesmesi.grup_id == HarcirahIlGrubu.id)
        .where(HarcirahIlEslesmesi.il == il_anahtari(il))
    )
    if grup is None:
        grup = await db.scalar(select(HarcirahIlGrubu).where(HarcirahIlGrubu.varsayilan.is_(True)))
    if grup is None:
        raise ServisHatasi("Varsayılan harcırah il grubu tanımlı değil")
    return grup


def _gecerli(t: HarcirahTarifesi, gun: date) -> bool:
    return t.valid_from <= gun and (t.valid_to is None or gun <= t.valid_to)


async def gecerli_tarifeler(db: AsyncSession, gun: date) -> list[HarcirahTarifesi]:
    return [t for t in (await db.scalars(select(HarcirahTarifesi))).all() if _gecerli(t, gun)]


def _bul(
    tarifeler: list[HarcirahTarifesi], kalem: str, grup_id: int | None, kademe: str | None
) -> HarcirahTarifesi | None:
    return next(
        (
            t
            for t in tarifeler
            if t.kalem == kalem and t.il_grubu_id == grup_id and t.kademe == kademe
        ),
        None,
    )


# --- Hesap -------------------------------------------------------------------------------


@dataclass
class KisiSatiri:
    user_id: int
    ad: str
    kademe: str
    gun: int
    gece: int
    gunluk_birim: Decimal
    konaklama_birim: Decimal
    bilet: Decimal

    @property
    def gunluk_toplam(self) -> Decimal:
        return _tl(self.gunluk_birim * self.gun)

    @property
    def konaklama_toplam(self) -> Decimal:
        return _tl(self.konaklama_birim * self.gece)

    @property
    def toplam(self) -> Decimal:
        return _tl(self.gunluk_toplam + self.konaklama_toplam + self.bilet)

    def sozluk(self) -> dict[str, Any]:
        return {
            "personel_id": self.user_id,
            "personel": self.ad,
            "kademe": self.kademe,
            "kademe_adi": KADEME_ADLARI[self.kademe],
            "gun": self.gun,
            "gece": self.gece,
            "gunluk_birim": self.gunluk_birim,
            "gunluk_toplam": self.gunluk_toplam,
            "konaklama_birim": self.konaklama_birim,
            "konaklama_toplam": self.konaklama_toplam,
            "bilet": self.bilet,
            "toplam": self.toplam,
        }


@dataclass
class HesapSonucu:
    il: str
    il_grubu_id: int
    il_grubu: str
    gun: int
    gece: int
    kisiler: list[KisiSatiri]
    km_birim: Decimal | None
    arac_km: int | None
    diger: Decimal
    kalemler: dict[str, Decimal] = field(default_factory=dict)

    @property
    def arac_toplam(self) -> Decimal:
        if self.km_birim is None or self.arac_km is None:
            return Decimal("0.00")
        return _tl(self.km_birim * self.arac_km)

    @property
    def bilet_toplam(self) -> Decimal:
        return _tl(sum((k.bilet for k in self.kisiler), Decimal("0")))

    @property
    def ulasim_toplam(self) -> Decimal:
        return _tl(self.arac_toplam + self.bilet_toplam)

    @property
    def toplam(self) -> Decimal:
        kisi = sum((k.gunluk_toplam + k.konaklama_toplam for k in self.kisiler), Decimal("0"))
        return _tl(kisi + self.ulasim_toplam + self.diger)

    def sozluk(self) -> dict[str, Any]:
        return {
            "il": self.il,
            "il_grubu_id": self.il_grubu_id,
            "il_grubu": self.il_grubu,
            "gun": self.gun,
            "gece": self.gece,
            "kisiler": [k.sozluk() for k in self.kisiler],
            "ozet": {
                "gunluk": _tl(sum((k.gunluk_toplam for k in self.kisiler), Decimal("0"))),
                "konaklama": _tl(sum((k.konaklama_toplam for k in self.kisiler), Decimal("0"))),
                "ulasim": self.ulasim_toplam,
                "arac": self.arac_toplam,
                "bilet": self.bilet_toplam,
                "diger": self.diger,
                "toplam": self.toplam,
            },
            "km_birim": self.km_birim,
            "arac_km": self.arac_km,
        }


async def _personeller(db: AsyncSession, idler: list[int]) -> list[User]:
    kisiler = {
        u.id: u
        for u in (await db.scalars(select(User).where(User.id.in_(idler)))).all()
        if u.is_active
    }
    eksik = [i for i in idler if i not in kisiler]
    if eksik:
        raise ServisGirdiHatasi("Seçilen personelden biri bulunamadı ya da pasif")
    return [kisiler[i] for i in idler]


async def hesapla(db: AsyncSession, g: GorevGirdisi) -> HesapSonucu:
    """Kaydetmeden hesap (ön izleme ve kayıt aynı fonksiyondan)."""
    g.dogrula()
    grup = await il_grubu(db, g.il)
    tarifeler = await gecerli_tarifeler(db, g.gidis_tarihi)
    gun, gece = gun_gece(g.gidis_tarihi, g.donus_tarihi)
    eksikler: list[str] = []

    def tutar(kalem: str, kademe: str | None, grup_id: int | None) -> Decimal:
        t = _bul(tarifeler, kalem, grup_id, kademe)
        if t is None:
            ad = TARIFE_KALEM_ADLARI[kalem]
            yer = f"{grup.ad} / {KADEME_ADLARI[kademe]}" if kademe else "genel"
            metin = f"{ad} ({yer})"
            if metin not in eksikler:
                eksikler.append(metin)
            return Decimal("0.00")
        return _tl(t.tutar)

    kisiler: list[KisiSatiri] = []
    bilet = _tl(g.bilet_tutari) if g.ulasim_turu in BILETLI else Decimal("0.00")
    for u in await _personeller(db, g.personel_idler):
        kademe = u.harcirah_kademesi or VARSAYILAN_KADEME
        kisiler.append(
            KisiSatiri(
                user_id=u.id,
                ad=u.full_name,
                kademe=kademe,
                gun=gun,
                gece=gece,
                gunluk_birim=tutar("GUNLUK", kademe, grup.id),
                konaklama_birim=tutar("KONAKLAMA", kademe, grup.id) if gece else Decimal("0.00"),
                bilet=bilet,
            )
        )
    km_birim = tutar("KM", None, None) if g.ulasim_turu == "SIRKET_ARACI" else None
    if eksikler:
        raise HarcirahTarifeEksik(eksikler)
    return HesapSonucu(
        il=g.il,
        il_grubu_id=grup.id,
        il_grubu=grup.ad,
        gun=gun,
        gece=gece,
        kisiler=kisiler,
        km_birim=km_birim,
        arac_km=g.arac_km,
        diger=_tl(g.diger_tutar),
    )


# --- Görevlendirme kaydı -----------------------------------------------------------------


async def gorevlendirme(db: AsyncSession, so_id: int) -> ServisGorevlendirme | None:
    return await db.scalar(
        select(ServisGorevlendirme).where(ServisGorevlendirme.service_order_id == so_id)
    )


def _ozet(g: ServisGorevlendirme, kisi_sayisi: int) -> dict[str, Any]:
    return {
        "il": g.il,
        "gidis": g.gidis_tarihi.isoformat(),
        "donus": g.donus_tarihi.isoformat(),
        "ulasim": g.ulasim_turu,
        "kisi": kisi_sayisi,
        "toplam": str(g.toplam),
    }


async def kaydet(
    db: AsyncSession,
    so: ServiceOrder,
    g: GorevGirdisi,
    *,
    user: User,
    clock: Clock,
    version: int | None = None,
    ip: str | None = None,
) -> ServisGorevlendirme:
    sonuc = await hesapla(db, g)
    kayit = await gorevlendirme(db, so.id)
    eski = None
    if kayit is not None and kayit.durum != "TASLAK":
        raise ServisHatasi("Görevlendirme onaya gönderildi; değiştirmek için önce geri alın")
    if kayit is None:
        kayit = ServisGorevlendirme(service_order_id=so.id, created_by=user.id)
        db.add(kayit)
    else:
        if version is not None and kayit.version != version:
            raise ServisHatasi("Görevlendirme başka biri tarafından değiştirildi; yenileyin")
        eski_sayi = len(await kisiler(db, kayit.id))
        eski = _ozet(kayit, eski_sayi)
        await db.execute(
            delete(ServisGorevlendirmeKisisi).where(
                ServisGorevlendirmeKisisi.gorevlendirme_id == kayit.id
            )
        )
        kayit.version += 1
    kayit.il = sonuc.il
    kayit.lokasyon_metni = g.lokasyon_metni
    kayit.gidis_tarihi = g.gidis_tarihi
    kayit.donus_tarihi = g.donus_tarihi
    kayit.ulasim_turu = g.ulasim_turu
    kayit.arac_km = g.arac_km
    kayit.bilet_tutari = _tl(g.bilet_tutari) if g.bilet_tutari is not None else None
    kayit.diger_tutar = _tl(g.diger_tutar) if g.diger_tutar is not None else None
    kayit.diger_notu = g.diger_notu
    kayit.notlar = g.notlar
    kayit.il_grubu_id = sonuc.il_grubu_id
    kayit.km_birim = sonuc.km_birim
    kayit.ulasim_toplam = sonuc.ulasim_toplam
    kayit.toplam = sonuc.toplam
    kayit.hesaplandi_at = clock.now()
    kayit.updated_by = user.id
    await db.flush()
    for k in sonuc.kisiler:
        db.add(
            ServisGorevlendirmeKisisi(
                gorevlendirme_id=kayit.id,
                user_id=k.user_id,
                kademe=k.kademe,
                gun=k.gun,
                gece=k.gece,
                gunluk_birim=k.gunluk_birim,
                konaklama_birim=k.konaklama_birim,
                bilet=k.bilet,
                toplam=k.toplam,
            )
        )
    await db.flush()
    await audit.log(
        db,
        "service_orders",
        "servis.gorevlendirme_yaz",
        entity_id=so.id,
        old_value=eski,
        new_value=_ozet(kayit, len(sonuc.kisiler)),
        user_id=user.id,
        ip=ip,
    )
    return kayit


async def sil(db: AsyncSession, so: ServiceOrder, *, user: User, ip: str | None = None) -> None:
    kayit = await gorevlendirme(db, so.id)
    if kayit is None:
        return
    if kayit.durum != "TASLAK":
        raise ServisHatasi("Onaya gönderilmiş görevlendirme silinemez; önce geri alın")
    eski = _ozet(kayit, len(await kisiler(db, kayit.id)))
    await db.delete(kayit)
    await db.flush()
    await audit.log(
        db,
        "service_orders",
        "servis.gorevlendirme_sil",
        entity_id=so.id,
        old_value=eski,
        user_id=user.id,
        ip=ip,
    )


async def kisiler(db: AsyncSession, gorev_id: int) -> list[ServisGorevlendirmeKisisi]:
    return list(
        (
            await db.scalars(
                select(ServisGorevlendirmeKisisi)
                .where(ServisGorevlendirmeKisisi.gorevlendirme_id == gorev_id)
                .order_by(ServisGorevlendirmeKisisi.id)
            )
        ).all()
    )


async def cikti(db: AsyncSession, kayit: ServisGorevlendirme) -> dict[str, Any]:
    satirlar = await kisiler(db, kayit.id)
    adlar = (
        dict(
            (
                await db.execute(
                    select(User.id, User.full_name).where(
                        User.id.in_([s.user_id for s in satirlar])
                    )
                )
            ).all()
        )
        if satirlar
        else {}
    )
    grup = await db.get(HarcirahIlGrubu, kayit.il_grubu_id) if kayit.il_grubu_id else None
    kisi_satirlari = [
        KisiSatiri(
            user_id=s.user_id,
            ad=adlar.get(s.user_id) or "",
            kademe=s.kademe,
            gun=s.gun,
            gece=s.gece,
            gunluk_birim=s.gunluk_birim,
            konaklama_birim=s.konaklama_birim,
            bilet=s.bilet,
        ).sozluk()
        for s in satirlar
    ]
    arac = (
        _tl(kayit.km_birim * kayit.arac_km)
        if kayit.km_birim is not None and kayit.arac_km is not None
        else Decimal("0.00")
    )
    return {
        "id": kayit.id,
        "version": kayit.version,
        "is_id": kayit.service_order_id,
        "il": kayit.il,
        "il_grubu": grup.ad if grup else None,
        "lokasyon_metni": kayit.lokasyon_metni,
        "gidis_tarihi": kayit.gidis_tarihi,
        "donus_tarihi": kayit.donus_tarihi,
        "gun": gun_gece(kayit.gidis_tarihi, kayit.donus_tarihi)[0],
        "gece": gun_gece(kayit.gidis_tarihi, kayit.donus_tarihi)[1],
        "ulasim_turu": kayit.ulasim_turu,
        "ulasim_adi": ULASIM_ADLARI[kayit.ulasim_turu],
        "arac_km": kayit.arac_km,
        "km_birim": kayit.km_birim,
        "bilet_tutari": kayit.bilet_tutari,
        "diger_tutar": kayit.diger_tutar,
        "diger_notu": kayit.diger_notu,
        "notlar": kayit.notlar,
        "kisiler": kisi_satirlari,
        "ozet": {
            "gunluk": _tl(sum((k["gunluk_toplam"] for k in kisi_satirlari), Decimal("0"))),
            "konaklama": _tl(sum((k["konaklama_toplam"] for k in kisi_satirlari), Decimal("0"))),
            "ulasim": kayit.ulasim_toplam,
            "arac": arac,
            "bilet": _tl(sum((k["bilet"] for k in kisi_satirlari), Decimal("0"))),
            "diger": _tl(kayit.diger_tutar),
            "toplam": kayit.toplam,
        },
        "hesaplandi_at": kayit.hesaplandi_at,
        "durum": kayit.durum,
        "durum_adi": GOREV_DURUM_ADLARI[kayit.durum],
        "red_gerekcesi": kayit.red_gerekcesi,
        "red_adimi": kayit.red_adimi,
    }


async def toplamlar(db: AsyncSession, so_idler: list[int]) -> dict[int, Decimal]:
    """İş başına harcırah (finans özeti için, toplu): kapanmış görevlendirmede
    gerçekleşen (gündelik + onaylı masraf), öncesinde tahmini tutar."""
    if not so_idler:
        return {}
    from app.services.teknik_servis import harcirah_akis

    satirlar = (
        await db.execute(
            select(
                ServisGorevlendirme.id,
                ServisGorevlendirme.service_order_id,
                ServisGorevlendirme.toplam,
                ServisGorevlendirme.durum,
            ).where(ServisGorevlendirme.service_order_id.in_(so_idler))
        )
    ).all()
    gercek = await harcirah_akis.gerceklesen_toplamlar(
        db, [gid for gid, _, _, durum in satirlar if durum == "KAPANDI"]
    )
    return {
        so_id: gercek[gid] if durum == "KAPANDI" else _tl(toplam)
        for gid, so_id, toplam, durum in satirlar
    }


async def oneri(db: AsyncSession, so: ServiceOrder) -> dict[str, Any]:
    """Yeni görevlendirme ön dolumu: işin lokasyonunun ili ve adı."""
    il = None
    lokasyon = None
    if so.address_id:
        adres = await db.get(Address, so.address_id)
        if adres is not None:
            il = adres.city
            lokasyon = adres.site_name or adres.label
            if adres.district:
                lokasyon = f"{lokasyon} – {adres.district}" if lokasyon else adres.district
    try:
        il = il_dogrula(il) if il else None
    except AnaVeriHatasi:
        il = None
    return {"il": il, "lokasyon_metni": lokasyon}


# --- Tarife ve il grubu yönetimi ---------------------------------------------------------


async def il_gruplari(db: AsyncSession) -> list[dict[str, Any]]:
    gruplar = (await db.scalars(select(HarcirahIlGrubu).order_by(HarcirahIlGrubu.sira))).all()
    eslesmeler: dict[int, list[str]] = {}
    for e in (await db.scalars(select(HarcirahIlEslesmesi))).all():
        eslesmeler.setdefault(e.grup_id, []).append(e.il)
    return [
        {
            "id": g.id,
            "kod": g.kod,
            "ad": g.ad,
            "varsayilan": g.varsayilan,
            "iller": sorted(eslesmeler.get(g.id, []), key=lambda x: x.casefold()),
        }
        for g in gruplar
    ]


async def il_grubu_illeri_yaz(
    db: AsyncSession, grup_id: int, iller: list[str], *, user: User, ip: str | None = None
) -> None:
    """Grubun illerini değiştirir; bir il başka gruptaysa bu gruba taşınır.
    Varsayılan grup il listesi taşımaz (eşleşmeyen her il zaten oradadır)."""
    grup = await db.get(HarcirahIlGrubu, grup_id)
    if grup is None:
        raise ServisGirdiHatasi("İl grubu bulunamadı")
    if grup.varsayilan:
        raise ServisGirdiHatasi(f"“{grup.ad}” listede olmayan bütün illeri kapsar; il eklenmez")
    temiz: list[str] = []
    for ham in iller:
        try:
            il = il_dogrula(ham)
        except AnaVeriHatasi as exc:
            raise ServisGirdiHatasi(str(exc)) from exc
        if il and il_anahtari(il) not in temiz:
            temiz.append(il_anahtari(il))
    eski = sorted(
        (
            await db.scalars(
                select(HarcirahIlEslesmesi.il).where(HarcirahIlEslesmesi.grup_id == grup_id)
            )
        ).all()
    )
    await db.execute(delete(HarcirahIlEslesmesi).where(HarcirahIlEslesmesi.grup_id == grup_id))
    if temiz:
        await db.execute(delete(HarcirahIlEslesmesi).where(HarcirahIlEslesmesi.il.in_(temiz)))
    for il in temiz:
        db.add(HarcirahIlEslesmesi(il=il, grup_id=grup_id))
    await db.flush()
    await audit.log(
        db,
        "harcirah_il_gruplari",
        "harcirah.il_grubu_yaz",
        entity_id=grup_id,
        old_value={"iller": eski},
        new_value={"iller": sorted(temiz)},
        user_id=user.id,
        ip=ip,
    )


async def tarifeler(db: AsyncSession) -> list[HarcirahTarifesi]:
    return list(
        (
            await db.scalars(
                select(HarcirahTarifesi).order_by(
                    HarcirahTarifesi.kalem,
                    HarcirahTarifesi.il_grubu_id,
                    HarcirahTarifesi.kademe,
                    HarcirahTarifesi.valid_from.desc(),
                )
            )
        ).all()
    )


async def tarife_ekle(
    db: AsyncSession,
    *,
    kalem: str,
    il_grubu_id: int | None,
    kademe: str | None,
    tutar: Decimal,
    gecerlilik: date,
    gerekce: str | None,
    user: User,
    ip: str | None = None,
) -> HarcirahTarifesi:
    """Yeni tarife satırı; aynı anahtarın açık satırı bir gün öncesinde kapanır.
    Geçmişe dönük ekleme, sonraki satırla çakışırsa reddedilir."""
    if kalem not in TARIFE_KALEMLERI:
        raise ServisGirdiHatasi("Bilinmeyen tarife kalemi")
    if kalem == "KM":
        il_grubu_id, kademe = None, None
    else:
        if kademe not in KADEMELER:
            raise ServisGirdiHatasi("Kademe seçilmeli")
        if il_grubu_id is None or await db.get(HarcirahIlGrubu, il_grubu_id) is None:
            raise ServisGirdiHatasi("İl grubu seçilmeli")
    if tutar is None or tutar < 0:
        raise ServisGirdiHatasi("Tutar 0 ya da daha büyük olmalı")
    ayni = [
        t
        for t in await tarifeler(db)
        if t.kalem == kalem and t.il_grubu_id == il_grubu_id and t.kademe == kademe
    ]
    if any(t.valid_from >= gecerlilik for t in ayni):
        raise ServisHatasi(
            "Bu kalem için aynı ya da daha sonraki tarihte başlayan tarife var; "
            "daha sonraki bir başlangıç tarihi seçin"
        )
    for t in ayni:
        if t.valid_to is None or t.valid_to >= gecerlilik:
            t.valid_to = gecerlilik - timedelta(days=1)
            t.updated_by = user.id
    yeni = HarcirahTarifesi(
        kalem=kalem,
        il_grubu_id=il_grubu_id,
        kademe=kademe,
        tutar=_tl(tutar),
        valid_from=gecerlilik,
        gerekce=(gerekce or "").strip()[:300] or None,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(yeni)
    await db.flush()
    await audit.log(
        db,
        "harcirah_tarifeleri",
        "harcirah.tarife_ekle",
        entity_id=yeni.id,
        new_value={
            "kalem": kalem,
            "il_grubu_id": il_grubu_id,
            "kademe": kademe,
            "tutar": str(yeni.tutar),
            "gecerlilik": gecerlilik.isoformat(),
        },
        user_id=user.id,
        ip=ip,
    )
    return yeni
