"""Stok açılışı profili: depo sayım listesinden başlangıç adetleri (2026-11-30).

Şirketlerin depo listeleri (Haberleşme, Güvenlik, Mobilite) bu profille
sisteme girer. Yedek parça servis deposuna `parca_acilis` ile, kiralık envanter
kendi profiliyle girer; bu profil yalnız STOK depolarına yazar.

Kurallar:

- **Hepsi-ya-hiç:** tek hatalı satır varsa hiçbir hareket yazılmaz.
- **Depo dosyadan açılır:** sistemde genel stok deposu açan bir ekran yok;
  "Depo Kodu" bulunamazsa "Depo Adı" ve "Birim" ile depo açılır (birim
  şirketi belirler: HABERLESME → Telekom, GUVENLIK → Elektronik, MOBILITE →
  Mobilite). Var olan servis/kiralama deposu kodu hatadır.
- **Seri numaralı cihaz da adetle girer** (2026-11-30 sahip kararı: depoda
  seri listesi yok). Bu adet "seri okutulmamış" stoktur; cihaz kaydı açıldıkça
  sayımla düşülür (`stock.denge_stogu` iki kaynağı toplar).
- Aynı ürün-depo için ikinci açılış hatadır (belge no "ACILIS").
- **Ürün de dosyadan açılır** (2026-12-01: canlıda katalog yüklenmeden açılış
  denendi, 391 satır "ürün bulunamadı" verdi). "Ürün Kodu" sistemde yoksa
  "Ürün Adı", "Tür" ve "Şirket" ile ürün kartı açılır (ürün profiliyle aynı
  tür/şirket yazımları). Var olan kod olduğu gibi kullanılır, ürün değişmez.
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import Product, StockMovement, Warehouse
from app.models.rbac import BIRIM_KODLARI
from app.services import stock as stok_svc
from app.services.imports.cekirdek import Profil, SatirSonucu, Sutun
from app.services.imports.urun import (
    SINIRLAR,
    TUR_ESLEME,
    YEDEK_PARCA_YAZIMLARI,
    _sirket_coz,
)
from app.services.normalize import clean_cell, tr_normkey

ACILIS_BELGESI = "ACILIS"
_ADETSIZ_TURLER = ("HIZMET", "ABONELIK_PLANI", "SIM_PAKETI")


def _tam_sayi(ham: str) -> int:
    try:
        deger = Decimal(ham.strip().replace(" ", "").replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError("sayı değil") from exc
    if not deger.is_finite() or deger != deger.to_integral_value():
        raise ValueError("tam sayı olmalı")
    if deger <= 0:
        raise ValueError("sıfırdan büyük olmalı")
    return int(deger)


class StokAcilisProfili(Profil):
    kod = "stok_acilis"
    ad = "Stok açılışı (depo sayımı)"
    aciklama = (
        "Depo sayım listesinden başlangıç adetleri. Depo yoksa adı ve birimiyle açılır. "
        "Tek hatalı satır varsa hiçbir satır yazılmaz; ürün-depo çifti için bir kez yüklenir."
    )
    guncelleme_destekli = False
    sutunlar = (
        Sutun("urun_kodu", ("Ürün Kodu", "Urun Kodu", "Kod"), zorunlu=True),
        Sutun("urun_adi", ("Ürün Adı", "Urun Adi", "Tanım"), aciklama="Ürün yoksa zorunlu"),
        Sutun(
            "tur",
            ("Tür", "Tur"),
            aciklama=("Ürün yoksa: Cihaz / Cihaz (IMEI) / Aksesuar / Yedek parça (boşsa Aksesuar)"),
        ),
        Sutun(
            "sirket", ("Şirket", "Sirket"), aciklama="Ürün yoksa: TELEKOM / ELEKTRONIK / MOBILITE"
        ),
        Sutun("marka", ("Marka",), aciklama="Ürün yoksa, isteğe bağlı"),
        Sutun("depo_kodu", ("Depo Kodu", "Depo"), zorunlu=True, aciklama="En çok 20 karakter"),
        Sutun("depo_adi", ("Depo Adı", "Depo Adi"), aciklama="Depo yoksa zorunlu"),
        Sutun(
            "birim",
            ("Birim", "Depo Birimi"),
            aciklama="Depo yoksa zorunlu: " + " / ".join(BIRIM_KODLARI),
        ),
        Sutun("adet", ("Adet", "Miktar"), zorunlu=True, aciklama="Pozitif tam sayı"),
        Sutun("not", ("Not", "Açıklama"), aciklama="En çok 300 karakter"),
    )

    @staticmethod
    def _yeni_urun(
        r: SatirSonucu, ham: dict, kod: str, yeni_urunler: dict[str, int], satir: int
    ) -> None:
        """Sistemde olmayan ürünü satırdaki bilgilerle açılacak diye işaretler."""
        ad = clean_cell(ham.get("urun_adi"))
        if not kod or not ad:
            r.hatalar.append(f"Ürün bulunamadı: {kod or '(kod boş)'} — açmak için Ürün Adı gerekli")
            return
        if len(kod) > SINIRLAR["code"] or len(ad) > SINIRLAR["name"]:
            r.hatalar.append("Ürün kodu ya da adı çok uzun")
            return
        tur = tr_normkey(clean_cell(ham.get("tur")) or "aksesuar")
        if tur not in TUR_ESLEME:
            r.hatalar.append(f"Tür tanınmadı: {ham.get('tur')}")
            return
        try:
            sirket = _sirket_coz(clean_cell(ham.get("sirket")) or "")
        except ValueError as exc:
            r.hatalar.append(f"Şirket: {exc}")
            return
        tip, kimlik = TUR_ESLEME[tur]
        marka = clean_cell(ham.get("marka"))[: SINIRLAR["brand"]] or None
        # Parti satırı düz metin saklanır (`SatirSonucu.sozluk`): iç içe sözlük
        # olmaz, alanlar "yu_" önekiyle düz tutulur.
        r.veri.update(
            yu_ad=ad,
            yu_tip=tip,
            yu_kimlik=kimlik,
            yu_sirket=sirket,
            yu_marka=marka,
            yu_parca=tur in YEDEK_PARCA_YAZIMLARI,
        )
        if kod not in yeni_urunler:
            yeni_urunler[kod] = satir
            r.uyarilar.append(f"Ürün açılacak: {kod} — {ad}")

    async def dogrula(self, db: AsyncSession, satirlar: list[dict]) -> list[SatirSonucu]:
        sonuclar: list[SatirSonucu] = []
        gorulen: dict[tuple[str, str], int] = {}
        yeni_urunler: dict[str, int] = {}
        yeni_depolar: dict[str, tuple[str, str]] = {}
        for i, ham in enumerate(satirlar, start=1):
            r = SatirSonucu(satir_no=i, ham={k: str(v) for k, v in ham.items()})
            kod = clean_cell(ham.get("urun_kodu"))
            urun = await db.scalar(
                select(Product).where(Product.code == kod, Product.is_deleted.is_(False))
            )
            if urun is None:
                self._yeni_urun(r, ham, kod, yeni_urunler, i)
            elif urun.type in _ADETSIZ_TURLER:
                r.hatalar.append(f"{urun.code} stokla izlenen bir ürün değil ({urun.type})")
            elif urun.identity_kind in ("IMEI", "SERI_NO"):
                r.uyarilar.append("Seri numaralı ürün: adet seri okutulmamış stok olarak girer")

            depo_kodu = clean_cell(ham.get("depo_kodu")).upper()
            depo = None
            if not depo_kodu or len(depo_kodu) > 20:
                r.hatalar.append("Depo kodu boş ya da 20 karakterden uzun")
            else:
                depo = await db.scalar(select(Warehouse).where(Warehouse.code == depo_kodu))
                if depo is not None:
                    if depo.servis_deposu or depo.kiralama_deposu:
                        r.hatalar.append(
                            f"{depo.code} servis/kiralama deposu; "
                            "bu profil yalnız stok deposuna yazar"
                        )
                    elif not depo.is_active:
                        r.hatalar.append(f"Depo pasif: {depo.code}")
                else:
                    ad = clean_cell(ham.get("depo_adi"))
                    birim = clean_cell(ham.get("birim")).upper()
                    if not ad or birim not in BIRIM_KODLARI:
                        r.hatalar.append(
                            f"Depo {depo_kodu} yok; açmak için Depo Adı ve Birim "
                            f"({' / '.join(BIRIM_KODLARI)}) gerekli"
                        )
                    elif depo_kodu in yeni_depolar and yeni_depolar[depo_kodu] != (ad, birim):
                        r.hatalar.append(f"Depo {depo_kodu} dosyada farklı ad/birimle geçiyor")
                    else:
                        if depo_kodu not in yeni_depolar:
                            r.uyarilar.append(f"Depo açılacak: {depo_kodu} — {ad} ({birim})")
                        yeni_depolar[depo_kodu] = (ad, birim)
                        r.veri["depo_adi"], r.veri["birim"] = ad, birim
            r.veri["depo_kodu"] = depo_kodu

            try:
                r.veri["adet"] = _tam_sayi(str(ham.get("adet", "")))
            except ValueError as exc:
                r.hatalar.append(f"Adet: {exc}")
            notu = clean_cell(ham.get("not"))
            if len(notu) > 300:
                r.hatalar.append("Not en çok 300 karakter olabilir")
            r.veri["not"] = notu or None

            if kod and depo_kodu:
                if urun is not None:
                    r.veri["product_id"] = urun.id
                r.veri["urun_kodu"] = kod
                anahtar = (kod, depo_kodu)
                if anahtar in gorulen:
                    r.hatalar.append(f"Aynı ürün ve depo {gorulen[anahtar]}. satırda da var")
                else:
                    gorulen[anahtar] = i
                    if depo is not None and await db.scalar(
                        select(func.count()).where(
                            StockMovement.product_id == urun.id,
                            StockMovement.warehouse_id == depo.id,
                            StockMovement.document_no == ACILIS_BELGESI,
                        )
                    ):
                        r.hatalar.append("Bu ürün ve depo için açılış daha önce yüklenmiş")
            sonuclar.append(r)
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
        hatali = [s["satir_no"] for s in satirlar if s.get("hatalar")]
        if hatali:
            raise ValueError(
                "Hatalı satırlar düzeltilmeden açılış yüklenmez: satır "
                + ", ".join(str(n) for n in hatali)
            )
        depolar: dict[str, Warehouse] = {}
        urunler: dict[str, int] = {}
        sayac = self.bos_sayac()
        for s in satirlar:
            veri: dict[str, Any] = s["veri"]
            kod = veri["depo_kodu"]
            depo = depolar.get(kod) or await db.scalar(
                select(Warehouse).where(Warehouse.code == kod)
            )
            if depo is None:
                depo = Warehouse(
                    code=kod,
                    name=veri["depo_adi"],
                    birim=veri["birim"],
                    location_type="MERKEZ_DEPO",
                    servis_deposu=False,
                    kiralama_deposu=False,
                )
                db.add(depo)
                await db.flush()
            depolar[kod] = depo
            product_id = veri.get("product_id")
            if not product_id:
                urun_kodu = veri["urun_kodu"]
                if urun_kodu not in urunler:
                    var = await db.scalar(select(Product).where(Product.code == urun_kodu))
                    if var is None:
                        var = Product(
                            code=urun_kodu,
                            name=veri["yu_ad"],
                            name_key=tr_normkey(veri["yu_ad"]),
                            type=veri["yu_tip"],
                            identity_kind=veri["yu_kimlik"],
                            sirket=veri.get("yu_sirket") or None,
                            brand=veri.get("yu_marka") or None,
                            birim="ADET",
                            yedek_parca=str(veri.get("yu_parca")).lower() == "true",
                            created_by=user_id,
                        )
                        db.add(var)
                        await db.flush()
                    urunler[urun_kodu] = var.id
                product_id = urunler[urun_kodu]
            # Tek stok yazıcısı (E11-01): `services/stock.stok_hareketi`.
            try:
                await stok_svc.stok_hareketi(
                    db,
                    product_id=int(product_id),
                    qty=int(veri["adet"]),
                    reason="GIRIS",
                    warehouse_id=depo.id,
                    document_no=ACILIS_BELGESI,
                    notes=veri.get("not") or "Açılış stoğu (depo sayımı)",
                    user_id=user_id,
                )
            except stok_svc.TransferHatasi as exc:  # hepsi-ya-hiç: uç 409'a çevirir
                raise ValueError(f"Satır {s['satir_no']}: {exc}") from exc
            sayac["eklendi"] += 1
        await db.flush()
        return sayac


# `services/imports/__init__.py` sözleşmesi.
PROFIL = StokAcilisProfili()
PROFIL_IZNI = "cihaz.yaz"
