"""Şirket rehberi ve organizasyon şeması (İK ekleri, 2026-12-16).

Kararlar (`.yerel_notlar/IK_EKLER_KARARLAR_2026-12-16.md`):

- **O1** Şemayı HERKES görür (üç şirket; ad, unvan, birim); yönetici
  bağlarını yalnız İK değiştirir — bu, var olan `PUT /api/personel/{id}/yonetici`
  ucudur (`personel.yaz`, döngü/ayrılmış yönetici kontrolü, denetim izi).
- **R1** Rehberde dahili + iş cep + e-posta; herkes görür. Kişisel cep yok.

Rehber KAPSAMSIZDIR (personel listesinin birim kapsamı burada uygulanmaz):
herkesin herkesi bulabilmesi kararın kendisidir. Bu yüzden çıktı yalnız iş
iletişimi ve şema alanlarını taşır; sicil, notlar, rol, giriş durumu YOK.

Kimler: çalışan (aktif, ayrılış tarihi yok) iç kullanıcılar (`account_id`
boş). Giriş hesabı kapalı personel de rehberdedir (sahada telefonla aranır).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.services import audit

# --- Normalleştirme ---------------------------------------------------------------


class RehberGirdiHatasi(ValueError):
    pass


def dahili_temizle(deger: Any) -> str | None:
    """Dahili: yalnız rakam, 2–6 hane. Excel'den sayı (`123.0`) da gelebilir."""
    if deger is None:
        return None
    if isinstance(deger, float) and deger.is_integer():
        deger = int(deger)
    metin = re.sub(r"\s+", "", str(deger))
    if not metin:
        return None
    if not re.fullmatch(r"[0-9]{2,6}", metin):
        raise RehberGirdiHatasi(f"Dahili numara 2–6 haneli rakam olmalı: {deger}")
    return metin


def cep_temizle(deger: Any) -> str | None:
    """İş cep: 05XXXXXXXXX. +90 / 90 / 0 önekleri ve boşluk, tire, parantez kabul."""
    if deger is None:
        return None
    if isinstance(deger, float) and deger.is_integer():
        deger = int(deger)
    rakam = re.sub(r"\D", "", str(deger))
    if not rakam:
        return None
    if rakam.startswith("90") and len(rakam) == 12:
        rakam = rakam[2:]
    if len(rakam) == 10 and rakam.startswith("5"):
        rakam = "0" + rakam
    if not re.fullmatch(r"05[0-9]{9}", rakam):
        raise RehberGirdiHatasi(f"İş cep 05XX XXX XX XX biçiminde olmalı: {deger}")
    return rakam


# --- Liste (rehber + şema aynı veri) ---------------------------------------------


def _calisan_ic_kullanicilar():
    return (
        select(User)
        .where(
            User.is_active.is_(True),
            User.ayrilis_tarihi.is_(None),
            User.account_id.is_(None),
        )
        .order_by(User.full_name)
    )


def kisi_satiri(kisi: User, sirket_adlari: dict[str, str] | None = None) -> dict[str, Any]:
    adlar = sirket_adlari or {}
    return {
        "id": kisi.id,
        "ad": kisi.full_name,
        "unvan": kisi.unvan,
        "birimler": sorted(u.birim for u in kisi.birimler),
        "birincil_birim": kisi.birincil_birim,
        "sirketler": [{"kod": k, "ad": adlar.get(k, k)} for k in kisi.sirket_kodlari],
        "yonetici_id": kisi.yonetici_id,
        "dahili_no": kisi.dahili_no,
        "is_cep": kisi.is_cep,
        "email": kisi.email,
    }


async def liste(db: AsyncSession) -> list[dict[str, Any]]:
    """Çalışan herkes. Ayrılmış yöneticiye bağlı kişinin `yonetici_id`'si
    listede bulunmayan bir kimliği gösterebilir; şema onu kök sayar ve
    `sorunlar` bunu İK'ya bildirir."""
    from app.models.rbac import Sirket

    sirket_adlari = dict((await db.execute(select(Sirket.kod, Sirket.ad))).all())
    kisiler = (await db.scalars(_calisan_ic_kullanicilar())).all()
    return [kisi_satiri(k, sirket_adlari) for k in kisiler]


# --- Şema sorunları (İK) ---------------------------------------------------------


async def sorunlar(db: AsyncSession) -> list[dict[str, Any]]:
    """Org şemasındaki eksik ve bozuk bağlar.

    - YONETICISIZ: yöneticisi girilmemiş (genel müdür gibi gerçek kökler de
      burada görünür; İK listeden bilerek boş bırakılanları ayırt eder).
    - AYRILMIS_YONETICI: yöneticisi işten ayrılmış ya da pasif.
    - DONGU: yönetici zinciri kendine dönüyor (ucun kontrolünden önce girilmiş
      eski veri olabilir); izin onay zinciri ve PDKS onayı bunu takılır.
    """
    tum = {k.id: k for k in (await db.scalars(select(User).where(User.account_id.is_(None)))).all()}
    calisan = {i: k for i, k in tum.items() if k.is_active and k.ayrilis_tarihi is None}
    cikti: list[dict[str, Any]] = []
    for kisi in sorted(calisan.values(), key=lambda k: k.full_name):
        if kisi.yonetici_id is None:
            cikti.append(_sorun(kisi, "YONETICISIZ", "Yöneticisi girilmemiş"))
            continue
        yonetici = tum.get(kisi.yonetici_id)
        if yonetici is None or yonetici.id not in calisan:
            ad = yonetici.full_name if yonetici else "bilinmeyen kişi"
            cikti.append(_sorun(kisi, "AYRILMIS_YONETICI", f"Yöneticisi ({ad}) artık çalışmıyor"))
            continue
        gorulen = {kisi.id}
        adim = yonetici
        while adim is not None and adim.yonetici_id is not None:
            if adim.yonetici_id in gorulen:
                cikti.append(_sorun(kisi, "DONGU", "Yönetici zinciri döngüye giriyor"))
                break
            gorulen.add(adim.id)
            adim = tum.get(adim.yonetici_id)
    return cikti


def _sorun(kisi: User, kod: str, aciklama: str) -> dict[str, Any]:
    return {
        "id": kisi.id,
        "ad": kisi.full_name,
        "unvan": kisi.unvan,
        "birincil_birim": kisi.birincil_birim,
        "yonetici_id": kisi.yonetici_id,
        "kod": kod,
        "aciklama": aciklama,
    }


# --- Santral listesi Excel yüklemesi ---------------------------------------------

# Başlık eşleme: küçük harf, Türkçe harfler sadeleştirilmiş.
_BASLIKLAR = {
    "sicil": "sicil_no",
    "sicil no": "sicil_no",
    "sicil numarasi": "sicil_no",
    "ad": "ad",
    "ad soyad": "ad",
    "adi soyadi": "ad",
    "personel": "ad",
    "dahili": "dahili_no",
    "dahili no": "dahili_no",
    "dahili numara": "dahili_no",
    "is cep": "is_cep",
    "is cep telefonu": "is_cep",
    "cep": "is_cep",
    "gsm": "is_cep",
}
_TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def _sade(metin: Any) -> str:
    return re.sub(r"\s+", " ", str(metin or "").translate(_TR).lower().replace(".", " ")).strip()


@dataclass
class AktarimSonucu:
    satir: int = 0
    guncellenecek: list[dict[str, Any]] = field(default_factory=list)
    degismeyen: int = 0
    eslesmeyen: list[dict[str, Any]] = field(default_factory=list)
    hatali: list[dict[str, Any]] = field(default_factory=list)
    mukerrer_dahili: list[dict[str, Any]] = field(default_factory=list)
    uygulandi: bool = False

    def sozluk(self) -> dict[str, Any]:
        return {
            "satir": self.satir,
            "guncellenecek": self.guncellenecek,
            "degismeyen": self.degismeyen,
            "eslesmeyen": self.eslesmeyen,
            "hatali": self.hatali,
            "mukerrer_dahili": self.mukerrer_dahili,
            "uygulandi": self.uygulandi,
        }


def _satirlari_oku(icerik: bytes) -> list[dict[str, Any]]:
    from openpyxl import load_workbook

    try:
        kitap = load_workbook(BytesIO(icerik), read_only=True, data_only=True)
    except Exception as exc:  # bozuk / xlsx olmayan dosya
        raise RehberGirdiHatasi("Dosya okunamadı; .xlsx biçiminde bir Excel yükleyin.") from exc
    sayfa = kitap.worksheets[0]
    satirlar = sayfa.iter_rows(values_only=True)
    baslik = next(satirlar, None)
    if not baslik:
        raise RehberGirdiHatasi("Excel boş.")
    kolonlar = {i: _BASLIKLAR.get(_sade(b)) for i, b in enumerate(baslik)}
    bulunan = {v for v in kolonlar.values() if v}
    if not ({"sicil_no", "ad"} & bulunan):
        raise RehberGirdiHatasi("Excel'de 'Sicil No' ya da 'Ad Soyad' sütunu olmalı.")
    if not ({"dahili_no", "is_cep"} & bulunan):
        raise RehberGirdiHatasi("Excel'de 'Dahili' ya da 'İş Cep' sütunu olmalı.")
    cikti = []
    for no, satir in enumerate(satirlar, start=2):
        kayit: dict[str, Any] = {"excel_satiri": no}
        for i, deger in enumerate(satir):
            alan = kolonlar.get(i)
            if alan:
                kayit[alan] = deger
        if any(kayit.get(a) not in (None, "") for a in ("sicil_no", "ad")):
            cikti.append(kayit)
    return cikti


async def ice_aktar(
    db: AsyncSession, icerik: bytes, *, uygula: bool, aktor: User, ip: str | None = None
) -> AktarimSonucu:
    """Santral listesi: önce önizleme (`uygula=False`), sonra yazma.

    Eşleşme önce sicil no, yoksa ad soyad (büyük/küçük harf ve Türkçe harf
    farkı gözetmeden, tek kişiyle eşleşirse). Excel'de boş hücre mevcut değeri
    SİLMEZ (yalnız dolu hücreler yazılır). Aynı dahili iki kişide ise uyarı
    verilir, engellenmez (ortak hat olabilir).
    """
    from app.services.teknik_servis import kapsam

    satirlar = _satirlari_oku(icerik)
    # Yazma KAPSAMLIDIR: birim kapsamlı yönetici yalnız kendi personelini
    # günceller (okuma kapsamsız, yazma değil).
    kisiler = (
        await db.scalars(kapsam.kapsam_personel(_calisan_ic_kullanicilar(), aktor, User.id))
    ).all()
    sicilden = {k.sicil_no.strip(): k for k in kisiler if k.sicil_no}
    addan: dict[str, list[User]] = {}
    for k in kisiler:
        addan.setdefault(_sade(k.full_name), []).append(k)

    sonuc = AktarimSonucu(satir=len(satirlar))
    yazilacak: dict[int, tuple[User, dict[str, str]]] = {}
    for s in satirlar:
        kisi = None
        sicil = str(s.get("sicil_no") or "").strip()
        if sicil.endswith(".0"):
            sicil = sicil[:-2]
        if sicil:
            kisi = sicilden.get(sicil)
        if kisi is None and s.get("ad"):
            adaylar = addan.get(_sade(s["ad"]), [])
            kisi = adaylar[0] if len(adaylar) == 1 else None
        etiket = sicil or str(s.get("ad") or "")
        if kisi is None:
            sonuc.eslesmeyen.append({"excel_satiri": s["excel_satiri"], "kisi": etiket})
            continue
        try:
            yeni: dict[str, str] = {}
            if s.get("dahili_no") not in (None, ""):
                yeni["dahili_no"] = dahili_temizle(s["dahili_no"])  # type: ignore[assignment]
            if s.get("is_cep") not in (None, ""):
                yeni["is_cep"] = cep_temizle(s["is_cep"])  # type: ignore[assignment]
        except RehberGirdiHatasi as exc:
            sonuc.hatali.append(
                {"excel_satiri": s["excel_satiri"], "kisi": kisi.full_name, "hata": str(exc)}
            )
            continue
        degisen = {a: v for a, v in yeni.items() if getattr(kisi, a) != v}
        if not degisen:
            sonuc.degismeyen += 1
            continue
        onceki = yazilacak.get(kisi.id, (kisi, {}))[1]
        yazilacak[kisi.id] = (kisi, {**onceki, **degisen})

    for kisi, degisen in yazilacak.values():
        sonuc.guncellenecek.append(
            {
                "id": kisi.id,
                "ad": kisi.full_name,
                "eski": {a: getattr(kisi, a) for a in degisen},
                "yeni": degisen,
            }
        )

    # Mükerrer dahili: yükleme SONRASI duruma göre.
    son_dahili: dict[str, list[str]] = {}
    for k in kisiler:
        d = yazilacak.get(k.id, (k, {}))[1].get("dahili_no", k.dahili_no)
        if d:
            son_dahili.setdefault(d, []).append(k.full_name)
    sonuc.mukerrer_dahili = [
        {"dahili_no": d, "kisiler": sorted(adlar)}
        for d, adlar in sorted(son_dahili.items())
        if len(adlar) > 1
    ]

    if uygula:
        for kisi, degisen in yazilacak.values():
            for alan, deger in degisen.items():
                setattr(kisi, alan, deger)
            await audit.log_change(
                db, kisi, "rehber.ice_aktar", user_id=aktor.id, ip=ip, is_personal_data=True
            )
        await db.flush()
        sonuc.uygulandi = True
    return sonuc
