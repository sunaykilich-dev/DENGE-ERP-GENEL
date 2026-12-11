"""Kiralama açılışı: ürünü kiralama kataloğuna ekler, kiralık envanteri girer (2026-12-02).

Kiralamada kalem seçilebilmesi için ürün o birimin kiralama kataloğunda,
adedi de bir KİRALAMA deposunda olmalı. Sistemde kiralama deposu açan ekran
yok; canlıda kiralama yapılamıyordu ("Katalogdan ürün: Veri yok"). Bu profil
üç işi tek dosyada yapar:

1. **Katalog:** ürün katalogda yoksa "Kiralama Birimi" ve "Kategori" ile
   eklenir; başka birimin kataloğundaysa satır hatadır.
2. **Depo:** "Kiralama Deposu" kodu yoksa ad ve birimle kiralama deposu açılır.
3. **Envanter (isteğe bağlı):** "Seri No" doluysa seri takipli cihaz, "Adet"
   doluysa toplu ürün girişi (`kiralik_envanter.giris`, tek yazıcı). İkisi de
   boşsa yalnız katalog. "Kaynak Depo" verilirse aynı adet o stok deposundan
   düşülür (sahip kararı: Güvenlik listesindeki bariyerler kiralamaya taşınır).

Seri girilen üründe ürün seri takipli değilse (kimlik YOK) seri takipliye
çevrilir: kiralık POC telsizleri seriyle izlenir (2026-12-02 sahip kararı);
stok deposundaki adetleri "seri okutulmamış" olarak kalır (`stock.denge_stogu`).

Hepsi-ya-hiç: tek hatalı satır varsa hiçbir şey yazılmaz. Satır birimin
şirketi adına yazılır: üst çubukta hangi şirket seçili olursa olsun, kullanıcı
o şirkete üyeyse yüklenir (bariyer + telsiz tek dosyada olabilir).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import (
    Device,
    Product,
    RentalAsset,
    RentalCatalogItem,
    StockMovement,
    User,
    Warehouse,
)
from app.models.rbac import BIRIM_KODLARI
from app.services import sirketler
from app.services import stock as stok_svc
from app.services.imports.cekirdek import Profil, SatirSonucu, Sutun
from app.services.imports.urun import _sirket_coz
from app.services.normalize import clean_cell, normalize_seri, tr_normkey

KIRALAMA_BIRIMLERI = tuple(b for b in BIRIM_KODLARI if b not in ("MOBILITE", "ARAC_TAKIP"))
DURUMLAR = ("HAZIR", "KONTROLDE", "HAZIR_DEGIL")


def _adet(ham: str) -> int | None:
    if not ham.strip():
        return None
    try:
        d = Decimal(ham.strip().replace(" ", "").replace(",", "."))
    except InvalidOperation as exc:
        raise ValueError("sayı değil") from exc
    if not d.is_finite() or d != d.to_integral_value() or d <= 0:
        raise ValueError("sıfırdan büyük tam sayı olmalı")
    return int(d)


class KiralamaAktarimProfili(Profil):
    kod = "kiralama_aktarim"
    ad = "Kiralama kataloğu ve envanter açılışı"
    aciklama = (
        "Ürünü kiralama kataloğuna ekler, kiralama deposunu açar, kiralık envanteri girer "
        "(seri ya da adet); kaynak stok deposu verilirse adet oradan düşülür."
    )
    guncelleme_destekli = False
    sutunlar = (
        Sutun("urun_kodu", ("Ürün Kodu", "Urun Kodu"), zorunlu=True),
        Sutun("urun_adi", ("Ürün Adı", "Urun Adi"), aciklama="Ürün yoksa zorunlu (açılır)"),
        Sutun("sirket", ("Şirket", "Sirket"), aciklama="Ürün yoksa: TELEKOM / ELEKTRONIK"),
        Sutun(
            "birim",
            ("Kiralama Birimi", "Birim"),
            zorunlu=True,
            aciklama=" / ".join(KIRALAMA_BIRIMLERI),
        ),
        Sutun("kategori", ("Kategori",), aciklama="Katalogda gruplama (ör. Telsiz, Batarya)"),
        Sutun("depo_kodu", ("Kiralama Deposu", "Kiralama Deposu Kodu", "Depo Kodu")),
        Sutun("depo_adi", ("Kiralama Deposu Adı", "Depo Adı"), aciklama="Depo yoksa zorunlu"),
        Sutun("seri_no", ("Seri No", "Seri")),
        Sutun("adet", ("Adet", "Miktar")),
        Sutun("durum", ("Durum",), aciklama="HAZIR (boşsa) / KONTROLDE / HAZIR_DEGIL"),
        Sutun("kaynak_depo", ("Kaynak Depo", "Kaynak Stok Deposu")),
        Sutun("not", ("Not", "Açıklama")),
    )

    async def dogrula(self, db: AsyncSession, satirlar: list[dict]) -> list[SatirSonucu]:
        sonuclar: list[SatirSonucu] = []
        katalog_birimi: dict[int, str] = {}
        yeni_depolar: dict[str, tuple[str, str]] = {}
        gorulen_seri: dict[tuple[int, str], int] = {}
        kaynak_toplam: dict[tuple[int, int], int] = {}
        uyarilan_depolar: set[str] = set()
        yeni_urunler: dict[str, tuple[str, str | None]] = {}
        for i, ham in enumerate(satirlar, start=1):
            r = SatirSonucu(satir_no=i, ham={k: str(v) for k, v in ham.items()})
            kod = clean_cell(ham.get("urun_kodu"))
            urun = await db.scalar(
                select(Product).where(Product.code == kod, Product.is_deleted.is_(False))
            )
            birim = clean_cell(ham.get("birim")).upper()
            if birim not in KIRALAMA_BIRIMLERI:
                r.hatalar.append(f"Kiralama birimi tanınmadı: {birim or '(boş)'}")
            if urun is None:
                # Ürün yoksa satırdaki adla açılır (seri varsa seri takipli cihaz).
                ad = clean_cell(ham.get("urun_adi"))
                try:
                    sirket = _sirket_coz(clean_cell(ham.get("sirket")) or "")
                except ValueError as exc:
                    r.hatalar.append(f"Şirket: {exc}")
                    sirket = None
                if not kod or not ad or len(kod) > 50 or len(ad) > 200:
                    r.hatalar.append(f"Ürün bulunamadı: {kod} — açmak için Ürün Adı gerekli")
                    sonuclar.append(r)
                    continue
                if kod not in yeni_urunler:
                    yeni_urunler[kod] = (ad, sirket)
                    r.uyarilar.append(f"Ürün açılacak: {kod} — {ad}")
                r.veri.update(urun_kodu=kod, yu_ad=ad, yu_sirket=sirket, birim=birim)
                urun = None
            uid = urun.id if urun is not None else kod
            if urun is not None:
                if urun.identity_kind == "IMEI" or urun.type in ("HIZMET", "ABONELIK_PLANI"):
                    r.hatalar.append(f"{urun.code} kiralık envanterde tutulamaz ({urun.type})")
                r.veri.update(product_id=urun.id, birim=birim)
                # Katalog: yoksa eklenecek; başka birimdeyse hata.
                profil = await db.scalar(
                    select(RentalCatalogItem).where(RentalCatalogItem.product_id == urun.id)
                )
                if profil is not None and profil.birim != birim:
                    r.hatalar.append(f"{urun.code} {profil.birim} biriminin kiralama kataloğunda")
            if katalog_birimi.setdefault(uid, birim) != birim:
                r.hatalar.append(f"{kod} dosyada iki farklı birimle geçiyor")
            r.veri["kategori"] = clean_cell(ham.get("kategori"))[:40] or None

            seri = clean_cell(ham.get("seri_no"))
            try:
                adet = _adet(str(ham.get("adet") or ""))
            except ValueError as exc:
                r.hatalar.append(f"Adet: {exc}")
                adet = None
            envanter = bool(seri) or adet is not None
            r.veri["seri_no"], r.veri["adet"] = seri or None, adet
            if seri and adet not in (None, 1):
                r.hatalar.append("Seri girilen satırda adet 1'dir")
            if (
                adet is not None
                and not seri
                and urun is not None
                and urun.identity_kind == "SERI_NO"
            ):
                # Listede seri yok (ör. bariyer): kayıtlı cihazı/kiralık serisi olmayan ürün
                # adetli (toplu) ürüne çevrilir; seri kaydı olanda çevrilemez.
                seri_kaydi = await db.scalar(
                    select(func.count()).select_from(Device).where(Device.product_id == urun.id)
                ) or await db.scalar(select(func.count()).where(RentalAsset.product_id == urun.id))
                if seri_kaydi:
                    r.hatalar.append(
                        f"{urun.code} seri takipli ve seri kaydı var; adetle değil seriyle girin"
                    )
                else:
                    r.veri["topluya_cevir"] = True
                    r.uyarilar.append(f"{urun.code} adetli (toplu) ürüne çevrilecek")
            if seri:
                anahtar = normalize_seri(seri)
                if not anahtar:
                    r.hatalar.append(f"Geçersiz seri: {seri}")
                elif (uid, anahtar) in gorulen_seri:
                    r.hatalar.append(f"Seri {gorulen_seri[(uid, anahtar)]}. satırda da var")
                else:
                    gorulen_seri[(uid, anahtar)] = i
                    if urun is not None and await db.scalar(
                        select(func.count()).where(
                            RentalAsset.product_id == urun.id, RentalAsset.serial_key == anahtar
                        )
                    ):
                        r.hatalar.append(f"'{seri}' zaten kiralık envanterde")
                if urun is not None and urun.identity_kind == "YOK":
                    r.uyarilar.append(f"{urun.code} seri takipli ürüne çevrilecek")

            durum = (clean_cell(ham.get("durum")) or "HAZIR").upper()
            if durum not in DURUMLAR:
                r.hatalar.append(f"Durum: {durum} ({' / '.join(DURUMLAR)})")
            r.veri["durum"] = durum

            depo_kodu = clean_cell(ham.get("depo_kodu")).upper()
            if envanter:
                if not depo_kodu or len(depo_kodu) > 20:
                    r.hatalar.append("Envanter girişi için Kiralama Deposu kodu gerekli")
                else:
                    depo = await db.scalar(select(Warehouse).where(Warehouse.code == depo_kodu))
                    if depo is not None:
                        if not depo.kiralama_deposu or not depo.is_active:
                            r.hatalar.append(f"{depo.code} aktif bir kiralama deposu değil")
                        elif depo.birim not in (None, birim):
                            r.hatalar.append(f"{depo.code} {depo.birim} biriminin deposu")
                    else:
                        ad = clean_cell(ham.get("depo_adi"))
                        # 2026-12-11: birimin kiralama deposu varken dosyadaki farklı
                        # kod ikinci bir depo açmasın (KIR-HAB / KRL-HAB ikiliği).
                        mevcut = await db.scalar(
                            select(Warehouse.code)
                            .where(
                                Warehouse.kiralama_deposu.is_(True),
                                Warehouse.is_active.is_(True),
                                Warehouse.ikinci_el.is_(False),
                                Warehouse.birim == birim,
                            )
                            .order_by(Warehouse.id)
                            .limit(1)
                        )
                        if mevcut is not None:
                            r.hatalar.append(
                                f"Kiralama deposu {depo_kodu} yok; bu birimin deposu {mevcut}. "
                                f"Dosyada {mevcut} yazın"
                            )
                        elif not ad:
                            r.hatalar.append(f"Kiralama deposu {depo_kodu} yok; Depo Adı gerekli")
                        elif yeni_depolar.setdefault(depo_kodu, (ad, birim)) != (ad, birim):
                            r.hatalar.append(f"Depo {depo_kodu} dosyada farklı ad/birimle")
                        else:
                            r.veri["depo_adi"] = ad
                            if depo_kodu not in uyarilan_depolar:
                                uyarilan_depolar.add(depo_kodu)
                                r.uyarilar.append(f"Kiralama deposu açılacak: {depo_kodu} — {ad}")
                r.veri["depo_kodu"] = depo_kodu

            kaynak_kodu = clean_cell(ham.get("kaynak_depo")).upper()
            if kaynak_kodu:
                kaynak = await db.scalar(select(Warehouse).where(Warehouse.code == kaynak_kodu))
                if kaynak is None or kaynak.servis_deposu or kaynak.kiralama_deposu:
                    r.hatalar.append(f"Kaynak stok deposu bulunamadı: {kaynak_kodu}")
                elif not envanter:
                    r.hatalar.append("Kaynak depo verilen satırda adet ya da seri gerekli")
                elif urun is None:
                    r.hatalar.append("Yeni açılan ürün kaynak depodan düşülemez")
                else:
                    miktar = 1 if seri else (adet or 0)
                    anahtar = (urun.id, kaynak.id)
                    kaynak_toplam[anahtar] = kaynak_toplam.get(anahtar, 0) + miktar
                    elde = await db.scalar(
                        select(func.coalesce(func.sum(StockMovement.qty), 0)).where(
                            StockMovement.product_id == urun.id,
                            StockMovement.warehouse_id == kaynak.id,
                        )
                    )
                    if kaynak_toplam[anahtar] > (elde or 0):
                        r.hatalar.append(
                            f"{kaynak.code} deposunda yeterli adet yok ({elde} var, "
                            f"{kaynak_toplam[anahtar]} isteniyor)"
                        )
                    r.veri["kaynak_depo_id"] = kaynak.id
            notu = clean_cell(ham.get("not"))
            r.veri["not"] = notu[:300] or None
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
        from app.services.teknik_servis import kiralik_envanter as env
        from app.services.teknik_servis.kiralik_envanter import KiralamaHatasi

        hatali = [s["satir_no"] for s in satirlar if s.get("hatalar")]
        if hatali:
            raise ValueError(
                "Hatalı satırlar düzeltilmeden yüklenmez: satır " + ", ".join(map(str, hatali))
            )
        user = await db.get(User, user_id) if user_id is not None else None
        if user is None:
            raise ValueError("Kiralama açılışı kullanıcı adına yüklenir; kullanıcı bulunamadı.")
        depolar: dict[str, Warehouse] = {}
        acilan: dict[str, int] = {}
        katalog = 0
        sayac = self.bos_sayac()
        # Her satır birimin ŞİRKETİ adına yazılır (2026-12-02: yönetici varsayılan
        # Mobilite seçiliyken yükleyince "bu birimde katalog yetkiniz yok" aldı).
        # Kullanıcı o şirkete üye değilse açık mesajla durur; sonunda oturumun
        # şirketi geri bağlanır.
        birim_sirketi = {b: k.kod for k in await sirketler.katalog(db) for b in k.birimler}
        onceki_sirket = sirketler.aktif_sirket(user)
        try:
            for s in satirlar:
                v: dict[str, Any] = s["veri"]
                hedef = birim_sirketi.get(v["birim"])
                if hedef and sirketler.aktif_sirket(user) != hedef:
                    if await sirketler.oturuma_bagla(db, user, hedef) != hedef:
                        raise ValueError(
                            f"Satır {s['satir_no']}: {v['birim']} birimi {hedef} şirketine ait; "
                            "bu şirkete üyeliğiniz olmadığı için yüklenemez"
                        )
                if v.get("product_id"):
                    pid = int(v["product_id"])
                else:
                    kod_ = v["urun_kodu"]
                    if kod_ not in acilan:
                        urun_ = await db.scalar(select(Product).where(Product.code == kod_))
                        if urun_ is None:
                            serili = bool(v.get("seri_no"))
                            urun_ = Product(
                                code=kod_,
                                name=v["yu_ad"],
                                name_key=tr_normkey(v["yu_ad"]),
                                type="CIHAZ_SERILI" if serili else "AKSESUAR",
                                identity_kind="SERI_NO" if serili else "YOK",
                                sirket=v.get("yu_sirket") or None,
                                birim="ADET",
                                created_by=user.id,
                            )
                            db.add(urun_)
                            await db.flush()
                        acilan[kod_] = urun_.id
                    pid = acilan[kod_]
                if await env.katalog_profili(db, pid) is None:
                    await env.katalog_ekle(
                        db, user, product_id=pid, birim=v["birim"], kategori=v.get("kategori")
                    )
                    katalog += 1
                seri, adet = v.get("seri_no"), v.get("adet")
                if not seri and not adet:
                    continue
                kod = v["depo_kodu"]
                depo = depolar.get(kod) or await db.scalar(
                    select(Warehouse).where(Warehouse.code == kod)
                )
                if depo is None:
                    depo = Warehouse(
                        code=kod,
                        name=v["depo_adi"],
                        birim=v["birim"],
                        location_type="MERKEZ_DEPO",
                        kiralama_deposu=True,
                        servis_deposu=False,
                    )
                    db.add(depo)
                    await db.flush()
                depolar[kod] = depo
                urun = await db.get(Product, pid)
                if seri and urun.identity_kind == "YOK":
                    urun.identity_kind, urun.type = "SERI_NO", "CIHAZ_SERILI"
                    urun.updated_by = user.id
                    await db.flush()
                elif not seri and urun.identity_kind == "SERI_NO" and v.get("topluya_cevir"):
                    urun.identity_kind = "YOK"
                    urun.updated_by = user.id
                    await db.flush()
                await env.giris(
                    db,
                    user,
                    clock,
                    product_id=pid,
                    depo_id=depo.id,
                    durum=v.get("durum") or "HAZIR",
                    seriler=[seri] if seri else None,
                    adet=None if seri else int(adet),
                    note=v.get("not"),
                )
                if v.get("kaynak_depo_id"):
                    await stok_svc.stok_hareketi(
                        db,
                        product_id=pid,
                        qty=-(1 if seri else int(adet)),
                        reason="TRANSFER",
                        warehouse_id=int(v["kaynak_depo_id"]),
                        document_no="KIRALAMA-AKTARIM",
                        notes=f"Kiralama deposuna aktarıldı ({kod})",
                        user_id=user.id,
                    )
                sayac["eklendi"] += 1
        except (KiralamaHatasi, stok_svc.TransferHatasi) as exc:
            raise ValueError(f"Satır {s['satir_no']}: {exc}") from exc
        finally:
            await sirketler.oturuma_bagla(db, user, onceki_sirket)
        sayac["guncellendi"] = katalog  # katalog profili açılan ürün sayısı
        await db.flush()
        return sayac


PROFIL = KiralamaAktarimProfili()
PROFIL_IZNI = "kiralama.envanter"
