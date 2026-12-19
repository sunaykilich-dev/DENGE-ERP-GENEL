"""Hak ediş hesabı ve dönem kapanışı.

DİKKAT — VERGİ: aşağıdaki formüller Türkiye'deki yaygın uygulamaya göre
yazıldı ve CANLIYA ÇIKMADAN ÖNCE MALİ MÜŞAVİRE TEYİT ETTİRİLMELİDİR.
Oranların hiçbiri koda gömülü değil; `settings` tablosundan gelir ve
hesaplama anında dökümün `tax_snapshot` alanına DONDURULUR — oran sonradan
değişse bile geçmiş döküm aynı sonucu üretir.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import (
    Account,
    InstallationPartner,
    PartnerSettlement,
    SettlementLine,
    WorkOrder,
    WorkOrderItem,
)
from app.models.settlement import is_tipi_coz
from app.services import settings as ayar_svc

KURUS = Decimal("0.01")


def yuvarla(deger: Decimal | int) -> Decimal:
    """Kuruşa yuvarlama — SATIR BAZINDA, banker's rounding değil.

    Muhasebe 1 kuruşu tartışır; yöntem testle çivilenmiştir.

    `int` de kabul edilir: boş bir dizinin `sum()`'ı `Decimal` değil `int 0`
    döndürür ve kayıt olmayan dönemde panel bu yüzden 500 veriyordu. `float`
    KABUL EDİLMEZ — ikilik kesir para tutarını sessizce kaydırır.
    """
    return Decimal(deger).quantize(KURUS, rounding=ROUND_HALF_UP)


@dataclass
class VergiProfili:
    """Belge tipine göre kesinti kuralları."""

    belge_tipi: str
    kdv_oran: Decimal = Decimal("0")
    stopaj_oran: Decimal = Decimal("0")
    damga_oran: Decimal = Decimal("0")


@dataclass
class HesapSonucu:
    brut: Decimal
    kesinti: Decimal
    stopaj: Decimal
    damga: Decimal
    kdv: Decimal
    net: Decimal
    snapshot: dict = field(default_factory=dict)


async def vergi_profili(db: AsyncSession, belge_tipi: str) -> VergiProfili:
    ayarlar = await ayar_svc.get_all(db)
    kdv = Decimal(str(ayarlar["kdv_oran_varsayilan"]))
    if belge_tipi == "FATURA":
        # Şirket faturası: stopaj yok, KDV faturaya eklenir.
        return VergiProfili("FATURA", kdv_oran=kdv)
    if belge_tipi == "SERBEST_MESLEK_MAKBUZU":
        return VergiProfili(
            "SERBEST_MESLEK_MAKBUZU",
            kdv_oran=kdv,
            stopaj_oran=Decimal(str(ayarlar["stopaj_smm_oran"])),
            damga_oran=Decimal(str(ayarlar["damga_vergisi_oran"])),
        )
    if belge_tipi == "GIDER_PUSULASI":
        # Esnaf muafiyeti kapsamında stopaj; KDV yok.
        return VergiProfili(
            "GIDER_PUSULASI",
            stopaj_oran=Decimal(str(ayarlar["stopaj_gider_pusulasi_oran"])),
        )
    # BELİRSİZ: kesinti uygulanmaz, döküm brütle çıkar ve belge tipi
    # netleşene kadar onaya düşmez.
    return VergiProfili("BELIRSIZ")


def hesapla(*, brut: Decimal, kesinti: Decimal, profil: VergiProfili) -> HesapSonucu:
    """Döküm tutarlarını hesaplar.

    Matrah = brüt − kesinti. KDV matrah üzerine EKLENİR; stopaj ve damga
    matrahtan DÜŞÜLÜR.
    """
    matrah = yuvarla(brut - kesinti)
    kdv = yuvarla(matrah * profil.kdv_oran)
    stopaj = yuvarla(matrah * profil.stopaj_oran)
    damga = yuvarla(matrah * profil.damga_oran)
    net = yuvarla(matrah + kdv - stopaj - damga)
    return HesapSonucu(
        brut=yuvarla(brut),
        kesinti=yuvarla(kesinti),
        stopaj=stopaj,
        damga=damga,
        kdv=kdv,
        net=net,
        snapshot={
            "belge_tipi": profil.belge_tipi,
            "kdv_oran": str(profil.kdv_oran),
            "stopaj_oran": str(profil.stopaj_oran),
            "damga_oran": str(profil.damga_oran),
        },
    )


async def dokum_tutarlarini_guncelle(db: AsyncSession, dokum: PartnerSettlement) -> HesapSonucu:
    """Satırlardan dökümün toplamlarını yeniden hesaplar."""
    satirlar = (
        await db.scalars(select(SettlementLine).where(SettlementLine.settlement_id == dokum.id))
    ).all()
    brut = sum((Decimal(str(s.amount)) for s in satirlar if not s.is_deduction), Decimal("0"))
    kesinti = sum((Decimal(str(s.amount)) for s in satirlar if s.is_deduction), Decimal("0"))

    ortak = await db.get(InstallationPartner, dokum.partner_id)
    profil = await vergi_profili(db, ortak.document_type if ortak else "BELIRSIZ")
    sonuc = hesapla(brut=brut, kesinti=kesinti, profil=profil)

    dokum.gross_amount = sonuc.brut
    dokum.deduction_amount = sonuc.kesinti
    dokum.withholding_amount = sonuc.stopaj
    dokum.stamp_tax_amount = sonuc.damga
    dokum.vat_amount = sonuc.kdv
    dokum.net_payable = sonuc.net
    dokum.tax_snapshot = sonuc.snapshot
    await db.flush()
    return sonuc


class DonemKilitli(Exception):
    """Ödenmiş dönem değiştirilemez."""


@dataclass
class KapanisSonucu:
    """`donem_kapat` çıktısı.

    `kilitli_atlanan`, ÖDENMİŞ bir döküme ait olduğu için bu kapanışta
    yazılamayan iş emri kalemleridir. Eskiden bunlar `continue` ile sessizce
    atlanıyor ve uç boş liste döndürüyordu: montaj noktası, kapanmış bir
    döneme sonradan giren işin parasını HİÇBİR ZAMAN almıyordu ve kimse
    fark etmiyordu. Kapanmış dönem hâlâ değişmez — ama artık görünür.
    """

    dokumler: list["PartnerSettlement"] = field(default_factory=list)
    kilitli_atlanan: list[dict] = field(default_factory=list)


def _dokum_adaylari():
    """Döküme girmesi gereken kalemler — TEK tanım.

    `donem_kapat` dökümü bu kümeden üretir, `dokume_girmemis` aynı kümeden
    henüz yazılmamış olanları sayar. İkisi ayrı yazılsaydı "ekranda bekliyor
    görünüyor ama döküm üretince gelmiyor" türünden ayrışmalar doğardı.
    """
    return (
        select(WorkOrder, WorkOrderItem)
        .join(WorkOrderItem, WorkOrderItem.work_order_id == WorkOrder.id)
        .where(
            WorkOrder.settlement_period.is_not(None),
            WorkOrder.status.in_(("TAMAMLANDI", "ONAYLANDI")),
            WorkOrder.assigned_type == "MONTAJ_NOKTASI",
            WorkOrder.assigned_id.is_not(None),
            WorkOrder.is_deleted.is_(False),
            WorkOrderItem.payability == "ODENECEK",
        )
    )


def _dokumde_olmayan():
    """Bir kalemin henüz HİÇBİR döküm satırında olmadığını söyleyen koşul.

    İki yoldan "dökümde" sayılır:

    1. Satır o kaleme bağlıysa (ERP'nin kendi ürettiği satırlar).
    2. İş emrine bağlı ama KALEME bağlı olmayan bir iş satırı varsa — eski
       hak ediş uygulamasından taşınan 83 dökümün satırları böyle: iş emrinin
       tamamını tek satırla karşılıyorlar. Yalnız 1. koşula bakılsaydı bu
       işler "hiçbir dökümde değil" görünür, döküm üretimi de onları ÖDEME
       BEKLİYOR dökümlerin içine ikinci kez yazardı (aynı iş iki kez ödenirdi).

    Yol (YOL_KM) ve kesinti satırları iş emrini "karşılamaz"; onlar ayrı kalem.
    """
    kaleme_bagli = select(SettlementLine.work_order_item_id).where(
        SettlementLine.work_order_item_id.is_not(None)
    )
    tasinan_is_emirleri = select(SettlementLine.work_order_id).where(
        SettlementLine.work_order_item_id.is_(None),
        SettlementLine.work_order_id.is_not(None),
        SettlementLine.work_type != "YOL_KM",
        SettlementLine.is_deduction.is_(False),
    )
    return and_(
        WorkOrderItem.id.not_in(kaleme_bagli),
        WorkOrderItem.work_order_id.not_in(tasinan_is_emirleri),
    )


async def dokume_girmemis(db: AsyncSession) -> list[dict]:
    """Döküme girmesi gerekip henüz HİÇBİR döküm satırına yazılmamış kalemler,
    dönem bazında.

    Canlıda: formdan girilen işler doğru işaretlenmişti ama dökümü üreten
    `donem_kapat` arayüzden hiç çağrılmıyordu; işler hiçbir dökümde
    görünmüyordu, dönem de "Dönem Özeti"nde yoktu. Bu sorgu o boşluğu görünür
    kılar ve arayüz "Dökümleri oluştur" düğmesini buna göre gösterir.
    """
    satirlar = (await db.execute(_dokum_adaylari().where(_dokumde_olmayan()))).all()

    donemler: dict[str, dict] = {}
    for wo, kalem in satirlar:
        d = donemler.setdefault(
            wo.settlement_period,
            {
                "donem": wo.settlement_period,
                "kalem": 0,
                "is_emri": set(),
                "nokta": set(),
                "tutar": Decimal(0),
                "tutarsiz_kalem": 0,
            },
        )
        d["kalem"] += 1
        d["is_emri"].add(wo.id)
        d["nokta"].add(wo.assigned_id)
        if kalem.unit_price is None:
            # donem_kapat tutarı olmayan kalemi yazmaz; ayrıca sayılır ki
            # kullanıcı "oluştur dedim, yine bekliyor" diye şaşırmasın.
            d["tutarsiz_kalem"] += 1
        else:
            d["tutar"] += Decimal(str(kalem.unit_price))

    return [
        {
            "donem": d["donem"],
            "kalem": d["kalem"],
            "is_emri": len(d["is_emri"]),
            "montaj_noktasi": len(d["nokta"]),
            "tutar": yuvarla(d["tutar"]),
            "tutarsiz_kalem": d["tutarsiz_kalem"],
        }
        for d in sorted(donemler.values(), key=lambda x: x["donem"], reverse=True)
    ]


async def donem_kapat(
    db: AsyncSession, *, period: str, clock: Clock, partner_id: int | None = None
) -> KapanisSonucu:
    """Dönemdeki onaylı iş emirlerinden hak ediş dökümlerini üretir.

    Tekrar çalıştırılabilir: var olan TASLAK dökümün satırları
    `uq_sl_kalem` sayesinde kopyalanmaz, yalnız eksikler eklenir.
    ÖDENMİŞ döküm asla değiştirilmez — ona düşen kalemler `kilitli_atlanan`
    ile RAPORLANIR; kullanıcı iş emrinin hak ediş dönemini sonraki aya alıp
    (`PATCH /api/is-emirleri/{id}/hakedis-donemi`) yeniden kapatır.
    """
    # Zaten bir dökümde olan kalemler (taşınan satırlar dahil) baştan elenir;
    # yalnız döküm içi `mevcut` kontrolü taşınan satırları tanımıyordu.
    stmt = _dokum_adaylari().where(WorkOrder.settlement_period == period, _dokumde_olmayan())
    if partner_id is not None:
        stmt = stmt.where(WorkOrder.assigned_id == partner_id)

    gruplar: dict[int, list[tuple[WorkOrder, WorkOrderItem]]] = {}
    for wo, kalem in (await db.execute(stmt)).all():
        gruplar.setdefault(wo.assigned_id, []).append((wo, kalem))

    sonuc = KapanisSonucu()
    for nokta_id, kayitlar in gruplar.items():
        dokum = await db.scalar(
            select(PartnerSettlement).where(
                PartnerSettlement.partner_id == nokta_id, PartnerSettlement.period == period
            )
        )
        if dokum is None:
            ortak = await db.get(InstallationPartner, nokta_id)
            dokum = PartnerSettlement(
                partner_id=nokta_id,
                period=period,
                status="TASLAK",
                billing_account_id=ortak.billing_account_id if ortak else None,
            )
            db.add(dokum)
            await db.flush()
        elif dokum.kilitli:
            # Ödenmiş dönem DEĞİŞMEZ (plan §3.3/3). Ama düşen kalemler
            # sayılır ve geri bildirilir; sessizce atmak, hak edişin
            # kaybolması demekti.
            yazili = {
                s_.work_order_item_id
                for s_ in (
                    await db.scalars(
                        select(SettlementLine).where(SettlementLine.settlement_id == dokum.id)
                    )
                ).all()
            }
            for wo, kalem in kayitlar:
                if kalem.id in yazili or kalem.unit_price is None:
                    continue
                sonuc.kilitli_atlanan.append(
                    {
                        "montaj_noktasi_id": nokta_id,
                        "dokum_id": dokum.id,
                        "is_emri_id": wo.id,
                        "is_emri_no": wo.wo_no,
                        "kalem_id": kalem.id,
                        "tutar": float(kalem.unit_price),
                        "neden": "Dönem ödendi ve kilitli; kalem sonraki döneme taşınmalı.",
                    }
                )
            continue

        mevcut = {
            s.work_order_item_id
            for s in (
                await db.scalars(
                    select(SettlementLine).where(SettlementLine.settlement_id == dokum.id)
                )
            ).all()
        }
        ziyaretler: set[int] = set()
        for wo, kalem in kayitlar:
            if kalem.id not in mevcut and kalem.unit_price is not None:
                tutar = yuvarla(Decimal(str(kalem.unit_price)))
                db.add(
                    SettlementLine(
                        settlement_id=dokum.id,
                        work_order_id=wo.id,
                        work_order_item_id=kalem.id,
                        work_type=_is_tipi(wo, kalem),
                        description=f"{wo.wo_no} · {kalem.action}",
                        unit_price=tutar,
                        quantity=1,
                        amount=tutar,
                        price_source=kalem.price_source,
                    )
                )
            ziyaretler.add(wo.id)

        # Ziyaret başına TEK yol satırı (kalem başına değil).
        for wo_id in ziyaretler:
            wo = next(w for w, _ in kayitlar if w.id == wo_id)
            if not wo.travel_km or not wo.travel_unit_price:
                continue
            anahtar = f"yol:{wo.id}"
            var_mi = await db.scalar(
                select(SettlementLine).where(
                    SettlementLine.settlement_id == dokum.id,
                    SettlementLine.work_order_id == wo.id,
                    SettlementLine.work_type == "YOL_KM",
                )
            )
            if var_mi is None:
                km = Decimal(str(wo.travel_km))
                birim = Decimal(str(wo.travel_unit_price))
                db.add(
                    SettlementLine(
                        settlement_id=dokum.id,
                        work_order_id=wo.id,
                        work_type="YOL_KM",
                        description=f"{wo.wo_no} · yol {km} km",
                        unit_price=birim,
                        quantity=km,
                        amount=yuvarla(km * birim),
                        price_source="TARIFE",
                    )
                )
            del anahtar

        await db.flush()
        await dokum_tutarlarini_guncelle(db, dokum)
        sonuc.dokumler.append(dokum)

    return sonuc


def _is_tipi(wo: WorkOrder, kalem: WorkOrderItem) -> str:
    return is_tipi_coz(wo.type, kalem.device_role)


async def kilitle(db: AsyncSession, dokum: PartnerSettlement, clock: Clock) -> None:
    """Döküm ödenince satırları kilitler."""
    for satir in (
        await db.scalars(select(SettlementLine).where(SettlementLine.settlement_id == dokum.id))
    ).all():
        satir.locked_at = clock.now()
    await db.flush()


async def nokta_adi(db: AsyncSession, partner_id: int) -> str:
    hesap = await db.get(Account, partner_id)
    return hesap.title if hesap else f"#{partner_id}"


# --- Dönem paneli (canlı uygulamadaki "ay özeti") ---------------------------


# Ay kapanmadan önce gözden geçirilmesi gerekenler. Canlı uygulamanın en
# değerli ekranı buydu: bunların her biri hak edişin EKSİK ya da FAZLA
# ödenmesine yol açar ve döküm çıktıktan sonra düzeltmek pahalıdır
# (kapanmış dönem değişmez, düzeltme sonraki aya satır olarak girer).
async def donem_paneli(db: AsyncSession, donem: str) -> dict:
    """Bir hak ediş döneminin özeti, dağılımı ve kontrol listesi."""
    kayitlar = (
        await db.execute(
            select(WorkOrder, WorkOrderItem)
            .join(WorkOrderItem, WorkOrderItem.work_order_id == WorkOrder.id)
            .where(WorkOrder.is_deleted.is_(False), WorkOrder.settlement_period == donem)
        )
    ).all()

    ziyaretler = {wo.id: wo for wo, _ in kayitlar}
    kalemler = [k for _, k in kayitlar]

    odenecek = [k for k in kalemler if k.payability == "ODENECEK"]
    bekleyen = [k for k in kalemler if k.payability == "KARAR_BEKLIYOR"]
    odenmeyecek = [k for k in kalemler if k.payability == "ODENMEYECEK"]

    tutar = sum((Decimal(str(k.unit_price or 0)) for k in odenecek), Decimal(0))
    yol = sum(
        (
            Decimal(str(wo.travel_km or 0)) * Decimal(str(wo.travel_unit_price or 0))
            for wo in ziyaretler.values()
        ),
        Decimal(0),
    )

    # --- montaj noktasına göre ödenecek tutar ---
    noktalar: dict[int | None, Decimal] = {}
    for wo, k in kayitlar:
        if k.payability != "ODENECEK":
            continue
        noktalar[wo.assigned_id] = noktalar.get(wo.assigned_id, Decimal("0")) + Decimal(
            str(k.unit_price or 0)
        )
    unvanlar = {}
    if idler := [i for i in noktalar if i]:
        unvanlar = {
            h.id: h.title
            for h in (await db.scalars(select(Account).where(Account.id.in_(idler)))).all()
        }

    # --- iş tipi dağılımı ---
    tipler: dict[str, int] = {}
    for wo, k in kayitlar:
        tip = _is_tipi(wo, k)
        tipler[tip] = tipler.get(tip, 0) + 1

    # --- kontroller ---
    ayni_cihaz: dict[int, int] = {}
    for k in kalemler:
        if k.device_id:
            ayni_cihaz[k.device_id] = ayni_cihaz.get(k.device_id, 0) + 1

    kontroller = [
        (
            "Ödenecek ama tutarı girilmemiş",
            len([k for k in odenecek if not k.unit_price]),
            "Bu kalemler döküme 0 TL olarak girer.",
        ),
        (
            "Karar bekleyen kalem",
            len(bekleyen),
            "Ödenecek mi ödenmeyecek mi işaretlenmeden döküme GİRMEZ.",
        ),
        (
            "Montaj noktası boş",
            len([wo for wo in ziyaretler.values() if not wo.assigned_id]),
            "Hangi noktaya ödeneceği belli değil; bu işler hiçbir döküme düşmez.",
        ),
        (
            "Cihazı eşleşmemiş kalem",
            len([k for k in kalemler if not k.device_id]),
            "IMEI/seri no sistemde bulunamamış.",
        ),
        (
            "Cihaz rolü boş",
            len([k for k in kalemler if not k.device_role]),
            "Rol, hak ediş iş tipini ve tarifeyi belirler.",
        ),
        (
            "Aynı cihaz birden fazla kalemde",
            sum(adet for adet in ayni_cihaz.values() if adet > 1),
            "Sök-tak ziyaretinde normaldir; değilse mükerrer kayıt olabilir.",
        ),
    ]

    return {
        "donem": donem,
        "ziyaret": len(ziyaretler),
        "kalem": len(kalemler),
        "odenecek_kalem": len(odenecek),
        "odenmeyecek_kalem": len(odenmeyecek),
        "karar_bekleyen": len(bekleyen),
        "tutar": yuvarla(tutar),
        "yol_tutari": yuvarla(yol),
        "genel_toplam": yuvarla(tutar + yol),
        "aktif_nokta": len({wo.assigned_id for wo in ziyaretler.values() if wo.assigned_id}),
        "noktalar": sorted(
            (
                {
                    "partner_id": pid,
                    "unvan": unvanlar.get(pid, "(montaj noktası yok)") if pid else "(atanmamış)",
                    "tutar": yuvarla(t),
                }
                for pid, t in noktalar.items()
            ),
            key=lambda x: x["tutar"],
            reverse=True,
        ),
        "is_tipleri": sorted(
            ({"tip": t, "adet": a} for t, a in tipler.items()),
            key=lambda x: x["adet"],
            reverse=True,
        ),
        "kontroller": [
            {"ad": ad, "adet": adet, "aciklama": aciklama}
            for ad, adet, aciklama in kontroller
            if adet
        ],
    }


# --- Montaj noktası iş dökümü ----------------------------------------------


async def nokta_isleri(db: AsyncSession, partner_id: int, donem: str | None = None) -> dict:
    """Bir montaj noktasının bütün işleri, plaka ve cihaz kırılımıyla.

    Döküm yalnız ÖDENECEK kalemleri taşır; burada ödenmeyecek ve karar
    bekleyenler de var — "bu noktaya hangi araçta ne yaptırdık" sorusunun
    cevabı ödeme durumundan bağımsız. Her kalemin hangi dökümde olduğu
    yanında yazar.
    """
    from app.models import Device, Product, Vehicle

    kosul = [
        WorkOrder.is_deleted.is_(False),
        WorkOrder.assigned_type == "MONTAJ_NOKTASI",
        WorkOrder.assigned_id == partner_id,
    ]
    donemler = sorted(
        {
            p
            for p in (
                await db.scalars(select(WorkOrder.settlement_period).where(*kosul).distinct())
            ).all()
            if p
        },
        reverse=True,
    )
    if donem:
        kosul.append(WorkOrder.settlement_period == donem)

    is_emirleri = (
        await db.scalars(
            select(WorkOrder)
            .where(*kosul)
            .order_by(WorkOrder.completed_at.desc().nulls_last(), WorkOrder.id.desc())
        )
    ).all()
    wo_idler = [wo.id for wo in is_emirleri]

    kalemler: list[WorkOrderItem] = []
    araclar: dict[int, Vehicle] = {}
    musteriler: dict[int, str] = {}
    cihazlar: dict[int, Device] = {}
    urunler: dict[int, str] = {}
    kalem_dokumu: dict[int, PartnerSettlement] = {}
    is_emri_dokumu: dict[int, PartnerSettlement] = {}
    if wo_idler:
        kalemler = list(
            (
                await db.scalars(
                    select(WorkOrderItem)
                    .where(WorkOrderItem.work_order_id.in_(wo_idler))
                    .order_by(WorkOrderItem.id)
                )
            ).all()
        )
        if ids := {wo.vehicle_id for wo in is_emirleri if wo.vehicle_id}:
            araclar = {
                v.id: v
                for v in (await db.scalars(select(Vehicle).where(Vehicle.id.in_(ids)))).all()
            }
        if ids := {wo.customer_id for wo in is_emirleri if wo.customer_id}:
            musteriler = {
                h.id: h.title
                for h in (await db.scalars(select(Account).where(Account.id.in_(ids)))).all()
            }
        if ids := {k.device_id for k in kalemler if k.device_id}:
            cihazlar = {
                c.id: c for c in (await db.scalars(select(Device).where(Device.id.in_(ids)))).all()
            }
        urun_idleri = {k.product_id for k in kalemler if k.product_id} | {
            c.product_id for c in cihazlar.values() if c.product_id
        }
        if urun_idleri:
            urunler = {
                u.id: u.name
                for u in (
                    await db.scalars(select(Product).where(Product.id.in_(urun_idleri)))
                ).all()
            }
        # Kaleme bağlı satır → o kalemin dökümü. Göçle taşınan satırlar
        # yalnız iş emrine bağlı (bkz. `_dokumde_olmayan`) → iş emrinin dökümü.
        for satir, dokum in (
            await db.execute(
                select(SettlementLine, PartnerSettlement)
                .join(PartnerSettlement, PartnerSettlement.id == SettlementLine.settlement_id)
                .where(
                    SettlementLine.work_order_id.in_(wo_idler),
                    SettlementLine.is_deduction.is_(False),
                )
            )
        ).all():
            if satir.work_order_item_id:
                kalem_dokumu[satir.work_order_item_id] = dokum
            elif satir.work_type != "YOL_KM" and satir.work_order_id:
                is_emri_dokumu[satir.work_order_id] = dokum

    def dokum_bilgisi(d: PartnerSettlement | None) -> dict | None:
        return {"id": d.id, "donem": d.period, "durum": d.status} if d else None

    kalemleri: dict[int, list[WorkOrderItem]] = {}
    for k in kalemler:
        kalemleri.setdefault(k.work_order_id, []).append(k)

    isler = []
    toplam = yol_toplam = Decimal(0)
    sayac = {"ODENECEK": 0, "ODENMEYECEK": 0, "KARAR_BEKLIYOR": 0}
    for wo in is_emirleri:
        arac = araclar.get(wo.vehicle_id) if wo.vehicle_id else None
        yol = yuvarla(Decimal(str(wo.travel_km or 0)) * Decimal(str(wo.travel_unit_price or 0)))
        yol_toplam += yol
        satirlar = []
        for k in kalemleri.get(wo.id, []):
            cihaz = cihazlar.get(k.device_id) if k.device_id else None
            urun_id = k.product_id or (cihaz.product_id if cihaz else None)
            tutar = yuvarla(Decimal(str(k.unit_price or 0)))
            sayac[k.payability] = sayac.get(k.payability, 0) + 1
            if k.payability == "ODENECEK":
                toplam += tutar
            satirlar.append(
                {
                    "id": k.id,
                    "eylem": k.action,
                    "rol": k.device_role,
                    "is_tipi": _is_tipi(wo, k),
                    "urun": urunler.get(urun_id) if urun_id else None,
                    "imei": cihaz.imei if cihaz else None,
                    "seri_no": cihaz.serial_no if cihaz else None,
                    "odeme": k.payability,
                    "neden": k.non_payable_reason,
                    "tutar": tutar,
                    "dokum": dokum_bilgisi(
                        kalem_dokumu.get(k.id)
                        or (is_emri_dokumu.get(wo.id) if k.payability == "ODENECEK" else None)
                    ),
                }
            )
        isler.append(
            {
                "id": wo.id,
                "wo_no": wo.wo_no,
                "tip": wo.type,
                "durum": wo.status,
                "tarih": wo.completed_at or wo.scheduled_at,
                "donem": wo.settlement_period,
                "plaka": arac.plate if arac else None,
                "sase": arac.chassis_no if arac else None,
                "musteri": musteriler.get(wo.customer_id) if wo.customer_id else None,
                "km": wo.odometer_km,
                "yol_tutari": yol,
                "notlar": wo.notes,
                "kalemler": satirlar,
            }
        )

    dokumler = (
        await db.scalars(
            select(PartnerSettlement)
            .where(
                PartnerSettlement.partner_id == partner_id,
                *([PartnerSettlement.period == donem] if donem else []),
            )
            .order_by(PartnerSettlement.period.desc())
        )
    ).all()

    return {
        "partner_id": partner_id,
        "unvan": await nokta_adi(db, partner_id),
        "donemler": donemler,
        "ozet": {
            "is_emri": len(is_emirleri),
            "plaka": len({i["plaka"] for i in isler if i["plaka"]}),
            "kalem": len(kalemler),
            "odenecek_kalem": sayac.get("ODENECEK", 0),
            "odenmeyecek_kalem": sayac.get("ODENMEYECEK", 0),
            "karar_bekleyen": sayac.get("KARAR_BEKLIYOR", 0),
            "tutar": yuvarla(toplam),
            "yol_tutari": yuvarla(yol_toplam),
            "genel_toplam": yuvarla(toplam + yol_toplam),
        },
        "dokumler": [
            {
                "id": d.id,
                "donem": d.period,
                "durum": d.status,
                "brut": d.gross_amount,
                "net": d.net_payable,
            }
            for d in dokumler
        ],
        "isler": isler,
    }


async def satir_ayrintilari(db: AsyncSession, satirlar: list[SettlementLine]) -> dict[int, dict]:
    """Döküm satırının arkasındaki iş: iş emri no, tarih, plaka, ürün, cihaz.

    Satır yalnız tutar taşır; montaj noktası ise "hangi araca ne yaptık"
    diye bakar. Göçle taşınan satırlar kaleme bağlı değil (bkz.
    `_dokumde_olmayan`) — onlar iş emrinin kalemiyle tutardan eşlenir.
    """
    from app.models import Device, Product, Vehicle

    wo_idleri = {s.work_order_id for s in satirlar if s.work_order_id}
    kalem_idleri = {s.work_order_item_id for s in satirlar if s.work_order_item_id}

    # Taşınan satır kaleme bağlı değil; iş emrinin ödenecek kalemlerinden
    # tutarı tutanla (ya da tek kalemse onunla) eşlenir. Yalnız gösterim
    # içindir — hiçbir yere yazılmaz.
    tasinan = [s for s in satirlar if not s.work_order_item_id and s.work_order_id]
    tahmini: dict[int, int] = {}
    if tasinan:
        adaylar: dict[int, list[WorkOrderItem]] = {}
        for k in (
            await db.scalars(
                select(WorkOrderItem)
                .where(
                    WorkOrderItem.work_order_id.in_({s.work_order_id for s in tasinan}),
                    WorkOrderItem.payability == "ODENECEK",
                )
                .order_by(WorkOrderItem.id)
            )
        ).all():
            adaylar.setdefault(k.work_order_id, []).append(k)
        for s in tasinan:
            if s.is_deduction or s.work_type == "YOL_KM":
                continue
            liste = adaylar.get(s.work_order_id, [])
            secilen = next(
                (k for k in liste if Decimal(str(k.unit_price or 0)) == Decimal(str(s.amount))),
                liste[0] if len(liste) == 1 else None,
            )
            if secilen:
                liste.remove(secilen)
                tahmini[s.id] = secilen.id
                kalem_idleri.add(secilen.id)

    isler = (
        {
            wo.id: wo
            for wo in (await db.scalars(select(WorkOrder).where(WorkOrder.id.in_(wo_idleri)))).all()
        }
        if wo_idleri
        else {}
    )
    arac_idleri = {wo.vehicle_id for wo in isler.values() if wo.vehicle_id}
    araclar = (
        {
            v.id: v
            for v in (await db.scalars(select(Vehicle).where(Vehicle.id.in_(arac_idleri)))).all()
        }
        if arac_idleri
        else {}
    )
    kalemler = (
        {
            k.id: k
            for k in (
                await db.scalars(select(WorkOrderItem).where(WorkOrderItem.id.in_(kalem_idleri)))
            ).all()
        }
        if kalem_idleri
        else {}
    )
    cihaz_idleri = {k.device_id for k in kalemler.values() if k.device_id}
    cihazlar = (
        {
            c.id: c
            for c in (await db.scalars(select(Device).where(Device.id.in_(cihaz_idleri)))).all()
        }
        if cihaz_idleri
        else {}
    )
    urun_idleri = {k.product_id for k in kalemler.values() if k.product_id} | {
        c.product_id for c in cihazlar.values() if c.product_id
    }
    urunler = (
        {
            u.id: u.name
            for u in (await db.scalars(select(Product).where(Product.id.in_(urun_idleri)))).all()
        }
        if urun_idleri
        else {}
    )

    sonuc: dict[int, dict] = {}
    for s in satirlar:
        wo = isler.get(s.work_order_id) if s.work_order_id else None
        arac = araclar.get(wo.vehicle_id) if wo and wo.vehicle_id else None
        kalem_id = s.work_order_item_id or tahmini.get(s.id)
        kalem = kalemler.get(kalem_id) if kalem_id else None
        cihaz = cihazlar.get(kalem.device_id) if kalem and kalem.device_id else None
        urun_id = (kalem.product_id if kalem else None) or (cihaz.product_id if cihaz else None)
        sonuc[s.id] = {
            "is_emri_no": wo.wo_no if wo else None,
            "tarih": wo.completed_at if wo else None,
            "plaka": arac.plate if arac else None,
            "sase": arac.chassis_no if arac else None,
            "urun": urunler.get(urun_id) if urun_id else None,
            "cihaz": (cihaz.imei or cihaz.serial_no) if cihaz else None,
        }
    return sonuc


def nokta_isleri_suz(veri: dict, *, odeme: str | None = None, ara: str | None = None) -> dict:
    """Ekrandaki filtrenin aynısı — dışa aktarılan, ekranda görülenle aynı olsun.

    Arama iş emrinde (plaka, şase, iş emri no, müşteri) ya da kalemde (IMEI,
    seri no); ödeme filtresi kalem bazında. Kalemi kalmayan iş emri düşer.
    Özet, süzülmüş işlerden yeniden hesaplanır.
    """
    from app.services.normalize import tr_normkey

    def anahtar(v: str | None) -> str:
        return tr_normkey(v).replace(" ", "")

    q = anahtar(ara)
    isler = []
    for i in veri["isler"]:
        is_eslesir = not q or any(q in anahtar(i[a]) for a in ("plaka", "sase", "wo_no", "musteri"))
        kalemler = [
            k
            for k in i["kalemler"]
            if (not odeme or k["odeme"] == odeme)
            and (is_eslesir or any(q in anahtar(k[a]) for a in ("imei", "seri_no")))
        ]
        if kalemler:
            isler.append({**i, "kalemler": kalemler})

    kalemler = [k for i in isler for k in i["kalemler"]]
    tutar = sum((k["tutar"] for k in kalemler if k["odeme"] == "ODENECEK"), Decimal(0))
    yol = sum((i["yol_tutari"] for i in isler), Decimal(0))
    return {
        **veri,
        "isler": isler,
        "ozet": {
            "is_emri": len(isler),
            "plaka": len({i["plaka"] for i in isler if i["plaka"]}),
            "kalem": len(kalemler),
            "odenecek_kalem": sum(1 for k in kalemler if k["odeme"] == "ODENECEK"),
            "odenmeyecek_kalem": sum(1 for k in kalemler if k["odeme"] == "ODENMEYECEK"),
            "karar_bekleyen": sum(1 for k in kalemler if k["odeme"] == "KARAR_BEKLIYOR"),
            "tutar": yuvarla(tutar),
            "yol_tutari": yuvarla(yol),
            "genel_toplam": yuvarla(tutar + yol),
        },
    }


PLAKASIZ = "(plaka yok)"


def plakaya_gore(isler: list[dict]) -> list[dict]:
    """İşleri plakaya göre gruplar; en son işlem yapılan plaka önce."""
    gruplar: dict[str, dict] = {}
    for i in isler:
        g = gruplar.setdefault(
            i["plaka"] or PLAKASIZ,
            {"plaka": i["plaka"] or PLAKASIZ, "musteri": None, "isler": [], "tutar": Decimal(0)},
        )
        g["isler"].append(i)
        g["musteri"] = g["musteri"] or i["musteri"]
        g["tutar"] += sum(
            (k["tutar"] for k in i["kalemler"] if k["odeme"] == "ODENECEK"), Decimal(0)
        )
    for g in gruplar.values():
        g["son"] = max((i["tarih"] for i in g["isler"] if i["tarih"]), default=None)
        g["kalem"] = sum(len(i["kalemler"]) for i in g["isler"])
    return sorted(
        gruplar.values(), key=lambda g: g["son"].timestamp() if g["son"] else 0, reverse=True
    )
