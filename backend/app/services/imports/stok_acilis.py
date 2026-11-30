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
from app.services.normalize import clean_cell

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

    async def dogrula(self, db: AsyncSession, satirlar: list[dict]) -> list[SatirSonucu]:
        sonuclar: list[SatirSonucu] = []
        gorulen: dict[tuple[int, str], int] = {}
        yeni_depolar: dict[str, tuple[str, str]] = {}
        for i, ham in enumerate(satirlar, start=1):
            r = SatirSonucu(satir_no=i, ham={k: str(v) for k, v in ham.items()})
            kod = clean_cell(ham.get("urun_kodu"))
            urun = await db.scalar(
                select(Product).where(Product.code == kod, Product.is_deleted.is_(False))
            )
            if urun is None:
                r.hatalar.append(f"Ürün bulunamadı: {kod}")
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

            if urun is not None and depo_kodu:
                r.veri["product_id"] = urun.id
                anahtar = (urun.id, depo_kodu)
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
            # Tek stok yazıcısı (E11-01): `services/stock.stok_hareketi`.
            try:
                await stok_svc.stok_hareketi(
                    db,
                    product_id=int(veri["product_id"]),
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
