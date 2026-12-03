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

from typing import TYPE_CHECKING, Any

from app.models.teknik_servis import CIHAZ_DURUMLARI, ServiceOrderSerial
from app.services.normalize import normalize_seri
from app.services.teknik_servis import gecmis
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
)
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


def _aksesuar_temiz(liste: Any) -> list[dict[str, Any]] | None:
    """Aksesuar listesini doğrular ve sadeleştirir; boş liste → None."""
    if not liste:
        return None
    from app.models.servis_atolye import AKSESUAR_TURLERI

    temiz: list[dict[str, Any]] = []
    for a in liste:
        tur = a.get("kind")
        if tur not in AKSESUAR_TURLERI:
            raise ServisGirdiHatasi(f"Bilinmeyen aksesuar türü: {tur}")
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


def uygula(satir: ServiceOrderSerial, degerler: dict[str, Any]) -> list[str]:
    """Verilen alanları satıra yazar; değişen alan adlarını döner."""
    degisen: list[str] = []
    for alan in ALANLAR:
        if alan not in degerler:
            continue
        yeni = _aksesuar_temiz(degerler[alan]) if alan == "aksesuarlar" else _temiz(degerler[alan])
        if alan == "cihaz_durumu" and yeni is not None and yeni not in CIHAZ_DURUMLARI:
            raise ServisGirdiHatasi(f"Bilinmeyen cihaz durumu: {yeni}")
        if getattr(satir, alan) != yeni:
            setattr(satir, alan, yeni)
            degisen.append(alan)
    return degisen


def acilista_yaz(satirlar: list[ServiceOrderSerial], bilgiler: list[dict[str, Any]]) -> None:
    """Açılış gövdesindeki cihaz bilgilerini seriye göre eşleyip yazar.
    İşte olmayan seriye bilgi gönderilirse 400 (sessizce kaybolmasın)."""
    if not bilgiler:
        return
    norm = {s.seri_norm: s for s in satirlar}
    for b in bilgiler:
        satir = norm.get(normalize_seri(b["seri_no"]))
        if satir is None:
            raise ServisGirdiHatasi(f"Cihaz bilgisi işte olmayan seri için: {b['seri_no']}")
        uygula(satir, b)


async def duzenle(
    db: AsyncSession,
    so: ServiceOrder,
    satir: ServiceOrderSerial,
    degerler: dict[str, Any],
    *,
    user: User,
    clock: Clock,
) -> list[str]:
    degisen = uygula(satir, degerler)
    if degisen:
        satir.updated_by = user.id
        await gecmis.olay_yaz(
            db,
            so,
            "NOT",
            f"Cihaz bilgisi güncellendi: {satir.seri_no}",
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
    }


def musteri_ciktisi(satir: ServiceOrderSerial) -> dict[str, Any]:
    """Müşteri belgesi için: yalnız durum ve onarım (not/şikâyet YOK)."""
    return {
        "seri_no": satir.seri_no,
        "marka_model": " ".join(x for x in (satir.marka, satir.model) if x) or None,
        "cihaz_durumu": DURUM_ADLARI.get(satir.cihaz_durumu or ""),
        "cihaz_durumu_aciklama": satir.cihaz_durumu_aciklama,
        "onarim_bilgisi": satir.onarim_bilgisi,
        "aksesuarlar": aksesuar_metni(satir.aksesuarlar),
    }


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
