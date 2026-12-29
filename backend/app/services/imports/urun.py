"""Ürün kataloğu profili: muhasebe/eski ERP ürün listesinden toplu ürün açılışı.

Her ürün bir şirkete ait olabilir (2026-11-23 kararı: Telekom telsizlerini,
Elektronik güvenlik cihazlarını, Mobilite kendi ürünlerini görür) ya da ORTAK
olur (her şirket görür). Görünürlük kuralı `services/sirket_kapsami.py`'de.

Kimlik politikası türden gelir: seri numaralı cihaz (`CIHAZ_SERILI`) → SERI_NO;
"Cihaz (IMEI)" → IMEI (takip cihazı, dashcam; 2026-11-30); aksesuar, sarf ve
hizmet → kimliksiz (YOK, adetle izlenir); "Yedek parça" → kimliksiz ve
`yedek_parca` işaretli (servis parça açılış stoğu bunu ister).

Anahtar ürün kodudur (`uq_products_code`): sistemde olan kod çakışma verir,
varsayılan ATLA; "güncelle" kararıyla dosyada dolu alanlar yazılır.
"""

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import Product, UrunAlisFiyati
from app.models.catalog import OLCU_BIRIMLERI
from app.permissions import SIRKETLER
from app.services.imports.cekirdek import Profil, SatirSonucu, Sutun
from app.services.imports.ortak import tutar_coz
from app.services.normalize import clean_cell, tr_normkey
from app.services.urun_kodu import urunler_bul

# Dosyadaki yazım → (tip, kimlik). Anahtarlar tr_normkey'den geçmiş hâliyle.
TUR_ESLEME: dict[str, tuple[str, str]] = {
    "cihaz": ("CIHAZ_SERILI", "SERI_NO"),
    "cihaz serili": ("CIHAZ_SERILI", "SERI_NO"),
    "cihaz_serili": ("CIHAZ_SERILI", "SERI_NO"),
    "seri nolu cihaz": ("CIHAZ_SERILI", "SERI_NO"),
    "aksesuar": ("AKSESUAR", "YOK"),
    "sarf": ("AKSESUAR", "YOK"),
    "malzeme": ("AKSESUAR", "YOK"),
    "hizmet": ("HIZMET", "YOK"),
    # 2026-11-30 stok aktarımı: IMEI'li takip cihazı ve kamera (Mobilite).
    "cihaz (imei)": ("CIHAZ_SERILI", "IMEI"),
    "cihaz imei": ("CIHAZ_SERILI", "IMEI"),
    "imei": ("CIHAZ_SERILI", "IMEI"),
    # Servis yedek parçası: adetle izlenir, `yedek_parca` işaretli açılır
    # (parça açılış stoğu ve servis parça hareketi bunu ister).
    "yedek parca": ("AKSESUAR", "YOK"),
    "parca": ("AKSESUAR", "YOK"),
}
# (ürün alanı, dosya alanı, saklanan ondalık hane)
FIYAT_ALANLARI = (
    ("list_price", "liste_fiyati", 2),
    ("alis_fiyati", "alis_fiyati", 4),
    ("bayi_fiyati", "bayi_fiyati", 4),
)
PARA_BIRIMLERI = ("TRY", "USD", "EUR")
YEDEK_PARCA_YAZIMLARI = {"yedek parca", "parca"}
ORTAK_YAZIMLARI = {"", "ortak", "hepsi", "tum sirketler", "tumu"}

KOLON = Product.__table__.c
SINIRLAR = {alan: KOLON[alan].type.length for alan in ("code", "name", "brand", "supplier_code")}

SUTUNLAR = (
    Sutun("kod", ("Ürün Kodu", "Kod", "Urun Kodu"), zorunlu=True, aciklama="Tekil ürün kodu."),
    Sutun("ad", ("Ürün Adı", "Tanım", "Ad", "Urun Adi"), zorunlu=True, aciklama="Ürün adı."),
    Sutun(
        "tur",
        ("Tür", "Tur"),
        aciklama=(
            "Cihaz (seri no'lu) / Cihaz (IMEI) / Aksesuar / Yedek parça / Hizmet. Boşsa Aksesuar."
        ),
        ham=True,
    ),
    Sutun(
        "sirket",
        ("Şirket", "Sirket"),
        aciklama="TELEKOM / ELEKTRONIK / MOBILITE ya da Ortak (boş = Ortak).",
        ham=True,
    ),
    Sutun("birim", ("Ölçü Birimi", "Birim"), aciklama=", ".join(OLCU_BIRIMLERI) + "."),
    Sutun("marka", ("Marka",), aciklama="Ör. HYTERA."),
    Sutun(
        "tedarikci_kodu",
        ("ERP Kodu", "Tedarikçi Kodu", "Tedarikci Kodu"),
        aciklama="Eski ERP / tedarikçi kodu (ürün kodundan farklıysa).",
    ),
    Sutun(
        "liste_fiyati",
        ("Liste Fiyatı", "Son Kullanıcı Fiyatı"),
        aciklama="Son kullanıcı fiyatı. Ondalık virgülle: 1,25.",
        ham=True,
    ),
    Sutun(
        "alis_fiyati",
        ("Alış Fiyatı",),
        aciklama="Yalnız maliyet yetkisi olan yükleyebilir ve görür.",
        ham=True,
    ),
    Sutun(
        "bayi_fiyati",
        ("Bayi Fiyatı",),
        aciklama="Yalnız maliyet yetkisi olan yükleyebilir ve görür.",
        ham=True,
    ),
    Sutun(
        "para_birimi",
        ("Para Birimi",),
        aciklama="TRY / USD / EUR; üç fiyat için ortak. Boşsa TRY.",
        ham=True,
    ),
    Sutun("notlar", ("Not", "Notlar", "Açıklama"), aciklama="Serbest not."),
)


def _fiyat_coz(deger: object, hane: int) -> Decimal | None:
    """Fiyat hücresi; boş ve 0 = fiyat yok.

    `"1.734"` belirsizdir (1,734 mü, 1734 mü): `tutar_coz` binlik sayar, sayı
    biçimli Excel hücresi ise ondalık gönderir. Parça listesinde yanlış yorum
    fiyatı bin kat değiştirir; bu yüzden tahmin edilmez, hata verilir.
    """
    metin = clean_cell(deger)
    if not metin:
        return None
    if re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", metin):
        raise ValueError(f"{metin} belirsiz; ondalığı virgülle yazın (ör. 1,734 ya da 1734)")
    if re.fullmatch(r"\d+\.\d+", metin):
        tutar = Decimal(metin)
    else:
        tutar = tutar_coz(metin)
    if not tutar.is_finite() or tutar < 0 or tutar >= 10**10:
        raise ValueError(f"geçersiz tutar: {metin}")
    return tutar.quantize(Decimal(1).scaleb(-hane), ROUND_HALF_UP) or None


def _sirket_coz(deger: str) -> str | None:
    """'DENGE TELEKOM', 'telekom', 'TELEKOM' → TELEKOM; boş/ortak → None."""
    anahtar = tr_normkey(deger)
    if anahtar in ORTAK_YAZIMLARI:
        return None
    for kod, ad in SIRKETLER.items():
        if anahtar in (tr_normkey(kod), tr_normkey(ad), tr_normkey(ad.replace("DENGE ", ""))):
            return kod
    raise ValueError(f"tanınmayan şirket: {deger} (TELEKOM / ELEKTRONIK / MOBILITE / Ortak)")


class UrunProfili(Profil):
    kod = "urun"
    ad = "Ürünler"
    aciklama = "Ürün kataloğu: cihaz, aksesuar, hizmet; şirkete ait ya da ortak."
    sutunlar = SUTUNLAR
    maliyet_alanlari = ("alis_fiyati", "bayi_fiyati")

    async def dogrula(self, db: AsyncSession, satirlar: list[dict]) -> list[SatirSonucu]:
        sonuclar: list[SatirSonucu] = []
        gorulen: dict[str, int] = {}

        for sira, ham in enumerate(satirlar, start=1):
            r = SatirSonucu(satir_no=sira, ham={k: clean_cell(v) for k, v in ham.items()})

            for alan, kaynak in (("code", "kod"), ("name", "ad")):
                deger = clean_cell(ham.get(kaynak))
                if not deger:
                    r.hatalar.append(f"{kaynak}: boş")
                elif len(deger) > SINIRLAR[alan]:
                    r.hatalar.append(f"{kaynak}: {SINIRLAR[alan]} karakteri aşıyor")
                else:
                    r.veri[alan] = deger
            if r.veri.get("name"):
                r.veri["name_key"] = tr_normkey(r.veri["name"])

            tur = tr_normkey(clean_cell(ham.get("tur")) or "aksesuar")
            if tur in TUR_ESLEME:
                r.veri["type"], r.veri["identity_kind"] = TUR_ESLEME[tur]
                if tur in YEDEK_PARCA_YAZIMLARI:
                    r.veri["yedek_parca"] = True
            else:
                r.hatalar.append(
                    f"tür tanınmadı: {ham.get('tur')} "
                    "(Cihaz / Cihaz (IMEI) / Aksesuar / Yedek parça / Hizmet)"
                )

            try:
                r.veri["sirket"] = _sirket_coz(clean_cell(ham.get("sirket")) or "")
            except ValueError as exc:
                r.hatalar.append(f"şirket: {exc}")

            birim = (clean_cell(ham.get("birim")) or "").upper()
            if birim in OLCU_BIRIMLERI:
                r.veri["birim"] = birim
            elif birim:
                r.uyarilar.append(f"Ölçü birimi tanınmadı ({birim}); ADET kabul edildi")

            for alan, kaynak in (("brand", "marka"), ("supplier_code", "tedarikci_kodu")):
                deger = clean_cell(ham.get(kaynak))
                if not deger or deger == r.veri.get("code"):
                    continue
                if len(deger) > SINIRLAR[alan]:
                    r.hatalar.append(f"{kaynak}: {SINIRLAR[alan]} karakteri aşıyor")
                else:
                    r.veri[alan] = deger
            for alan, kaynak, hane in FIYAT_ALANLARI:
                try:
                    fiyat = _fiyat_coz(ham.get(kaynak), hane)
                except ValueError as exc:
                    r.hatalar.append(f"{kaynak}: {exc}")
                    continue
                if fiyat is not None:
                    r.veri[alan] = fiyat
            para = (clean_cell(ham.get("para_birimi")) or "TRY").upper()
            para = "TRY" if para == "TL" else para
            if para not in PARA_BIRIMLERI:
                r.hatalar.append(f"para birimi tanınmadı: {para} ({' / '.join(PARA_BIRIMLERI)})")
            elif any(alan in r.veri for alan, _k, _h in FIYAT_ALANLARI):
                r.veri["currency"] = para

            notlar = clean_cell(ham.get("notlar"))
            if notlar:
                r.veri["notes"] = notlar

            kod = r.veri.get("code")
            if kod:
                if kod in gorulen:
                    r.hatalar.append(f"Dosya içinde mükerrer ürün kodu (ilk satır: {gorulen[kod]})")
                else:
                    gorulen[kod] = sira
            sonuclar.append(r)

        kodlar = [r.veri["code"] for r in sonuclar if r.gecerli and r.veri.get("code")]
        if kodlar:
            # Eski ya da Logo koduyla gelen satır da mevcut kartla çakışır.
            mevcutlar = await urunler_bul(db, kodlar)
            for r in sonuclar:
                mevcut = mevcutlar.get(r.veri.get("code"))
                if mevcut is not None:
                    r.cakisma = {
                        "tip": "mevcut",
                        "kayit_id": mevcut.id,
                        "aciklama": (
                            f"{mevcut.code} — {mevcut.name} zaten kayıtlı. Güncellenirse ad, "
                            "şirket, birim, marka, not ve dosyadaki fiyatlar yazılır (Tür "
                            "'Yedek parça' ise parça olarak işaretlenir); tür ve kimlik değişmez."
                        ),
                    }
        return sonuclar

    async def yaz(
        self,
        db: AsyncSession,
        satirlar: list[dict],
        *,
        clock: Clock,
        user_id: int | None,
        kararlar: dict[int, str],
    ) -> dict[str, int]:
        sayac = self.bos_sayac()
        yeniler: list[tuple[Product, dict[str, Decimal], str]] = []
        for satir, _karar in self.uygulanacaklar(satirlar, kararlar):
            veri: dict[str, Any] = {k: v for k, v in satir["veri"].items() if v is not None}
            # Parti satırı metin olarak saklanır.
            alis = {a: Decimal(veri.pop(a)) for a in self.maliyet_alanlari if a in veri}
            para = veri.get("currency", "TRY")
            if "list_price" in veri:
                veri["list_price"] = Decimal(veri["list_price"])
            else:
                veri.pop("currency", None)
            if satir.get("cakisma"):
                mevcut = await db.get(Product, satir["cakisma"]["kayit_id"])
                if mevcut is None:
                    continue
                # Tür/kimlik değişmez: cihazların kimlik tipi ürününkine bağlı
                # (uq_products_id_kimlik); değiştirmek mevcut cihazları bozar.
                for alan in ("name", "name_key", "birim", "brand", "supplier_code", "notes"):
                    if alan in veri:
                        setattr(mevcut, alan, veri[alan])
                if "list_price" in veri:
                    mevcut.list_price, mevcut.currency = veri["list_price"], para
                if alis:
                    await self._alis_yaz(db, mevcut.id, alis, para, user_id)
                mevcut.sirket = satir["veri"].get("sirket")
                # "Yedek parça" türüyle güncellenen serisiz ürün parça olarak
                # işaretlenir (2026-11-30: katalogdaki parçalar işaretsiz açılmıştı).
                if str(veri.get("yedek_parca")).lower() == "true" and mevcut.identity_kind == "YOK":
                    mevcut.yedek_parca = True
                mevcut.updated_by = user_id
                sayac["guncellendi"] += 1
                continue
            if "yedek_parca" in veri:  # parti satırı metin olarak saklanır
                veri["yedek_parca"] = str(veri["yedek_parca"]).lower() == "true"
            urun = Product(**veri, created_by=user_id)
            db.add(urun)
            if alis:
                yeniler.append((urun, alis, para))
            sayac["eklendi"] += 1
        await db.flush()
        for urun, alis, para in yeniler:
            db.add(UrunAlisFiyati(product_id=urun.id, currency=para, created_by=user_id, **alis))
        await db.flush()
        sayac["atlandi"] = len(satirlar) - sayac["eklendi"] - sayac["guncellendi"]
        return sayac

    @staticmethod
    async def _alis_yaz(
        db: AsyncSession, urun_id: int, alis: dict[str, Decimal], para: str, user_id: int | None
    ) -> None:
        kayit = await db.get(UrunAlisFiyati, urun_id)
        if kayit is None:
            db.add(UrunAlisFiyati(product_id=urun_id, currency=para, created_by=user_id, **alis))
            return
        if kayit.currency != para:
            # Dosyada olmayan fiyat eski para biriminde kalıp yeni birimle okunmasın.
            kayit.alis_fiyati = kayit.bayi_fiyati = None
        for alan, deger in alis.items():
            setattr(kayit, alan, deger)
        kayit.currency = para
        kayit.updated_by = user_id


PROFIL = UrunProfili()
PROFIL_IZNI = "urun.yaz"
