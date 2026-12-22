"""Hak ediş dökümü belgesi (PDF) ve muhasebe dışa aktarımı."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Account,
    Address,
    BirimSirketi,
    InstallationPartner,
    PartnerSettlement,
    Quote,
    QuoteLine,
    QuoteVersion,
    SettlementLine,
    User,
)
from app.permissions import MOBILITE_SIRKETI, SIRKETLER, VARSAYILAN_BIRIM_SIRKETLERI
from app.services import settings as ayar_svc
from app.services.pdf import para_isareti, pdf_uret_async, tl

BELGE_TIPI_ADI = {
    "FATURA": "Fatura",
    "SERBEST_MESLEK_MAKBUZU": "Serbest Meslek Makbuzu",
    "GIDER_PUSULASI": "Gider Pusulası",
    "BELIRSIZ": "BELİRSİZ",
}


async def dokum_baglami(db: AsyncSession, dokum: PartnerSettlement) -> dict:
    nokta = await db.get(Account, dokum.partner_id)
    ortak = await db.get(InstallationPartner, dokum.partner_id)
    fatura_eden = None
    if dokum.billing_account_id and dokum.billing_account_id != dokum.partner_id:
        b = await db.get(Account, dokum.billing_account_id)
        fatura_eden = b.title if b else None

    satirlar = (
        await db.scalars(
            select(SettlementLine)
            .where(SettlementLine.settlement_id == dokum.id)
            .order_by(SettlementLine.is_deduction, SettlementLine.id)
        )
    ).all()

    from app.services.settlements import satir_ayrintilari

    ayrinti = await satir_ayrintilari(db, list(satirlar))

    gorunum = [
        {
            "is_no": ayrinti[s.id]["is_emri_no"],
            "plaka": ayrinti[s.id]["plaka"],
            "work_type": s.work_type,
            "description": s.description,
            "unit_price": tl(s.unit_price),
            "quantity": (f"{Decimal(str(s.quantity)):g}" if s.quantity is not None else "1"),
            "amount": tl(s.amount),
            "is_deduction": s.is_deduction,
        }
        for s in satirlar
    ]

    matrah = Decimal(str(dokum.gross_amount)) - Decimal(str(dokum.deduction_amount))
    ayarlar = await ayar_svc.get_all(db)
    return {
        "dokum": dokum,
        "nokta": nokta,
        "fatura_eden": fatura_eden,
        "belge_tipi": BELGE_TIPI_ADI.get(
            (ortak.document_type if ortak else "BELIRSIZ"), "BELİRSİZ"
        ),
        "belge_no": f"HD-{dokum.period.replace('-', '')}-{dokum.id:05d}",
        "satirlar": gorunum,
        "toplam": {
            "brut": tl(dokum.gross_amount),
            "kesinti": tl(dokum.deduction_amount),
            "kesinti_var": Decimal(str(dokum.deduction_amount)) > 0,
            "matrah": tl(matrah),
            "kdv": tl(dokum.vat_amount),
            "kdv_var": Decimal(str(dokum.vat_amount)) > 0,
            "stopaj": tl(dokum.withholding_amount),
            "stopaj_var": Decimal(str(dokum.withholding_amount)) > 0,
            "damga": tl(dokum.stamp_tax_amount),
            "damga_var": Decimal(str(dokum.stamp_tax_amount)) > 0,
            "net": tl(dokum.net_payable),
        },
        "firma": firma_bilgisi(ayarlar),
    }


async def dokum_pdf(db: AsyncSession, dokum: PartnerSettlement) -> bytes:
    return await pdf_uret_async("hakedis_dokumu.html", **await dokum_baglami(db, dokum))


# --- Teklif -------------------------------------------------------------------


async def ayar_haritasi(db: AsyncSession) -> dict:
    """Belge üretiminin okuduğu ayarlar. Arayüzdeki canlı önizleme de bunu
    kullanır; iki yerden okunsaydı ekran ile PDF ayrışırdı."""
    return await ayar_svc.get_all(db)


def _sade(deger) -> str:
    """Sondaki anlamsız sıfırları atar: 20.0000 → 20, 1.00 → 1, 2.50 → 2.5.

    `:g` biçimi Decimal'in HASSASİYETİNİ koruyor; `Decimal("0.2000") * 100`
    ile gelen değer belgeye `%20.0000` olarak basılıyordu. Teklif müşteriye
    gidiyor: KDV oranının dört ondalıkla yazılması ciddiyetsiz görünür.
    """
    d = Decimal(str(deger)).normalize()
    # `normalize()` büyük sayıları üstel biçime çevirebilir (1E+2); geri al.
    return f"{d:f}" if d == d.to_integral_value() else format(d, "f").rstrip("0").rstrip(".")


def firma_bilgisi(ayarlar: dict, sirket_kod: str | None = None) -> dict:
    """Belge başlığındaki şirket künyesi.

    Resmî bilgiler henüz toplanmadı (plan §8 madde 5). Eksikse belge yine
    üretilir ve BİLİNEN adres/telefon basılır — sessizce yanlış bilgi
    basmaktansa doğru bildiğimizi basmak doğrudur. Parametreler ekranından
    girilince bu varsayılanların yerini alır.

    **Şirket ayrımı (KARARLAR 2026-11-04 §1):** `firma_*` ayarları ve marka
    logosu canlı şirketin (DENGE MOBİLİTE) künyesidir. `sirket_kod` verilmezse
    ya da MOBİLİTE ise bugünkü çıktı AYNEN sürer. Başka bir grup şirketinin
    belgesine Mobilite logosu, unvanı ve e-postası BASILMAZ: unvan şirket
    adıdır, logo yerine unvan yazı olarak basılır (`logo` False). Adres ve
    telefon grup merkezinin (Denge Plaza) ortak bilgisidir; tüzel kişiye özgü
    alanlar (e-posta, VKN, vergi dairesi, MERSİS, KEP) şirket başına künye
    gelene dek boş kalır.
    """
    adres = (
        ayarlar.get("firma_adres")
        or "Küçükbakkalköy Mah. Derebey Sok. No:6 Denge Plaza, Ataşehir / İstanbul"
    )
    telefon = ayarlar.get("firma_telefon") or "+90 216 573 40 40"
    if sirket_kod is not None and sirket_kod != MOBILITE_SIRKETI:
        return {
            "sirket": sirket_kod,
            "logo": False,
            "unvan": SIRKETLER.get(sirket_kod, sirket_kod),
            "adres": adres,
            "telefon": telefon,
            "eposta": "",
            "vkn": "",
            "vergi_dairesi": "",
            "mersis": "",
            "kep": "",
        }
    return {
        "sirket": MOBILITE_SIRKETI,
        "logo": True,
        "unvan": ayarlar.get("firma_unvan") or "Denge Mobilite",
        "adres": adres,
        "telefon": telefon,
        "eposta": ayarlar.get("firma_eposta") or "bilgi@dengemobil.com.tr",
        "vkn": ayarlar.get("firma_vkn") or "",
        "vergi_dairesi": ayarlar.get("firma_vergi_dairesi") or "",
        "mersis": ayarlar.get("firma_mersis") or "",
        "kep": ayarlar.get("firma_kep") or "",
    }


async def birim_sirketi(db: AsyncSession, birim: str | None) -> str:
    """Birimin şirketi (tek kaynak `birim_sirketleri`); birimsiz = MOBİLİTE.

    Birimsiz (satış) teklif canlı mobilite satış teklifidir (karar §1).
    Tabloda satırı olmayan birim için ilk dolum eşlemesine düşülür.
    """
    if birim is None:
        return MOBILITE_SIRKETI
    kod = await db.scalar(select(BirimSirketi.sirket_kod).where(BirimSirketi.birim == birim))
    return kod or VARSAYILAN_BIRIM_SIRKETLERI.get(birim, MOBILITE_SIRKETI)


VARSAYILAN_SARTLAR = (
    "Fiyatlarımıza KDV dahil değildir; tabloda ayrıca gösterilmiştir. "
    "Ödeme ve teslim şartları taraflar arasında ayrıca mutabık kalınacaktır. "
    "Teklif, yukarıda belirtilen geçerlilik tarihine kadar bağlayıcıdır."
)


async def _teklif_adresi(db: AsyncSession, teklif: Quote) -> Address | None:
    """Teklif PDF'ine basılan müşteri adresi (K24, E14-02/E14-15).

    1. Teklif bir tesise bağlıysa (`quotes.address_id`, servis işinden açılan
       teklif) ve tesis aynı müşteriye aitse o basılır.
    2. Değilse carinin TESİS DIŞI ilk adresi. `addresses` artık servis
       tesislerini de taşıyor; sırasız `limit(1)` bir AVM tesisini teklifin
       muhatap adresi diye basabilirdi.

    Sıralama `id`: bugünkü sırasız sorgu pratikte ekleme sırasını veriyordu
    ve canlıdaki satırların hepsi MERKEZ olduğundan basılan adres DEĞİŞMEZ.
    `is_primary DESC` bilerek eklenmedi — çok adresli hesapta bugünkü çıktıyı
    değiştirirdi (E14 kontrol B8).
    """
    if teklif.address_id is not None:
        bagli = await db.get(Address, teklif.address_id)
        if bagli is not None and bagli.account_id == teklif.customer_id:
            return bagli
    return await db.scalar(
        select(Address)
        .where(Address.account_id == teklif.customer_id, Address.kind != "TESIS")
        .order_by(Address.id)
        .limit(1)
    )


async def teklif_baglami(db: AsyncSession, teklif: Quote, versiyon: QuoteVersion) -> dict:
    musteri = await db.get(Account, teklif.customer_id)
    hazirlayan = await db.get(User, teklif.owner_id) if teklif.owner_id else None
    adres = await _teklif_adresi(db, teklif)
    kalemler = (
        await db.scalars(
            select(QuoteLine)
            .where(QuoteLine.version_id == versiyon.id)
            .order_by(QuoteLine.sort_order, QuoteLine.id)
        )
    ).all()

    ayarlar = await ayar_svc.get_all(db)
    return {
        "teklif": teklif,
        "versiyon": versiyon,
        "para": para_isareti(versiyon.currency),
        "musteri": musteri,
        "adres": " ".join(filter(None, [adres.line, adres.district, adres.city]))
        if adres
        else None,
        "hazirlayan": hazirlayan.full_name if hazirlayan else "—",
        "gecerlilik": versiyon.valid_until.strftime("%d.%m.%Y") if versiyon.valid_until else "—",
        "kur": tl(versiyon.fx_rate) if versiyon.fx_rate else None,
        "kur_tarihi": versiyon.fx_date.strftime("%d.%m.%Y") if versiyon.fx_date else "",
        "kalemler": [
            {
                "description": k.description,
                "qty": _sade(k.qty),
                "unit_price": tl(k.unit_price),
                "discount_pct": _sade(k.discount_pct),
                "iskonto_var": Decimal(str(k.discount_pct)) > 0,
                "vat_pct": _sade(Decimal(str(k.vat_rate)) * 100),
                "line_total": tl(k.line_total),
            }
            for k in kalemler
        ],
        "toplam": {
            "ara": tl(versiyon.subtotal),
            "iskonto": tl(versiyon.discount_total),
            "iskonto_var": Decimal(str(versiyon.discount_total)) > 0,
            "kdv": tl(versiyon.vat_total),
            "genel": tl(versiyon.grand_total),
        },
        # Standart ticari şartlar metni henüz hazır değil (plan §8 madde 6);
        # ayarlardan doldurulabilir, boşsa makul bir varsayılan basılır.
        "sartlar": ayarlar.get("teklif_ticari_sartlar") or VARSAYILAN_SARTLAR,
        # Künye teklifin şirketinden (birimsiz = MOBİLİTE, birimli = birimin şirketi).
        "firma": firma_bilgisi(ayarlar, await birim_sirketi(db, teklif.birim)),
    }


async def teklif_pdf(db: AsyncSession, teklif: Quote, versiyon: QuoteVersion) -> bytes:
    return await pdf_uret_async("teklif.html", **await teklif_baglami(db, teklif, versiyon))


# --- Montaj noktası iş dökümü ------------------------------------------------

# Ekrandaki adların aynısı (frontend/src/pages/MontajNoktasiIsleri.tsx).
IS_TIPI_ADI = {
    "ATS_MONTAJ": "ATS montajı",
    "OBD_ATS_MONTAJ": "OBD'li ATS montajı",
    "DASHCAM_MONTAJ": "Dashcam montajı",
    "HARICI_KAMERA_MONTAJ": "Harici kamera montajı",
    "SOKUM": "Söküm",
    "SOK_TAK": "Sök-tak",
    "DEGISIM": "Değişim",
    "ARIZA": "Arıza",
    "KESIF": "Keşif",
}
KOD_ADI = {
    "TASLAK": "taslak",
    "ONAY_BEKLIYOR": "onay bekliyor",
    "ONAYLANDI": "onaylandı",
    "ITIRAZDA": "itirazda",
    "ODEME_BEKLIYOR": "ödeme bekliyor",
    "ODENDI": "ödendi",
    "TAKILDI": "takıldı",
    "SOKULDU": "söküldü",
    "DEGISTIRILDI": "değiştirildi",
    "KONTROL": "kontrol",
}
ODEME_ADI = {
    "ODENECEK": "Ödenecek",
    "ODENMEYECEK": "Ödenmeyecek",
    "KARAR_BEKLIYOR": "Karar bekliyor",
}
NEDEN_ADI = {
    "KENDI_SATISI": "kendi satışı",
    "MUSTERIDEN_TAHSIL": "müşteriden tahsil",
    "GARANTI_KAPSAMI": "garanti kapsamı",
    "HATALI_MONTAJ": "hatalı montaj",
    "DIGER": "diğer",
}


def kod_adi(sozluk: dict[str, str], kod: str | None) -> str:
    if not kod:
        return ""
    return sozluk.get(kod) or kod.replace("_", " ").lower()


def filtre_metni(odeme: str | None, ara: str | None) -> str:
    parcalar = []
    if odeme:
        parcalar.append(f"yalnız {kod_adi(ODEME_ADI, odeme).lower()}")
    if ara:
        parcalar.append(f"arama: “{ara}”")
    return " · ".join(parcalar)


async def nokta_isleri_pdf(
    db: AsyncSession, veri: dict, *, donem: str | None, filtre: str
) -> bytes:
    from app.services.settlements import plakaya_gore

    plakalar = plakaya_gore(veri["isler"])
    for g in plakalar:
        g["tutar_tl"] = tl(g["tutar"])
        for i in g["isler"]:
            i["tarih_metni"] = i["tarih"].strftime("%d.%m.%Y") if i["tarih"] else "—"
            i["km_metni"] = f"{i['km']:,}".replace(",", ".") if i["km"] else ""
            i["yol_var"] = i["yol_tutari"] > 0
            i["yol_tl"] = tl(i["yol_tutari"])
            for k in i["kalemler"]:
                k["is_tipi_adi"] = kod_adi(IS_TIPI_ADI, k["is_tipi"])
                k["eylem_adi"] = kod_adi(KOD_ADI, k["eylem"])
                k["odeme_adi"] = kod_adi(ODEME_ADI, k["odeme"])
                k["neden_adi"] = kod_adi(NEDEN_ADI, k["neden"])
                k["tutar_tl"] = tl(k["tutar"])
                k["dokum_adi"] = kod_adi(KOD_ADI, k["dokum"]["durum"]) if k["dokum"] else ""
    ozet = veri["ozet"]
    return await pdf_uret_async(
        "montaj_noktasi_isleri.html",
        unvan=veri["unvan"],
        donem_metni=donem or "Tüm dönemler",
        filtre_metni=filtre,
        ozet=ozet,
        ozet_tl={a: tl(ozet[a]) for a in ("tutar", "yol_tutari", "genel_toplam")},
        yol_var=ozet["yol_tutari"] > 0,
        plakalar=plakalar,
        firma=firma_bilgisi(await ayar_svc.get_all(db)),
    )
