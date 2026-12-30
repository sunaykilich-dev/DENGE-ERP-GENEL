"""Devam takibi: birden çok kişinin günü, haftası ya da ayı (Tüm personel görünümü).

Kişi başına hesap `pdks.gun_ozeti`dir; burada yalnız kayıtlar tek sorguda okunur
ve kaydı olmayan günün nedeni (izin, planlı eğitim, resmî tatil) işlenir.
"""

import calendar
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PdksKaydi, User
from app.services import mesai_bildirim, pdks
from app.services.teknik_servis.yerel_zaman import yerel_gun, yerel_gun_araligi

EK_DURUM_ADLARI = {"IZINLI": "İzinli / eğitimde", "TATIL": "Resmî tatil"}


async def gorunen_kisiler(db: AsyncSession, aktor: User) -> list[User]:
    """`pdks.gorebilir_mi` ile aynı kural (K5), çalışan personel için."""
    sorgu = select(User).where(
        User.is_active.is_(True), User.ayrilis_tarihi.is_(None), User.account_id.is_(None)
    )
    if not aktor.has(pdks.IZIN):
        sorgu = sorgu.where(or_(User.id == aktor.id, User.yonetici_id == aktor.id))
    return list(await db.scalars(sorgu.order_by(User.full_name)))


def nedeni_isle(ozet: dict[str, Any], t: mesai_bildirim.Takvim, user_id: int, gun: date) -> None:
    """Hafta içi kayıtsız gün izin ya da tatilse öyle adlandırılır."""
    if ozet["durum"] != "KAYIT_YOK":
        return
    if not t.is_gunu(gun):
        ozet["durum"] = "TATIL"
    elif not t.calisir(user_id, gun):
        ozet["durum"] = "IZINLI"
    else:
        return
    ozet["durum_adi"] = EK_DURUM_ADLARI[ozet["durum"]]


def say(ozetler: list[dict[str, Any]]) -> dict[str, int]:
    sayac: dict[str, int] = {}
    for o in ozetler:
        sayac[o["durum"]] = sayac.get(o["durum"], 0) + 1
    return sayac


async def _kayitlar(
    db: AsyncSession, kisiler: list[User], ilk: date, son: date
) -> dict[tuple[int, date], list[PdksKaydi]]:
    satirlar = await db.scalars(
        select(PdksKaydi)
        .where(
            PdksKaydi.user_id.in_([k.id for k in kisiler]),
            PdksKaydi.an >= yerel_gun_araligi(ilk)[0],
            PdksKaydi.an < yerel_gun_araligi(son)[1],
            PdksKaydi.iptal_edildi.is_(False),
        )
        .order_by(PdksKaydi.an, PdksKaydi.id)
    )
    sonuc: dict[tuple[int, date], list[PdksKaydi]] = {}
    for k in satirlar:
        sonuc.setdefault((k.user_id, yerel_gun(k.an)), []).append(k)
    return sonuc


def _mesai(m: pdks.Mesai) -> dict[str, Any]:
    return {
        "baslangic": m.baslangic.strftime("%H:%M"),
        "bitis": m.bitis.strftime("%H:%M"),
        "tolerans_dk": m.tolerans_dk,
    }


async def gun(db: AsyncSession, aktor: User, gun_: date, an: datetime) -> dict[str, Any]:
    bugun = yerel_gun(an)
    if gun_ > bugun or gun_.year < 2020:
        raise pdks.PdksHatasi("Geçersiz gün.")
    kisiler = [
        k
        for k in await gorunen_kisiler(db, aktor)
        if not k.ise_giris_tarihi or k.ise_giris_tarihi <= gun_
    ]
    m = await pdks.mesai(db)
    t = await mesai_bildirim.takvim(db, gun_, gun_, [k.id for k in kisiler])
    kayitlar = await _kayitlar(db, kisiler, gun_, gun_)
    adlar = await pdks._kapi_adlari(db)
    koordinat = aktor.has(pdks.IZIN)
    satirlar = []
    for k in kisiler:
        gunun = kayitlar.get((k.id, gun_), [])
        ozet = pdks.gun_ozeti(gun_, gunun, m, bugun)
        nedeni_isle(ozet, t, k.id, gun_)
        ozet["kisi"] = {"id": k.id, "ad": k.full_name}
        ozet["kayitlar"] = [pdks.kayit_satiri(x, adlar, koordinat=koordinat) for x in gunun]
        satirlar.append(ozet)
    return {
        "gun": gun_.isoformat(),
        "mesai": _mesai(m),
        "satirlar": satirlar,
        "sayac": say(satirlar),
    }


async def _araligin_ozetleri(
    db: AsyncSession, aktor: User, ilk: date, son: date, m: pdks.Mesai, bugun: date
) -> list[tuple[User, list[dict[str, Any]]]]:
    """Kişi başına gün özetleri; işe girişten önceki günler yoktur."""
    if ilk > son:
        return []
    kisiler = await gorunen_kisiler(db, aktor)
    t = await mesai_bildirim.takvim(db, ilk, son, [k.id for k in kisiler])
    kayitlar = await _kayitlar(db, kisiler, ilk, son)
    sonuc = []
    for k in kisiler:
        g = max(ilk, k.ise_giris_tarihi) if k.ise_giris_tarihi else ilk
        if g > son:
            continue
        ozetler = []
        while g <= son:
            ozet = pdks.gun_ozeti(g, kayitlar.get((k.id, g), []), m, bugun)
            nedeni_isle(ozet, t, k.id, g)
            ozetler.append(ozet)
            g += timedelta(days=1)
        sonuc.append((k, ozetler))
    return sonuc


def _toplam_satiri(k: User, ozetler: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "kisi": {"id": k.id, "ad": k.full_name},
        "sayac": say(ozetler),
        "gelinen_gun": sum(1 for o in ozetler if o["kayit_sayisi"]),
        "gec_dk": sum(o["gec_dk"] for o in ozetler),
        "calisilan_dk": sum(o["calisilan_dk"] or 0 for o in ozetler),
    }


async def hafta(db: AsyncSession, aktor: User, gun_: date, an: datetime) -> dict[str, Any]:
    """`gun_`in haftası (pazartesi–pazar); kişi başına satır, bugüne kadarki günlerle."""
    bugun = yerel_gun(an)
    if gun_.year < 2020 or gun_ > bugun + timedelta(days=6):
        raise pdks.PdksHatasi("Geçersiz gün.")
    ilk = gun_ - timedelta(days=gun_.weekday())
    if ilk > bugun:
        raise pdks.PdksHatasi("Geçersiz gün.")
    m = await pdks.mesai(db)
    son = min(ilk + timedelta(days=6), bugun)
    satirlar = [
        {**_toplam_satiri(k, ozetler), "gunler": ozetler}
        for k, ozetler in await _araligin_ozetleri(db, aktor, ilk, son, m, bugun)
    ]
    return {"ilk_gun": ilk.isoformat(), "mesai": _mesai(m), "satirlar": satirlar}


async def ay(db: AsyncSession, aktor: User, yil: int, ay_no: int, an: datetime) -> dict[str, Any]:
    if not 1 <= ay_no <= 12 or not 2020 <= yil <= 2100:
        raise pdks.PdksHatasi("Geçersiz ay.")
    bugun = yerel_gun(an)
    ilk = date(yil, ay_no, 1)
    son = min(date(yil, ay_no, calendar.monthrange(yil, ay_no)[1]), bugun)
    m = await pdks.mesai(db)
    satirlar = [
        _toplam_satiri(k, ozetler)
        for k, ozetler in await _araligin_ozetleri(db, aktor, ilk, son, m, bugun)
    ]
    return {"mesai": _mesai(m), "satirlar": satirlar}
