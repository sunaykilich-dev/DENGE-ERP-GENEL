"""Yol harcırahı: onay, avans, gerçekleşen masraf ve kapanış (2026-12-21).

Kararlar (`.yerel_notlar/HARCIRAH_KARARLAR_2026-12-16.md`, 2. adım):

- Durum: Taslak → Müdür onayında → Finans onayında → Onaylandı → Masraf finansta
  → Kapandı. Onay redleri Taslak'a, kapanış reddi Onaylandı'ya döner; gerekçe
  zorunlu. Görevlendirme yalnız Taslak'ta düzenlenir.
- Avans kişi başı, isteğe bağlı; finans onayından önce verilemez. Girildiğinde
  ödendi sayılır; görevlendirme Onaylandı'dayken düzeltilebilir.
- Masrafı personel kendisi, fişiyle girer (gündelik hariç: sabittir). Gönderince
  değiştiremez; şef iade ederse yeniden açılır. Şef ve finans tek satırı
  gerekçeyle reddedebilir (reddedilen toplama girmez).
- Kişi hakkı = gerçek gün × gündelik birim + onaylı masraflar; net = hak − avans.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import User
from app.models.harcirah import (
    GOREV_DURUM_ADLARI,
    MASRAF_KALEM_ADLARI,
    MASRAF_KALEMLERI,
    HarcirahMasrafi,
    ServisGorevlendirme,
    ServisGorevlendirmeKisisi,
)
from app.services import audit
from app.services.teknik_servis.harcirah import AZAMI_GUN, _tl, kisiler
from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi
from app.services.teknik_servis.yerel_zaman import yerel_bugun

_SIFIR = Decimal("0.00")
AZAMI_MASRAF = Decimal("1000000")
# Fişin tarihi: gidişten en çok bu kadar önce olabilir (bilet önceden alınır).
ONCEDEN_ALINAN_GUN = 30


def _durum_hatasi(kayit: ServisGorevlendirme, beklenen: str) -> ServisHatasi:
    return ServisHatasi(
        f"Görevlendirme '{GOREV_DURUM_ADLARI[kayit.durum]}' durumunda; "
        f"bu işlem '{GOREV_DURUM_ADLARI[beklenen]}' iken yapılır"
    )


def _bekle(kayit: ServisGorevlendirme, durum: str) -> None:
    if kayit.durum != durum:
        raise _durum_hatasi(kayit, durum)


def _gerekce(gerekce: str | None) -> str:
    metin = (gerekce or "").strip()
    if len(metin) < 3:
        raise ServisGirdiHatasi("Geri çevirmek için gerekçe yazın")
    return metin[:300]


async def _log(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    eylem: str,
    user: User,
    *,
    eski: Any = None,
    yeni: Any = None,
    ip: str | None = None,
) -> None:
    await audit.log(
        db,
        "service_orders",
        f"servis.harcirah_{eylem}",
        entity_id=kayit.service_order_id,
        old_value=eski,
        new_value={"gorevlendirme_id": kayit.id, **(yeni or {})},
        user_id=user.id,
        ip=ip,
    )


async def gorev_getir(db: AsyncSession, gid: int) -> ServisGorevlendirme | None:
    return await db.get(ServisGorevlendirme, gid)


async def kisi_satiri(
    db: AsyncSession, kayit: ServisGorevlendirme, user_id: int
) -> ServisGorevlendirmeKisisi | None:
    return await db.scalar(
        select(ServisGorevlendirmeKisisi).where(
            ServisGorevlendirmeKisisi.gorevlendirme_id == kayit.id,
            ServisGorevlendirmeKisisi.user_id == user_id,
        )
    )


async def _masraf_var_mi(db: AsyncSession, kayit: ServisGorevlendirme) -> bool:
    return bool(
        await db.scalar(
            select(func.count())
            .select_from(HarcirahMasrafi)
            .where(HarcirahMasrafi.gorevlendirme_id == kayit.id)
        )
    )


# --- Onay ----------------------------------------------------------------------------


async def onaya_gonder(
    db: AsyncSession, kayit: ServisGorevlendirme, *, user: User, clock: Clock, ip: str | None
) -> None:
    _bekle(kayit, "TASLAK")
    kayit.durum = "MUDUR_ONAYINDA"
    kayit.onaya_gonderildi_at = clock.now()
    kayit.red_gerekcesi = kayit.red_adimi = kayit.red_at = None
    kayit.version += 1
    await db.flush()
    await _log(db, kayit, "onaya_gonder", user, yeni={"toplam": str(kayit.toplam)}, ip=ip)


async def geri_al(
    db: AsyncSession, kayit: ServisGorevlendirme, *, user: User, ip: str | None
) -> None:
    """Şef onaya gönderileni (ya da onaylanmışı) düzeltmek için Taslak'a çeker."""
    if kayit.durum not in ("MUDUR_ONAYINDA", "FINANS_ONAYINDA", "ONAYLANDI"):
        raise ServisHatasi("Yalnız onay bekleyen ya da onaylanmış görevlendirme geri alınır")
    satirlar = await kisiler(db, kayit.id)
    if any(s.avans_odendi_at is not None for s in satirlar):
        raise ServisHatasi("Avans ödenmiş; görevlendirme geri alınamaz")
    if await _masraf_var_mi(db, kayit):
        raise ServisHatasi("Personel masraf girmiş; görevlendirme geri alınamaz")
    eski = kayit.durum
    kayit.durum = "TASLAK"
    kayit.mudur_onaylayan_id = kayit.mudur_onay_at = None
    kayit.finans_onaylayan_id = kayit.finans_onay_at = None
    kayit.onaya_gonderildi_at = None
    kayit.version += 1
    await db.flush()
    await _log(db, kayit, "geri_al", user, eski={"durum": eski}, ip=ip)


async def mudur_karari(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    *,
    onay: bool,
    gerekce: str | None,
    user: User,
    clock: Clock,
    ip: str | None,
) -> None:
    _bekle(kayit, "MUDUR_ONAYINDA")
    if onay:
        kayit.durum = "FINANS_ONAYINDA"
        kayit.mudur_onaylayan_id = user.id
        kayit.mudur_onay_at = clock.now()
    else:
        _red(kayit, "TASLAK", _gerekce(gerekce), clock)
    kayit.version += 1
    await db.flush()
    await _log(
        db,
        kayit,
        "mudur_onay" if onay else "mudur_red",
        user,
        yeni={"gerekce": kayit.red_gerekcesi} if not onay else None,
        ip=ip,
    )


async def finans_karari(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    *,
    onay: bool,
    gerekce: str | None,
    user: User,
    clock: Clock,
    ip: str | None,
) -> None:
    _bekle(kayit, "FINANS_ONAYINDA")
    if onay:
        kayit.durum = "ONAYLANDI"
        kayit.finans_onaylayan_id = user.id
        kayit.finans_onay_at = clock.now()
    else:
        _red(kayit, "TASLAK", _gerekce(gerekce), clock)
        kayit.mudur_onaylayan_id = kayit.mudur_onay_at = None
    kayit.version += 1
    await db.flush()
    await _log(
        db,
        kayit,
        "finans_onay" if onay else "finans_red",
        user,
        yeni={"gerekce": kayit.red_gerekcesi} if not onay else None,
        ip=ip,
    )


def _red(kayit: ServisGorevlendirme, hedef: str, gerekce: str, clock: Clock) -> None:
    kayit.red_adimi = kayit.durum
    kayit.durum = hedef
    kayit.red_gerekcesi = gerekce
    kayit.red_at = clock.now()


# --- Avans ---------------------------------------------------------------------------


async def avans_yaz(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    user_id: int,
    tutar: Decimal | None,
    *,
    user: User,
    clock: Clock,
    ip: str | None,
) -> None:
    """Avansı ödendi olarak yazar (0 / boş = avans yok)."""
    if kayit.durum != "ONAYLANDI":
        raise ServisHatasi("Avans finans onayından sonra, masraflar kapanışa gitmeden verilir")
    satir = await kisi_satiri(db, kayit, user_id)
    if satir is None:
        raise ServisGirdiHatasi("Bu kişi görevlendirmede yok")
    if tutar is not None and (tutar < 0 or tutar > AZAMI_MASRAF):
        raise ServisGirdiHatasi("Avans tutarı geçersiz")
    eski = str(satir.avans_tutari) if satir.avans_tutari is not None else None
    if not tutar:
        satir.avans_tutari = None
        satir.avans_odendi_at = None
        satir.avans_odeyen_id = None
    else:
        satir.avans_tutari = _tl(tutar)
        satir.avans_odendi_at = clock.now()
        satir.avans_odeyen_id = user.id
    await db.flush()
    await _log(
        db,
        kayit,
        "avans",
        user,
        eski={"kisi": user_id, "avans": eski},
        yeni={"kisi": user_id, "avans": str(satir.avans_tutari) if satir.avans_tutari else None},
        ip=ip,
    )


# --- Personelin masrafları -----------------------------------------------------------


@dataclass
class MasrafGirdisi:
    kalem: str
    tarih: date
    tutar: Decimal
    aciklama: str | None


def _masraf_acik_mi(kayit: ServisGorevlendirme, satir: ServisGorevlendirmeKisisi) -> None:
    if kayit.durum != "ONAYLANDI":
        raise ServisHatasi("Masraf yalnız onaylanmış ve kapanışa gitmemiş görevlendirmeye girilir")
    if satir.masraf_gonderildi_at is not None:
        raise ServisHatasi(
            "Masraflarınızı gönderdiniz; değiştirmek için şefinizin iade etmesi gerekir"
        )


async def masraf_ekle(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    g: MasrafGirdisi,
    *,
    storage_path: str,
    mime_type: str,
    dosya_adi: str,
    boyut: int,
    user: User,
    clock: Clock,
    ip: str | None,
) -> HarcirahMasrafi:
    satir = await kisi_satiri(db, kayit, user.id)
    if satir is None:
        raise ServisHatasi("Bu görevlendirmede değilsiniz")
    _masraf_acik_mi(kayit, satir)
    if g.kalem not in MASRAF_KALEMLERI:
        raise ServisGirdiHatasi("Masraf türü geçersiz")
    if g.tutar <= 0 or g.tutar > AZAMI_MASRAF:
        raise ServisGirdiHatasi("Tutar sıfırdan büyük olmalı")
    bugun = yerel_bugun(clock)
    if g.tarih > bugun:
        raise ServisGirdiHatasi("Masraf tarihi ileride olamaz")
    if g.tarih < kayit.gidis_tarihi - timedelta(days=ONCEDEN_ALINAN_GUN):
        raise ServisGirdiHatasi("Masraf tarihi görevlendirmeden çok önce")
    aciklama = (g.aciklama or "").strip() or None
    if g.kalem == "DIGER" and not aciklama:
        raise ServisGirdiHatasi("'Diğer' masrafa açıklama yazın")
    m = HarcirahMasrafi(
        gorevlendirme_id=kayit.id,
        user_id=user.id,
        kalem=g.kalem,
        tarih=g.tarih,
        tutar=_tl(g.tutar),
        aciklama=aciklama[:300] if aciklama else None,
        storage_path=storage_path,
        mime_type=mime_type,
        dosya_adi=dosya_adi[:255],
        boyut=boyut,
        created_by=user.id,
        updated_by=user.id,
    )
    db.add(m)
    await db.flush()
    await _log(
        db,
        kayit,
        "masraf_ekle",
        user,
        yeni={"masraf": m.id, "kalem": m.kalem, "tutar": str(m.tutar)},
        ip=ip,
    )
    return m


async def masraf_sil(db: AsyncSession, m: HarcirahMasrafi, *, user: User, ip: str | None) -> None:
    kayit = await db.get(ServisGorevlendirme, m.gorevlendirme_id)
    if kayit is None or m.user_id != user.id:
        raise ServisHatasi("Yalnız kendi masrafınızı silebilirsiniz")
    satir = await kisi_satiri(db, kayit, user.id)
    if satir is None:
        raise ServisHatasi("Bu görevlendirmede değilsiniz")
    _masraf_acik_mi(kayit, satir)
    eski = {"masraf": m.id, "kalem": m.kalem, "tutar": str(m.tutar)}
    await db.delete(m)
    await db.flush()
    await _log(db, kayit, "masraf_sil", user, eski=eski, ip=ip)


async def masraf_gonder(
    db: AsyncSession, kayit: ServisGorevlendirme, *, user: User, clock: Clock, ip: str | None
) -> None:
    satir = await kisi_satiri(db, kayit, user.id)
    if satir is None:
        raise ServisHatasi("Bu görevlendirmede değilsiniz")
    _masraf_acik_mi(kayit, satir)
    satir.masraf_gonderildi_at = clock.now()
    satir.iade_notu = None
    await db.flush()
    await _log(db, kayit, "masraf_gonder", user, ip=ip)


async def kisi_iade(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    user_id: int,
    notu: str | None,
    *,
    user: User,
    ip: str | None,
) -> None:
    """Şef gönderilmiş masrafları düzeltme için kişiye geri açar."""
    _bekle(kayit, "ONAYLANDI")
    satir = await kisi_satiri(db, kayit, user_id)
    if satir is None:
        raise ServisGirdiHatasi("Bu kişi görevlendirmede yok")
    if satir.masraf_gonderildi_at is None:
        raise ServisHatasi("Bu kişi masraflarını henüz göndermedi")
    satir.masraf_gonderildi_at = None
    satir.iade_notu = _gerekce(notu)
    await db.flush()
    await _log(
        db, kayit, "masraf_iade", user, yeni={"kisi": user_id, "not": satir.iade_notu}, ip=ip
    )


async def masraf_reddet(
    db: AsyncSession,
    m: HarcirahMasrafi,
    gerekce: str | None,
    *,
    kaldir: bool,
    user: User,
    clock: Clock,
    ip: str | None,
) -> None:
    """Tek masraf satırını reddeder (ya da reddi kaldırır). Durum kontrolü uçta."""
    kayit = await db.get(ServisGorevlendirme, m.gorevlendirme_id)
    if kayit is None:
        raise ServisHatasi("Görevlendirme bulunamadı")
    if kaldir:
        m.red_gerekcesi = None
        m.reddeden_id = None
        m.reddedildi_at = None
    else:
        m.red_gerekcesi = _gerekce(gerekce)
        m.reddeden_id = user.id
        m.reddedildi_at = clock.now()
    m.updated_by = user.id
    await db.flush()
    await _log(
        db,
        kayit,
        "masraf_red_kaldir" if kaldir else "masraf_red",
        user,
        yeni={"masraf": m.id, "gerekce": m.red_gerekcesi},
        ip=ip,
    )


# --- Kapanış ---------------------------------------------------------------------------


async def kapanisa_gonder(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    gercek_gunler: dict[int, int],
    *,
    user: User,
    clock: Clock,
    ip: str | None,
) -> None:
    _bekle(kayit, "ONAYLANDI")
    satirlar = await kisiler(db, kayit.id)
    eksik = [s for s in satirlar if s.masraf_gonderildi_at is None]
    if eksik:
        raise ServisHatasi(
            f"{len(eksik)} kişi masraflarını henüz göndermedi; herkes gönderince kapanışa gider"
        )
    for s in satirlar:
        gun = gercek_gunler.get(s.user_id)
        if gun is None:
            s.gercek_gun = None
            continue
        if gun < 1 or gun > AZAMI_GUN:
            raise ServisGirdiHatasi(f"Gün sayısı 1 ile {AZAMI_GUN} arasında olmalı")
        s.gercek_gun = None if gun == s.gun else gun
    kayit.durum = "MASRAF_FINANSTA"
    kayit.kapanisa_gonderildi_at = clock.now()
    kayit.red_gerekcesi = kayit.red_adimi = kayit.red_at = None
    kayit.version += 1
    await db.flush()
    await _log(
        db,
        kayit,
        "kapanisa_gonder",
        user,
        yeni={"gercek_gun": {str(s.user_id): s.gercek_gun for s in satirlar if s.gercek_gun}},
        ip=ip,
    )


async def kapanis_karari(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    *,
    onay: bool,
    gerekce: str | None,
    user: User,
    clock: Clock,
    ip: str | None,
) -> None:
    _bekle(kayit, "MASRAF_FINANSTA")
    if onay:
        kayit.durum = "KAPANDI"
        kayit.kapatan_id = user.id
        kayit.kapandi_at = clock.now()
    else:
        _red(kayit, "ONAYLANDI", _gerekce(gerekce), clock)
        kayit.kapanisa_gonderildi_at = None
    kayit.version += 1
    await db.flush()
    ozet = await kisi_ozetleri(db, kayit) if onay else None
    await _log(
        db,
        kayit,
        "kapandi" if onay else "kapanis_red",
        user,
        yeni=(
            {"hak": str(sum((k.hak for k in ozet), _SIFIR))}
            if ozet is not None
            else {"gerekce": kayit.red_gerekcesi}
        ),
        ip=ip,
    )


async def odeme_yap(
    db: AsyncSession,
    kayit: ServisGorevlendirme,
    user_id: int,
    *,
    geri_al: bool,
    user: User,
    clock: Clock,
    ip: str | None,
) -> None:
    _bekle(kayit, "KAPANDI")
    satir = await kisi_satiri(db, kayit, user_id)
    if satir is None:
        raise ServisGirdiHatasi("Bu kişi görevlendirmede yok")
    if geri_al:
        satir.odeme_at = None
        satir.odeme_yapan_id = None
    else:
        if satir.odeme_at is not None:
            raise ServisHatasi("Bu kişinin ödemesi zaten işaretlendi")
        satir.odeme_at = clock.now()
        satir.odeme_yapan_id = user.id
    await db.flush()
    await _log(
        db, kayit, "odeme_geri_al" if geri_al else "odeme", user, yeni={"kisi": user_id}, ip=ip
    )


# --- Kişi özeti ------------------------------------------------------------------------


@dataclass
class KisiOzeti:
    user_id: int
    gun: int
    gunluk_birim: Decimal
    gunluk_hak: Decimal
    masraf: Decimal  # onaylı (reddedilmemiş) masraf
    reddedilen: Decimal
    hak: Decimal
    avans: Decimal
    net: Decimal  # artı: personele ödenir; eksi: personelden geri alınır
    tahmini: Decimal


async def masraflar(
    db: AsyncSession, kayit: ServisGorevlendirme, user_id: int | None = None
) -> list[HarcirahMasrafi]:
    q = select(HarcirahMasrafi).where(HarcirahMasrafi.gorevlendirme_id == kayit.id)
    if user_id is not None:
        q = q.where(HarcirahMasrafi.user_id == user_id)
    return list((await db.scalars(q.order_by(HarcirahMasrafi.tarih, HarcirahMasrafi.id))).all())


def kisi_ozeti(s: ServisGorevlendirmeKisisi, satirlar: list[HarcirahMasrafi]) -> KisiOzeti:
    gun = s.gercek_gun or s.gun
    gunluk = _tl(s.gunluk_birim * gun)
    onayli = _tl(sum((m.tutar for m in satirlar if m.red_gerekcesi is None), _SIFIR))
    red = _tl(sum((m.tutar for m in satirlar if m.red_gerekcesi is not None), _SIFIR))
    avans = _tl(s.avans_tutari) if s.avans_odendi_at is not None else _SIFIR
    hak = _tl(gunluk + onayli)
    return KisiOzeti(
        user_id=s.user_id,
        gun=gun,
        gunluk_birim=_tl(s.gunluk_birim),
        gunluk_hak=gunluk,
        masraf=onayli,
        reddedilen=red,
        hak=hak,
        avans=avans,
        net=_tl(hak - avans),
        tahmini=_tl(s.toplam),
    )


async def kisi_ozetleri(db: AsyncSession, kayit: ServisGorevlendirme) -> list[KisiOzeti]:
    tum = await masraflar(db, kayit)
    return [
        kisi_ozeti(s, [m for m in tum if m.user_id == s.user_id])
        for s in await kisiler(db, kayit.id)
    ]


async def gerceklesen_toplamlar(db: AsyncSession, gidler: list[int]) -> dict[int, Decimal]:
    """Kapanmış görevlendirmelerin gerçekleşen tutarı (iş kârlılığı için, toplu)."""
    if not gidler:
        return {}
    satirlar = (
        await db.scalars(
            select(ServisGorevlendirmeKisisi).where(
                ServisGorevlendirmeKisisi.gorevlendirme_id.in_(gidler)
            )
        )
    ).all()
    tum = (
        await db.scalars(
            select(HarcirahMasrafi).where(HarcirahMasrafi.gorevlendirme_id.in_(gidler))
        )
    ).all()
    sonuc: dict[int, Decimal] = {g: _SIFIR for g in gidler}
    for s in satirlar:
        oz = kisi_ozeti(
            s,
            [m for m in tum if m.gorevlendirme_id == s.gorevlendirme_id and m.user_id == s.user_id],
        )
        sonuc[s.gorevlendirme_id] = _tl(sonuc[s.gorevlendirme_id] + oz.hak)
    return sonuc


def masraf_sozlugu(m: HarcirahMasrafi) -> dict[str, Any]:
    return {
        "id": m.id,
        "user_id": m.user_id,
        "kalem": m.kalem,
        "kalem_adi": MASRAF_KALEM_ADLARI[m.kalem],
        "tarih": m.tarih,
        "tutar": m.tutar,
        "aciklama": m.aciklama,
        "dosya_adi": m.dosya_adi,
        "mime_type": m.mime_type,
        "red_gerekcesi": m.red_gerekcesi,
        "reddedildi_at": m.reddedildi_at,
        "created_at": m.created_at,
    }
