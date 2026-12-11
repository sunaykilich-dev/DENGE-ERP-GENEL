"""Atölye teklif aşaması (2026-12-11, "DENGE ERP GELİŞTİRME" belgesi).

Akış:
1. Usta teşhiste onarım için **gerekli parçaları** girer (stok hareketi değil).
2. Operasyon uzmanı atölye listesinde aynı müşterinin cihazlarını toplu seçer,
   "Teklif oluştur" der: birimli servis teklifi TASLAK açılır; her cihazın
   işçilik kalemi + gerekli parçaları seri no / proje ile kalem olur, tutarlar
   0 gelir (elle girilir). Atölye ve ana depo stoğu yetmeyen parça uyarılır.
3. Teklif mevcut teklif akışından geçer (iç onay, PDF/proforma, e-posta ile
   müşteri linki: onay / red).
4. Karar atölyeye yansır: KABUL → kayıtlar "Onaylandı (Teklif)"; usta onarıma
   başlar. RED → kayıtlar "Reddedildi" ve Onarılmadan iade'ye geçer.
5. Kabul edilen teklifteki adede kadar parça talebi amir onayı istemez
   (`parca.talep_ac`); fazlası birim şefi onayına düşer.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import (
    AtolyeGerekliParca,
    Product,
    Quote,
    QuoteLine,
    QuoteVersion,
    ServiceOrder,
    ServicePartRequest,
    StockMovement,
    User,
    Warehouse,
    WorkshopRecord,
)
from app.models.servis_ekipman import ServiceEquipment
from app.services import audit
from app.services.teknik_servis import gecmis
from app.services.teknik_servis import uyarilar as ts_uyarilar
from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi
from app.services.uyarilar import Uyari

GEREKLI_PARCA_UST_SINIR = 50
TEKLIF_CIHAZ_UST_SINIR = 200
# Gerekli parça yalnız açık kayıtta (teslim/iptal sonrası kilitli) düzenlenir.
_KILITLI = ("TESLIM_EDILDI", "KARGOYA_VERILDI", "IPTAL")
# Teklife alınabilecek durumlar: teşhisi biten, karar bekleyen cihaz.
TEKLIFE_UYGUN = ("TESHISTE", "ONAY_BEKLIYOR")
_AKTIF_TEKLIF = ("TASLAK", "ONAY_BEKLIYOR", "ONAYLANDI", "GONDERILDI", "GORUNTULENDI", "KABUL")


class AtolyeTeklifHatasi(ServisHatasi):
    """İş kuralı ihlali → 409."""


@dataclass
class GerekliSatir:
    product_id: int
    adet: int
    notes: str | None = None


# --- Gerekli parçalar -------------------------------------------------------------------------


async def gerekli_parcalar(db: AsyncSession, kayit_ids: list[int]) -> dict[int, list[dict]]:
    """Kayıt id → [{product_id, kod, ad, adet, notes}] (sıra: ekleme)."""
    if not kayit_ids:
        return {}
    satirlar = (
        await db.execute(
            select(AtolyeGerekliParca, Product.code, Product.name)
            .join(Product, Product.id == AtolyeGerekliParca.product_id)
            .where(AtolyeGerekliParca.workshop_record_id.in_(kayit_ids))
            .order_by(AtolyeGerekliParca.id)
        )
    ).all()
    sonuc: dict[int, list[dict]] = {k: [] for k in kayit_ids}
    for g, kod, ad in satirlar:
        sonuc[g.workshop_record_id].append(
            {"product_id": g.product_id, "kod": kod, "ad": ad, "adet": g.adet, "notes": g.notes}
        )
    return sonuc


async def gerekli_parcalari_yaz(
    db: AsyncSession,
    kayit: WorkshopRecord,
    so: ServiceOrder,
    satirlar: list[GerekliSatir],
    *,
    user: User,
    clock: Clock,
) -> list[dict]:
    """Listeyi tümüyle değiştirir (aynı parça tek satırda toplanır)."""
    if kayit.status in _KILITLI:
        raise AtolyeTeklifHatasi(
            "Teslim edilmiş ya da iptal edilmiş kayıtta parça listesi değişmez"
        )
    if len(satirlar) > GEREKLI_PARCA_UST_SINIR:
        raise ServisGirdiHatasi(f"En çok {GEREKLI_PARCA_UST_SINIR} parça girilir")
    toplam: dict[int, GerekliSatir] = {}
    for s in satirlar:
        if s.adet <= 0 or s.adet > 10_000:
            raise ServisGirdiHatasi("Adet 1 ile 10000 arasında olmalı")
        if s.product_id in toplam:
            toplam[s.product_id].adet += s.adet
        else:
            toplam[s.product_id] = GerekliSatir(
                s.product_id, s.adet, (s.notes or "").strip() or None
            )
    if toplam:
        urunler = {
            u.id: u
            for u in (await db.scalars(select(Product).where(Product.id.in_(list(toplam))))).all()
        }
        for pid in toplam:
            u = urunler.get(pid)
            if u is None or u.is_deleted:
                raise ServisGirdiHatasi(f"Parça bulunamadı: {pid}")
            if not u.yedek_parca:
                raise ServisGirdiHatasi(f"{u.code} yedek parça olarak tanımlı değil")
    eski = (
        await db.scalars(
            select(AtolyeGerekliParca).where(AtolyeGerekliParca.workshop_record_id == kayit.id)
        )
    ).all()
    eski_ozet = {g.product_id: g.adet for g in eski}
    for g in eski:
        await db.delete(g)
    await db.flush()
    for s in toplam.values():
        db.add(
            AtolyeGerekliParca(
                workshop_record_id=kayit.id,
                product_id=s.product_id,
                adet=s.adet,
                notes=s.notes[:300] if s.notes else None,
                created_by=user.id,
                updated_by=user.id,
            )
        )
    await db.flush()
    yeni_ozet = {s.product_id: s.adet for s in toplam.values()}
    if eski_ozet != yeni_ozet:
        await audit.log(
            db,
            "atolye_gerekli_parcalar",
            "guncelle",
            entity_id=kayit.id,
            old_value={"parcalar": eski_ozet},
            new_value={"parcalar": yeni_ozet},
            user_id=user.id,
        )
        await gecmis.olay_yaz(
            db,
            so,
            "PARCA",
            f"Atölye: gerekli parçalar güncellendi ({len(yeni_ozet)} kalem)",
            user=user,
            clock=clock,
            veri={"alt_tur": "ATOLYE_GEREKLI_PARCA"},
        )
    return (await gerekli_parcalar(db, [kayit.id]))[kayit.id]


# --- Stok (atölye + ana depo) ------------------------------------------------------------------


async def stok_durumu(
    db: AsyncSession, birim: str, ihtiyac: dict[int, int], ana_depo_kosulu: Any = None
) -> dict[int, dict[str, int]]:
    """Parça → {atolye, ana} adet. Atölye = birimin araç dışı servis depoları,
    ana = servis/kiralama olmayan aktif depolar (şirket kapsamı çağırandan)."""
    from app.services.teknik_servis import parca as parca_svc

    if not ihtiyac:
        return {}
    pids = list(ihtiyac)
    atolye = dict(
        (
            await db.execute(
                select(StockMovement.product_id, func.coalesce(func.sum(StockMovement.qty), 0))
                .join(Warehouse, Warehouse.id == StockMovement.warehouse_id)
                .where(
                    StockMovement.product_id.in_(pids),
                    Warehouse.servis_deposu.is_(True),
                    Warehouse.is_active.is_(True),
                    Warehouse.location_type != "TEKNISYEN",
                    Warehouse.birim == birim,
                )
                .group_by(StockMovement.product_id)
            )
        ).all()
    )
    kosul = parca_svc.ana_depo_kosulu()
    if ana_depo_kosulu is not None:
        kosul = and_(kosul, ana_depo_kosulu)
    ana = dict(
        (
            await db.execute(
                select(StockMovement.product_id, func.coalesce(func.sum(StockMovement.qty), 0))
                .join(Warehouse, Warehouse.id == StockMovement.warehouse_id)
                .where(StockMovement.product_id.in_(pids), kosul)
                .group_by(StockMovement.product_id)
            )
        ).all()
    )
    return {
        p: {"atolye": max(int(atolye.get(p, 0)), 0), "ana": max(int(ana.get(p, 0)), 0)}
        for p in pids
    }


# --- Toplu teklif -----------------------------------------------------------------------------


async def teklif_olustur(
    db: AsyncSession,
    user: User,
    so_ids: list[int],
    *,
    clock: Clock,
    kapsamli_kayit: Any,
    ana_depo_kosulu: Any = None,
) -> tuple[Quote, list[str]]:
    """Seçilen atölye kayıtlarından TASLAK birimli servis teklifi.

    `kapsamli_kayit(so_id)` → (so, kayit); kapsam dışı 404'ü çağıran üretir.
    Kural: tek müşteri, tek birim, teşhisi bitmiş (TESHISTE/ONAY_BEKLIYOR) ve
    aktif bir teklife bağlı olmayan cihaz. Dönen: (teklif, uyarılar).
    """
    from app.services import quotes as teklif_svc

    benzersiz = list(dict.fromkeys(so_ids))
    if not benzersiz:
        raise ServisGirdiHatasi("En az bir cihaz seçin")
    if len(benzersiz) > TEKLIF_CIHAZ_UST_SINIR:
        raise ServisGirdiHatasi(f"Tek teklifte en çok {TEKLIF_CIHAZ_UST_SINIR} cihaz olur")
    ciftler = [await kapsamli_kayit(so_id) for so_id in benzersiz]
    musteriler = {so.customer_id for so, _ in ciftler}
    birimler = {so.birim for so, _ in ciftler}
    if len(musteriler) != 1:
        raise AtolyeTeklifHatasi("Tek teklifte yalnız aynı müşterinin cihazları seçilir")
    if len(birimler) != 1:
        raise AtolyeTeklifHatasi("Tek teklifte yalnız aynı birimin cihazları seçilir")
    for _so, k in ciftler:
        if k.status not in TEKLIFE_UYGUN:
            raise AtolyeTeklifHatasi(
                f"{k.atolye_no}: yalnız teşhiste ya da onay bekleyen cihaz teklife alınır"
            )
        if k.fault_reason_id is None or k.is_repairable is None:
            raise AtolyeTeklifHatasi(f"{k.atolye_no}: teşhis tamamlanmadı")
        if k.is_repairable is False:
            raise AtolyeTeklifHatasi(f"{k.atolye_no}: onarılamaz işaretli cihaz teklife alınmaz")
    bagli = (
        await db.execute(
            select(QuoteLine.service_order_id, Quote.quote_no)
            .join(Quote, Quote.current_version_id == QuoteLine.version_id)
            .where(
                QuoteLine.service_order_id.in_(benzersiz),
                Quote.status.in_(_AKTIF_TEKLIF),
                Quote.is_deleted.is_(False),
            )
            .distinct()
        )
    ).all()
    if bagli:
        no = {so.id: k.atolye_no for so, k in ciftler}
        ilk = bagli[0]
        raise AtolyeTeklifHatasi(
            f"{no.get(ilk[0], ilk[0])} zaten {ilk[1]} teklifinde; önce o teklifi iptal edin"
        )

    so0, _ = ciftler[0]
    gerekli = await gerekli_parcalar(db, [k.id for _, k in ciftler])
    ekipmanlar = {
        e.id: e
        for e in (
            await db.scalars(
                select(ServiceEquipment).where(
                    ServiceEquipment.id.in_([k.equipment_id for _, k in ciftler])
                )
            )
        ).all()
    }
    # Fiyatlar (2026-12-11 K8): parça = ürün liste fiyatı (TL ise), işçilik =
    # cihaz tipine göre ayar tablosu. Bulunamayan 0 gelir; 0 kalemle teklif
    # onaya gönderilemez (quotes._sifir_fiyat_dogrula).
    from app.services import settings as ayar_svc

    iscilik_tablosu = await ayar_svc.get(db, "atolye_iscilik_ucretleri") or {}
    parca_idleri = {g["product_id"] for satirlar in gerekli.values() for g in satirlar}
    parca_fiyati: dict[int, Decimal] = {
        p.id: Decimal(str(p.list_price))
        for p in (
            await db.scalars(select(Product).where(Product.id.in_(list(parca_idleri))))
        ).all()
        if p.list_price is not None and (p.currency or "TRY") == "TRY"
    }
    kalemler: list[dict[str, Any]] = []
    ihtiyac: dict[int, int] = {}
    for so, k in ciftler:
        e = ekipmanlar.get(k.equipment_id)
        cihaz = " ".join(x for x in (e.brand if e else None, e.model if e else None) if x)
        seri = e.serial_no if e and e.serial_no else "seri yok"
        etiket = f"{k.atolye_no} · {cihaz or 'Cihaz'} · Seri: {seri}"
        if k.project_name:
            etiket += f" · Proje: {k.project_name}"
        iscilik = iscilik_tablosu.get(e.equipment_type if e else "", iscilik_tablosu.get("DIGER"))
        kalemler.append(
            {
                "item_type": "ISCILIK",
                "product_id": None,
                "description": f"Bakım onarım işçilik — {etiket}"[:500],
                "qty": Decimal("1"),
                "unit_price": Decimal(str(iscilik or 0)),
                "discount_pct": Decimal("0"),
                "vat_rate": Decimal("0.20"),
                "service_order_id": so.id,
            }
        )
        for g in gerekli.get(k.id, []):
            ihtiyac[g["product_id"]] = ihtiyac.get(g["product_id"], 0) + g["adet"]
            kalemler.append(
                {
                    "item_type": "URUN",
                    "product_id": g["product_id"],
                    "description": f"{g['kod']} — {g['ad']} — {etiket}"[:500],
                    "qty": Decimal(g["adet"]),
                    "unit_price": parca_fiyati.get(g["product_id"], Decimal("0")),
                    "discount_pct": Decimal("0"),
                    "vat_rate": Decimal("0.20"),
                    "service_order_id": so.id,
                }
            )

    baslik = teklif_svc.BaslikGirdisi(
        customer_id=so0.customer_id,
        birim=so0.birim,
        contact_id=so0.contact_id,
        address_id=so0.address_id,
    )
    await teklif_svc.baslik_dogrula(db, user, baslik, clock)
    sira = (await db.scalar(select(Quote.id).order_by(Quote.id.desc()).limit(1)) or 0) + 1
    teklif = Quote(
        quote_no=f"TKF{clock.now():%Y}-{sira:05d}",
        customer_id=so0.customer_id,
        owner_id=user.id,
        title=f"Atölye onarım teklifi ({len(ciftler)} cihaz)",
        created_by=user.id,
        birim=baslik.birim,
        contact_id=baslik.contact_id,
        address_id=baslik.address_id,
    )
    db.add(teklif)
    await db.flush()
    versiyon = await teklif_svc.yeni_versiyon(db, teklif, clock=clock)
    await teklif_svc.kalemleri_yaz(db, user, versiyon, kalemler, teklif=teklif)
    await teklif_svc.versiyon_hesapla(db, versiyon)

    uyarilar: list[str] = []
    stok = await stok_durumu(db, so0.birim, ihtiyac, ana_depo_kosulu)
    adlar = {
        p.id: p.code
        for p in (await db.scalars(select(Product).where(Product.id.in_(list(ihtiyac))))).all()
    }
    for pid, adet in ihtiyac.items():
        s = stok.get(pid, {"atolye": 0, "ana": 0})
        if s["atolye"] + s["ana"] < adet:
            uyarilar.append(
                f"{adlar.get(pid, pid)}: {adet} adet gerekli; atölye deposunda {s['atolye']}, "
                f"ana depoda {s['ana']} var — satın alma gerekebilir"
            )
    if not ihtiyac:
        uyarilar.append("Seçilen cihazlarda gerekli parça girilmemiş; yalnız işçilik kalemi açıldı")
    fiyatsiz = sum(1 for k in kalemler if k["unit_price"] <= 0)
    if fiyatsiz:
        uyarilar.append(
            f"{fiyatsiz} kalemin fiyatı bulunamadı (0 TL); onaya göndermeden önce fiyat girin"
        )

    for so, _k in ciftler:
        await gecmis.olay_yaz(
            db,
            so,
            "TEKLIF",
            f"Atölye: {teklif.quote_no} teklifine alındı",
            user=user,
            clock=clock,
            veri={"quote_id": teklif.id},
        )
    await audit.log(
        db,
        "quotes",
        "atolye_toplu_teklif",
        entity_id=teklif.id,
        new_value={"no": teklif.quote_no, "servis_isleri": benzersiz, "kalem": len(kalemler)},
        user_id=user.id,
    )
    return teklif, uyarilar


# --- Karar → atölye ---------------------------------------------------------------------------


async def teklif_isleri(db: AsyncSession, t: Quote) -> list[int]:
    """Teklifin bağlı servis işleri: başlıktaki + güncel sürüm kalemlerindeki."""
    ids: set[int] = set()
    if t.service_order_id is not None:
        ids.add(t.service_order_id)
    if t.current_version_id is not None:
        ids.update(
            x
            for x in (
                await db.scalars(
                    select(QuoteLine.service_order_id).where(
                        QuoteLine.version_id == t.current_version_id,
                        QuoteLine.service_order_id.is_not(None),
                    )
                )
            ).all()
            if x is not None
        )
    return sorted(ids)


async def karari_isle(
    db: AsyncSession, t: Quote, *, kabul: bool, user: User | None, clock: Clock
) -> list[str]:
    """Teklif kararını bağlı atölye kayıtlarına yansıtır (aynı transaction).

    Yalnız karar bekleyen (TESHISTE/ONAY_BEKLIYOR) kayıtlar değişir; onarıma
    geçmiş, teslim edilmiş kayıtlara dokunulmaz. Müşteri linkinden gelen
    kararda (user None) durum geçişi teklif sahibi adına yazılır.
    """
    from app.services.teknik_servis import atolye

    ids = await teklif_isleri(db, t)
    if not ids:
        return []
    kayitlar = (
        await db.scalars(
            select(WorkshopRecord).where(
                WorkshopRecord.service_order_id.in_(ids),
                WorkshopRecord.is_deleted.is_(False),
                WorkshopRecord.status.in_(TEKLIFE_UYGUN),
            )
        )
    ).all()
    if not kayitlar:
        return []
    aktor = user
    if aktor is None and t.owner_id is not None:
        aktor = await db.get(User, t.owner_id)
    # Kısmi kabul (K6): teklif kabul edilse de reddedilen cihazlar iadeye gider.
    v = await db.get(QuoteVersion, t.current_version_id) if t.current_version_id else None
    reddedilen = set(v.reddedilen_isler or ()) if v is not None and kabul else set()
    simdi = clock.now()
    uyarilar: list[str] = []
    onaylanan = reddedilen_sayi = 0
    for k in kayitlar:
        so = await db.get(ServiceOrder, k.service_order_id)
        bu_kabul = kabul and k.service_order_id not in reddedilen
        onaylanan += bu_kabul
        reddedilen_sayi += not bu_kabul
        k.approval_decision = "ONAYLANDI" if bu_kabul else "REDDEDILDI"
        k.approval_channel = "TEKLIF"
        k.approval_at = simdi
        not_ = "kabul" if bu_kabul else ("kısmi kabulde reddedildi" if kabul else "red")
        k.approval_note = f"Teklif {t.quote_no} {not_}"[:300]
        await db.flush()
        if so is not None:
            await gecmis.olay_yaz(
                db,
                so,
                "ONAY",
                f"Atölye: müşteri {t.quote_no} teklifinde bu cihazı "
                f"{'onayladı' if bu_kabul else 'reddetti'}",
                user=user,
                clock=clock,
                veri={"quote_id": t.id},
            )
        if not bu_kabul and aktor is not None:
            try:
                await atolye.durum_degistir(
                    db,
                    k,
                    "ONARILMADAN_IADE",
                    user=aktor,
                    clock=clock,
                    gerekce=f"Teklif {t.quote_no} reddedildi",
                    sistem=True,
                )
            except ServisHatasi as exc:
                uyarilar.append(f"{k.atolye_no}: iade durumuna geçmedi ({exc})")
    if onaylanan:
        uyarilar.append(f"{onaylanan} atölye kaydı onaylandı; usta onarıma başlayabilir")
    if reddedilen_sayi:
        uyarilar.append(f"{reddedilen_sayi} atölye kaydı reddedildi; onarılmadan iade edilecek")
    return uyarilar


# --- Teklif kotası (parça talebi) ---------------------------------------------------------------


async def teklif_kotasi_kalan(db: AsyncSession, so_id: int, product_id: int) -> int:
    """Kabul edilmiş teklifte bu iş için bu parçadan onaylanan adet − açık/karşılanmış
    taleplerdeki adet − doğrudan işe çıkılan adet. Teklif yoksa 0."""
    onayli = int(
        await db.scalar(
            select(func.coalesce(func.sum(QuoteLine.qty), 0))
            .join(Quote, Quote.current_version_id == QuoteLine.version_id)
            .join(QuoteVersion, QuoteVersion.id == QuoteLine.version_id)
            .where(
                QuoteLine.service_order_id == so_id,
                QuoteLine.product_id == product_id,
                Quote.status == "KABUL",
                Quote.is_deleted.is_(False),
                or_(
                    QuoteVersion.reddedilen_isler.is_(None),
                    ~QuoteVersion.reddedilen_isler.any(so_id),
                ),
            )
        )
        or 0
    )
    if onayli <= 0:
        return 0
    talepte = int(
        await db.scalar(
            select(func.coalesce(func.sum(ServicePartRequest.adet), 0)).where(
                ServicePartRequest.service_order_id == so_id,
                ServicePartRequest.product_id == product_id,
                ServicePartRequest.durum.in_(("ONAY_BEKLIYOR", "ACIK", "KARSILANDI")),
            )
        )
        or 0
    )
    # İşe doğrudan çıkılan (talepsiz) net adet: çıkışlar eksi, iadeler artı yazılır.
    cikis = -int(
        await db.scalar(
            select(func.coalesce(func.sum(StockMovement.qty), 0)).where(
                StockMovement.service_order_id == so_id,
                StockMovement.product_id == product_id,
                StockMovement.part_request_id.is_(None),
            )
        )
        or 0
    )
    return max(onayli - talepte - max(cikis, 0), 0)


# --- Uyarılar (2026-12-11: gönderim hazırlığı operasyonda, irsaliye/fatura muhasebede) -------


async def _durumdaki_kayit_sayisi(db: AsyncSession, user: User, durum: str) -> int:
    from app.services.teknik_servis import kapsam

    stmt = select(func.count(WorkshopRecord.id)).where(
        WorkshopRecord.status == durum, WorkshopRecord.is_deleted.is_(False)
    )
    stmt = kapsam.kapsam_isler(stmt, user, WorkshopRecord.service_order_id)
    return int(await db.scalar(stmt) or 0)


async def gonderime_hazirla_uyarisi(db: AsyncSession, user: User, clock: Clock) -> list[Uyari]:
    adet = await _durumdaki_kayit_sayisi(db, user, "ONARIM_BITTI")
    return [
        Uyari(
            kod="atolye.onarim_bitti",
            baslik="Onarımı biten, gönderime hazırlanacak cihaz",
            adet=adet,
            yol="/atolye?durum=ONARIM_BITTI",
            onem="bilgi",
        )
    ]


async def irsaliye_fatura_uyarisi(db: AsyncSession, user: User, clock: Clock) -> list[Uyari]:
    adet = await _durumdaki_kayit_sayisi(db, user, "IRSALIYE_FATURA")
    return [
        Uyari(
            kod="atolye.irsaliye_fatura",
            baslik="İrsaliye/fatura bekleyen atölye cihazı",
            adet=adet,
            yol="/atolye?durum=IRSALIYE_FATURA",
            onem="uyari",
        )
    ]


ts_uyarilar.kaydet("atolye", "atolye.kabul", gonderime_hazirla_uyarisi)
ts_uyarilar.kaydet("atolye", "atolye.fatura", irsaliye_fatura_uyarisi)
