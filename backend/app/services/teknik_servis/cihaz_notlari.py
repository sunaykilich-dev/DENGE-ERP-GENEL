"""Servis işinde cihaz başına bilgi (2026-11-24 sahip kararı, migration fcp000000001).

Bir işe birden fazla cihaz (seri) eklenir; her cihazın kendi bilgisi:

- **Yalnız personel:** `notlar`, `musteri_sikayeti`. Müşteri belgesine
  (onarım fişi, servis formu) ve müşteri bağlantısına BASILMAZ.
- **Müşteriye giden:** `cihaz_durumu` (sabit liste) + `cihaz_durumu_aciklama`,
  `onarim_bilgisi`, `aksesuarlar` (2026-11-25), `marka`/`model` (2026-11-30) —
  onarım fişindeki cihaz tablosu.

Dört alan açılışta girilir, iş kapanana kadar düzenlenir (kapalı/iptal işte
değişmez). Her düzenleme olay geçmişine yazılır (metin değil, yalnız hangi
alanların değiştiği — olay geçmişi kişisel veri taşımaz).
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any

from app.models.teknik_servis import CIHAZ_DURUMLARI, ServiceOrderSerial
from app.services.normalize import normalize_seri, tr_normkey
from app.services.teknik_servis import gecmis
from app.services.teknik_servis import servis_bakim_formu as sbf
from app.services.teknik_servis.kancalar import ServisGirdiHatasi

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.clock import Clock
    from app.models import ServiceOrder, User

# Telsiz atölyesinin hizmet verdiği birimler (DENGE TELEKOM).
TELSIZ_BIRIMLERI = frozenset({"HABERLESME", "POC"})

ALANLAR = (
    "notlar",
    "musteri_sikayeti",
    "cihaz_durumu",
    "cihaz_durumu_aciklama",
    "onarim_bilgisi",
    # 2026-11-25: cihazla gelen aksesuarlar (atölye kabulüyle aynı türler).
    "aksesuarlar",
    # 2026-11-30: marka/model (listeden ya da "Diğer" ile elle).
    "marka",
    "model",
    # 2026-12-04: cihaz tipi (her birimde; listeden ya da elle).
    "cihaz_tipi",
)
# 2026-12-04 sahip isteği: "cihaz tipini her birim için yap". Öneri listesi;
# listede olmayan tip elle yazılır ve o birimde sonraki açılışlarda önerilir.
BIRIM_CIHAZ_TIPLERI: dict[str, tuple[str, ...]] = {
    "GUVENLIK": (
        "X-Ray",
        "Kapı dedektörü",
        "El dedektörü",
        "Araç altı kontrol",
        "Bomba dedektörü",
        "Kamera",
        "Kayıt cihazı (NVR/DVR)",
        "Turnike",
    ),
    "HABERLESME": (
        "El telsizi",
        "Araç telsizi",
        "Sabit telsiz",
        "Röle / tekrarlayıcı",
        "Baz istasyonu",
        "Anten",
        "Telsiz aksesuarı",
    ),
    "POC": ("POC telsiz", "Akıllı telefon", "Tablet", "Araç kiti"),
    "MOBILITE": ("Araç takip cihazı", "Akıllı telefon", "Tablet", "Modem"),
    "ARAC_TAKIP": ("Araç takip cihazı", "Araç kamerası", "Sensör", "Kart okuyucu"),
    "BARIYER": ("Set bariyer", "Kollu bariyer", "Turnike", "Kontrol kartı", "Motor"),
}
CIHAZ_TIPI_ONERI_SINIRI = 60


def _tr_buyuk(metin: str) -> str:
    return metin.replace("i", "İ").replace("ı", "I").upper()


def kisa_tip(tip: str | None) -> str | None:
    """Listedeki "Ekipman" sütunu için kısa, büyük harfli ad (2026-12-04 sahip
    isteği): X-Ray → X-RAY, kapı (metal) dedektörü → KMD, her türlü telsiz →
    TELSİZ, röle → RÖLE; diğerleri adın büyük harflisi."""
    if not tip or not tip.strip():
        return None
    k = tr_normkey(tip)
    if "x-ray" in k or "xray" in k or k == "x ray":
        return "X-RAY"
    if k == "kmd" or ("kapi" in k and "dedektor" in k):
        return "KMD"
    if "role" in k or "tekrarlayici" in k:
        return "RÖLE"
    if "telsiz" in k and "aksesuar" not in k:
        return "TELSİZ"
    return _tr_buyuk(tip.strip())


_KATALOG_MODELLERI = sorted(
    ((tr_normkey(model), tur) for tur, _marka, model in sbf.CIHAZ_KATALOGU),
    key=lambda x: -len(x[0]),
)


def cihazin_tipi(seri: ServiceOrderSerial, konu: str | None = None) -> str | None:
    """Cihazın tipi: girilen tip; yoksa (eski kayıt) bakım formundaki cihaz
    türü; o da yoksa model (ya da iş konusu) Güvenlik fiyat listesi
    kataloğundaki modelle eşleşirse onun türü."""
    if seri.cihaz_tipi:
        return seri.cihaz_tipi
    tur = sbf.cihaz_turu(seri.bakim_formu)
    if tur and tur != "DIGER" and tur in sbf.CIHAZ_TURLERI:
        return sbf.CIHAZ_TURLERI[tur]
    for kaynak in (seri.model, konu):
        k = tr_normkey(kaynak or "")
        if not k:
            continue
        for model, tur in _KATALOG_MODELLERI:
            if model and (k == model or model in k):
                return sbf.CIHAZ_TURLERI[tur]
    return None


def ekipman_tipleri(seriler: list[ServiceOrderSerial], konu: str | None = None) -> list[str]:
    """İşin cihazlarının kısa tip adları (tekrarsız, sırayla)."""
    adlar = (kisa_tip(cihazin_tipi(s, konu)) for s in seriler if s.is_active)
    sonuc = [a for a in dict.fromkeys(adlar) if a]
    if not sonuc and not [s for s in seriler if s.is_active]:
        # Cihaz satırı olmayan iş: konudaki modelden.
        for model, tur in _KATALOG_MODELLERI:
            if model and model in tr_normkey(konu or ""):
                return [kisa_tip(sbf.CIHAZ_TURLERI[tur]) or ""]
        # Katalogda model yoksa konudaki cihaz adından (2026-12-07 sahip isteği:
        # "seri numarası değil cihazın kendisi yazsın"; içe aktarılan işler).
        k = tr_normkey(konu or "")
        # Cihaz başına bölünmüş satır ("… - KAPI DEDEKTÖRÜ 2/3"): sondaki ad esas.
        son = re.search(r"- ([a-z\- ]+?) \d+/\d+$", k)
        if son:
            return [kisa_tip(son.group(1)) or ""]
        adlar = [
            ad
            for ad, var in (
                ("X-RAY", "x-ray" in k or "xray" in k),
                ("KMD", "kapi" in k and "dedektor" in k),
            )
            if var
        ]
        return adlar
    return sonuc


# 2026-12-03 sahip isteği: "Güvenlik iş kayıtlarında telsiz aksesuarları
# olmasın." Güvenlik işinde yalnız bu türler seçilir (+ serbest metinli Diğer);
# listede olmayan birimde bütün türler. Satırda ÖNCEDEN kayıtlı tür korunur.
BIRIM_AKSESUARLARI: dict[str, tuple[str, ...]] = {
    "GUVENLIK": ("SARJ_ADAPTORU", "BATARYA", "KABLO", "KUTU", "DIGER"),
}
DURUM_ADLARI = {
    "CALISIYOR": "Çalışıyor",
    "ARIZALI": "Arızalı",
    "HASARLI": "Fiziksel hasarlı",
    "PARCA_EKSIK": "Parçası eksik",
}


def _temiz(deger: Any) -> Any:
    if isinstance(deger, str):
        deger = deger.strip()
        return deger or None
    return deger


def _aksesuar_temiz(
    liste: Any, birim: str | None = None, mevcut: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]] | None:
    """Aksesuar listesini doğrular ve sadeleştirir; boş liste → None.

    Birimin aksesuar listesi varsa (`BIRIM_AKSESUARLARI`) dışındaki tür 400;
    satırda zaten kayıtlı tür (eski kayıt) korunabilir.
    """
    if not liste:
        return None
    from app.models.servis_atolye import AKSESUAR_TURLERI

    izinli = BIRIM_AKSESUARLARI.get(birim or "")
    eskiler = {a.get("kind") for a in (mevcut or [])}
    temiz: list[dict[str, Any]] = []
    for a in liste:
        tur = a.get("kind")
        if tur not in AKSESUAR_TURLERI:
            raise ServisGirdiHatasi(f"Bilinmeyen aksesuar türü: {tur}")
        if izinli is not None and tur not in izinli and tur not in eskiler:
            raise ServisGirdiHatasi("Bu aksesuar türü bu birimin iş kaydında kullanılmaz")
        aciklama = _temiz(a.get("description"))
        if tur == "DIGER" and not aciklama:
            raise ServisGirdiHatasi("'Diğer' aksesuarda açıklama zorunlu")
        temiz.append({"kind": tur, "qty": int(a.get("qty") or 1), "description": aciklama})
    return temiz


def aksesuar_metni(liste: list[dict[str, Any]] | None) -> str | None:
    """Fiş için: "Batarya × 1, Şarj yuvası × 1, Bel çantası × 1"."""
    if not liste:
        return None
    from app.services.teknik_servis.atolye import AKSESUAR_ADLARI

    parcalar = []
    for a in liste:
        ad = a.get("description") if a["kind"] == "DIGER" else AKSESUAR_ADLARI.get(a["kind"])
        parcalar.append(f"{ad or a['kind']} × {a.get('qty', 1)}")
    return ", ".join(parcalar)


def uygula(
    satir: ServiceOrderSerial, degerler: dict[str, Any], birim: str | None = None
) -> list[str]:
    """Verilen alanları satıra yazar; değişen alan adlarını döner."""
    degisen: list[str] = []
    for alan in ALANLAR:
        if alan not in degerler:
            continue
        yeni = (
            _aksesuar_temiz(degerler[alan], birim, satir.aksesuarlar)
            if alan == "aksesuarlar"
            else _temiz(degerler[alan])
        )
        if alan == "cihaz_durumu" and yeni is not None and yeni not in CIHAZ_DURUMLARI:
            raise ServisGirdiHatasi(f"Bilinmeyen cihaz durumu: {yeni}")
        if getattr(satir, alan) != yeni:
            setattr(satir, alan, yeni)
            degisen.append(alan)
    return degisen


def acilista_yaz(
    satirlar: list[ServiceOrderSerial], bilgiler: list[dict[str, Any]], birim: str | None = None
) -> None:
    """Açılış gövdesindeki cihaz bilgilerini seriye göre eşleyip yazar.
    İşte olmayan seriye bilgi gönderilirse 400 (sessizce kaybolmasın)."""
    if not bilgiler:
        return
    norm = {s.seri_norm: s for s in satirlar}
    for b in bilgiler:
        satir = norm.get(normalize_seri(b["seri_no"]))
        if satir is None:
            raise ServisGirdiHatasi(f"Cihaz bilgisi işte olmayan seri için: {b['seri_no']}")
        uygula(satir, b, birim)


async def duzenle(
    db: AsyncSession,
    so: ServiceOrder,
    satir: ServiceOrderSerial,
    degerler: dict[str, Any],
    *,
    user: User,
    clock: Clock,
) -> list[str]:
    degisen = uygula(satir, degerler, so.birim)
    if degisen:
        satir.updated_by = user.id
        await gecmis.olay_yaz(
            db,
            so,
            "NOT",
            f"Cihaz bilgisi güncellendi: {satir.seri_no or 'serisi girilmemiş cihaz'}",
            user=user,
            clock=clock,
            veri={"seri_id": satir.id, "alanlar": degisen},
        )
        await db.flush()
    return degisen


def cikti(satir: ServiceOrderSerial) -> dict[str, Any]:
    """Personel ekranı için cihaz bilgisi (iş detayı)."""
    return {
        **{alan: getattr(satir, alan) for alan in ALANLAR},
        "cihaz_durumu_adi": DURUM_ADLARI.get(satir.cihaz_durumu or ""),
        "seri_bekliyor": satir.seri_no is None,
    }


# --- Seri girişi / düzeltme (2026-12-03) -------------------------------------------
# Toplu bakımda seri açılışta bilinmez; kapanışta personel girer. Rastgele
# girilmiş seri de aynı yoldan düzeltilir: SATIR AYNI KALIR (marka, model,
# şikâyet, aksesuar korunur), eski → yeni geçmişe yazılır.
SERI_DEGISMEZ_TURLER = ("PB", "ATOLYE")


async def seri_gir(
    db: AsyncSession,
    so: ServiceOrder,
    satir: ServiceOrderSerial,
    seri: str | None,
    *,
    user: User,
    clock: Clock,
) -> bool:
    """Cihaz satırının serisini yazar/düzeltir; değiştiyse True.

    Boş seri 400 (seri silinmez). PB/atölye işinde 409 (seri ekipman ya da
    atölye kabulünden gelir). Aynı işte aynı seri 400.
    """
    from sqlalchemy import select

    temiz = (seri or "").strip()
    if not temiz:
        raise ServisGirdiHatasi("Seri numarası boş olamaz")
    if len(temiz) > 200:
        raise ServisGirdiHatasi("Seri numarası en çok 200 karakter olabilir")
    if so.tur in SERI_DEGISMEZ_TURLER:
        from app.services.teknik_servis.kancalar import ServisHatasi

        raise ServisHatasi("Bu işte seri numarası buradan değiştirilemez")
    yeni_norm = normalize_seri(temiz)
    if satir.seri_no == temiz:
        return False
    cakisan = await db.scalar(
        select(ServiceOrderSerial.id).where(
            ServiceOrderSerial.service_order_id == so.id,
            ServiceOrderSerial.is_active.is_(True),
            ServiceOrderSerial.seri_norm == yeni_norm,
            ServiceOrderSerial.id != satir.id,
        )
    )
    if cakisan is not None:
        raise ServisGirdiHatasi(f"'{temiz}' bu işte başka bir cihazda zaten var")
    eski = satir.seri_no
    satir.seri_no = temiz
    satir.seri_norm = yeni_norm
    satir.updated_by = user.id
    so.updated_by = user.id
    await db.flush()
    await gecmis.olay_yaz(
        db,
        so,
        "SERI",
        f"Seri {'düzeltildi' if eski else 'girildi'}: {eski + ' → ' if eski else ''}{temiz}",
        user=user,
        clock=clock,
        veri={"seri_id": satir.id, "eski": eski, "yeni": temiz},
    )
    return True


async def seri_bekleyen_sayisi(db: AsyncSession, so: ServiceOrder) -> int:
    """Serisi girilmemiş ve seri şartı olan cihazlar (kapı dedektörü formlu
    cihazda seri şartı yok — 2026-12-03)."""
    from sqlalchemy import select

    from app.services.teknik_servis import seri_okutma
    from app.services.teknik_servis.servis_bakim_formu import seri_sarti_var_mi

    if await seri_okutma.cihazsiz_is(db, so):
        return 0
    satirlar = (
        await db.scalars(
            select(ServiceOrderSerial).where(
                ServiceOrderSerial.service_order_id == so.id,
                ServiceOrderSerial.is_active.is_(True),
                ServiceOrderSerial.seri_no.is_(None),
            )
        )
    ).all()
    return sum(1 for s in satirlar if seri_sarti_var_mi(s.bakim_formu))


async def kapanista_seri_dogrula(
    db: AsyncSession, so: ServiceOrder, hedef: str, kaynak: str
) -> None:
    """`durum_dogrula`: serisi girilmemiş cihaz varken iş tamamlanamaz/kapatılamaz
    (2026-12-03 sahip kararı: "kapanışta seri numarası olmadan kapatmasın")."""
    if hedef not in ("TAMAMLANDI", "KAPATILDI"):
        return
    eksik = await seri_bekleyen_sayisi(db, so)
    if eksik:
        from app.services.teknik_servis.kancalar import ServisHatasi

        raise ServisHatasi(
            f"{eksik} cihazın seri numarası girilmedi; kapanıştan önce serileri girin"
        )


from app.services.teknik_servis import kancalar as _kancalar  # noqa: E402

_kancalar.kaydet("durum_dogrula", kapanista_seri_dogrula)


def musteri_ciktisi(satir: ServiceOrderSerial) -> dict[str, Any]:
    """Müşteri belgesi için: yalnız durum ve onarım (not/şikâyet YOK)."""
    return {
        "seri_no": satir.seri_no or "—",
        "marka_model": " ".join(x for x in (satir.marka, satir.model) if x) or None,
        "cihaz_tipi": satir.cihaz_tipi,
        "cihaz_durumu": DURUM_ADLARI.get(satir.cihaz_durumu or ""),
        "cihaz_durumu_aciklama": satir.cihaz_durumu_aciklama,
        "onarim_bilgisi": satir.onarim_bilgisi,
        "aksesuarlar": aksesuar_metni(satir.aksesuarlar),
    }


async def cihaz_tipleri(db: AsyncSession, birimler: frozenset[str] | None) -> list[str]:
    """Birimin cihaz tipi önerileri: sabit liste + o birimde daha önce elle
    yazılanlar (büyük/küçük harf farkı tek kayıt, ilk yazım kalır)."""
    from sqlalchemy import select

    from app.models import ServiceOrder
    from app.services.normalize import tr_normkey

    sabit = [
        t for b in sorted(birimler or BIRIM_CIHAZ_TIPLERI) for t in BIRIM_CIHAZ_TIPLERI.get(b, ())
    ]
    stmt = (
        select(ServiceOrderSerial.cihaz_tipi)
        .join(ServiceOrder, ServiceOrder.id == ServiceOrderSerial.service_order_id)
        .where(ServiceOrderSerial.cihaz_tipi.is_not(None))
        .distinct()
        .limit(CIHAZ_TIPI_ONERI_SINIRI)
    )
    if birimler is not None:
        stmt = stmt.where(ServiceOrder.birim.in_(sorted(birimler)))
    kullanilan = sorted((await db.scalars(stmt)).all(), key=str.casefold)
    sonuc: dict[str, str] = {}
    for t in [*sabit, *kullanilan]:
        t = _temiz(t)
        if t:
            sonuc.setdefault(tr_normkey(t), t)
    return list(sonuc.values())


async def marka_modelleri(
    db: AsyncSession, birimler: frozenset[str] | None = None
) -> list[dict[str, Any]]:
    """Açılış formundaki marka/model listesi (2026-11-30).

    Kaynak: ekipman kütüğündeki marka/modeller (`birimler` verilirse yalnız
    o birimlerin) ve atölye model listesi. Atölye listesi birimsizdir ama
    telsiz atölyesinindir: telsiz markaları (`ATOLYE_MARKALARI`, ör. HYTERA)
    yalnız Telekom birimlerinde, diğer markalar yalnız Telekom dışı birimlerde
    gelir (2026-12-03: Elektronik bakım formunda Hytera çıkıyordu). `None` =
    süzgeç yok. Büyük/küçük harf farkı tek kayıt sayılır; ilk görülen yazım
    kalır. Listede olmayan ekranda "Diğer" ile elle girilir."""
    from sqlalchemy import select

    from app.models.servis_atolye import ATOLYE_MARKALARI, AtolyeModeli
    from app.models.servis_ekipman import ServiceEquipment
    from app.services.normalize import tr_normkey

    stmt = (
        select(ServiceEquipment.brand, ServiceEquipment.model)
        .where(ServiceEquipment.brand.is_not(None), ServiceEquipment.is_deleted.is_(False))
        .distinct()
    )
    if birimler is not None:
        stmt = stmt.where(ServiceEquipment.birim.in_(sorted(birimler)))
    ciftler = list((await db.execute(stmt)).all())
    telsiz = {tr_normkey(m) for m in ATOLYE_MARKALARI if m != "DIGER"}
    telsiz_birimi = birimler is None or bool(birimler & TELSIZ_BIRIMLERI)
    diger_birim = birimler is None or bool(birimler - TELSIZ_BIRIMLERI)
    for marka, model in (await db.execute(select(AtolyeModeli.marka, AtolyeModeli.model))).all():
        telsiz_mi = tr_normkey(marka or "") in telsiz
        if (telsiz_mi and telsiz_birimi) or (not telsiz_mi and diger_birim):
            ciftler.append((marka, model))

    markalar: dict[str, dict[str, Any]] = {}
    for marka, model in ciftler:
        marka = _temiz(marka)
        if not marka or tr_normkey(marka) == "diger":
            continue
        m = markalar.setdefault(tr_normkey(marka), {"marka": marka, "modeller": {}})
        model = _temiz(model)
        if model:
            m["modeller"].setdefault(tr_normkey(model), model)
    return [
        {"marka": m["marka"], "modeller": sorted(m["modeller"].values(), key=str.casefold)}
        for m in sorted(markalar.values(), key=lambda x: x["marka"].casefold())
    ]
