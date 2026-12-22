"""Cihaz başına Servis Bakım Formu (Denge PR.07-FR.08; 2026-12-03 sahip kararı).

Maddeler Denge'nin kâğıt "Servis Bakım Formu"ndan AYNEN alındı
(`kaynak/is_analizi_2026-11-04/Dijital_Servis_Formlari.pdf`, ör. sıra 000186):
X-Ray için 13 başlık + alt maddeler + üç ölçüm, kapı tipi metal dedektör için
14 madde. Planlı bakım (PB) formu ayrıdır (`bakim_formu`, sözleşme kalemi);
bu form ekrandan açılan Bakım işindeki HER cihaz için doldurulur.

Form `service_order_serials.bakim_formu` (JSONB) içinde tutulur:
`{"sablon", "maddeler": {kod: {"sonuc", "deger"?}}, "not"?, "dolduran_id",
"doldurma_at"}`. Şablon cihaz satırı açılırken atanır; şablonu olan cihazın
formu eksikse iş tamamlanamaz (`kapanis_dogrula`). Eski kayıtlarda form yok,
kural yalnız şablonu atanmış cihazlara uygulanır.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.clock import Clock
    from app.models import ServiceOrder, ServiceOrderSerial, User


@dataclass(frozen=True)
class Madde:
    kod: str
    etiket: str
    baslik: bool = False  # numaralı ana başlık (alt maddeleri izler)
    olcum: bool = False  # değer yazılır (ör. "140 kV / 0.7 mA")


def _m(kod: str, etiket: str, *, baslik: bool = False, olcum: bool = False) -> Madde:
    return Madde(kod, etiket, baslik, olcum)


SABLON_ADLARI = {"KAPI_DEDEKTORU": "Kapı tipi metal dedektör", "XRAY": "X-Ray cihazı"}

SABLONLAR: dict[str, tuple[Madde, ...]] = {
    "XRAY": (
        _m("X01", "1- Bakım Öncesi Genel Kontrol", baslik=True),
        _m("X02", "2- Genel Temizlik", baslik=True),
        _m("X02A", "PC Kasası Genel Temizliği"),
        _m("X02B", "Alt Kasa Genel Temizliği"),
        _m("X02C", "Konveyör Motorunun Alt Kısım Temizliği"),
        _m("X02D", "Roller Bant Temizliği"),
        _m("X02E", "İç Kasa ve Dış Kasa Temizliği"),
        _m("X02F", "Soğutma Fanları Temizliği"),
        _m("X03", "3- Tünel Perdelerin Giriş-Çıkış Ayar Kontrolü", baslik=True),
        _m("X04", "4- Kontrol Klavye Testi", baslik=True),
        _m("X05", "5- Uyarı Işıkları Kontrolü", baslik=True),
        _m("X06", "6- Acil Stop Buton Testi", baslik=True),
        _m("X07", "7- Besleme Sistemi Testi", baslik=True),
        # Voltaj/besleme değerleri zorunlu ölçüm (2026-12-03 sahip kararı).
        _m("X07A", "Voltaj Değerleri (AC)", olcum=True),
        _m("X07B", "Topraklama-Nötr Ölçümü", olcum=True),
        _m("X07C", "Dedektör Besleme Kartı (DC15/DC12/DC5)", olcum=True),
        _m("X07D", "Jeneratör Beslemesi (60V/48V/52V)", olcum=True),
        _m("X07E", "Şebeke Voltaj Kontrolü", olcum=True),
        _m("X07F", "Jeneratör kV/mA", olcum=True),
        _m("X07G", "Azami Penetrasyon (mm)", olcum=True),
        _m("X07H", "Azami Çözünürlük (AWG)", olcum=True),
        _m("X07I", "Konveyör Motor Besleme Kontrolü"),
        _m("X07J", "Adaptör ve Kompanent Kontrolü"),
        _m("X07K", "Klavye Testi"),
        _m("X08", "8- Konveyör Motor Kontrolü", baslik=True),
        _m("X08A", "Motor Çalışma Sesi Kontrolü"),
        _m("X08B", "Motor Yüzeyinde Sıvı Kontrolü"),
        _m("X08C", "Motor Bant Kenarı Uzaklık Testi"),
        _m("X08D", "Bant Gerginliği Kontrolü"),
        _m("X08E", "Bant Sistemindeki Avare Merdane Kontrolü"),
        _m("X09", "9- Yazılım Kontrolü", baslik=True),
        _m("X09A", "Yazılım Sürüm Numarası"),
        _m("X09B", "Arşiv Hafıza Kontrolü"),
        _m("X09C", "TAEK ve Lisans Geçerlilik Süresi"),
        _m("X10", "10- Radyasyon Ölçümü", baslik=True),
        _m("X10A", "Dozimetre Doz Oranı – Yan Paneller"),
        _m("X10B", "Dozimetre Doz Oranı – Tünel İçi"),
        _m("X10C", "Jeneratör Yağ Kaçak Kontrolü"),
        _m("X10D", "Jeneratör Ses Kontrolü"),
        _m("X11", "11- Dahili ve Harici Kabloların Hasar Kontrolü", baslik=True),
        _m("X12", "12- Sistem Genel Çalışması ve İzolasyon Kontrolü", baslik=True),
        _m("X13", "13- Bakım Sonrası Genel Kontrol / Teslim", baslik=True),
    ),
    "KAPI_DEDEKTORU": (
        _m("K01", "1- Cihazların Yan Panel ve Vidalarının Kontrolleri", baslik=True),
        _m("K02", "2- Kırık Veya Darbeli Ekipman Kontrolleri", baslik=True),
        _m("K03", "3- Elektrik Ve Elektronik Modül Kontrolleri", baslik=True),
        _m("K04", "4- Bağlantı Soketleri Kontrolleri", baslik=True),
        _m("K05", "5- Güç Kaynağının AC Bağlantı Kontrolü", baslik=True),
        _m("K06", "6- Dedektörün Sabit / Dengeli Durma Kontrolü", baslik=True),
        _m("K07", "7- Enerji Kablolarının Kontrolü", baslik=True),
        _m("K08", "8- Kontrol Modülü İçinin Basınçlı Hava İle Temizlenmesi", baslik=True),
        _m("K09", "9- Cihazın Açılışındaki Testlerin Kontrolü", baslik=True),
        _m("K10", "10- Yönlendirme Işıklarının Kontrolü", baslik=True),
        _m("K11", "11- Kontrol Paneli Üzerindeki Işıkların Kontrolü", baslik=True),
        _m("K12", "12- Kontrol Paneli Üzerindeki Sayaçların Kontrolü", baslik=True),
        _m("K13", "13- FAA Testleri", baslik=True),
        _m("K14", "14- Çıkıştaki Işıkların Noktasal Tespit Kontrolü", baslik=True),
    ),
}
SONUCLAR = {"UYGUN": "Uygun", "UYGUNSUZ": "Uygun değil", "YAPILMADI": "Yapılmadı"}
XRAY_IPUCLARI = (
    "X-RAY",
    "XRAY",
    "X RAY",
    "RAPISCAN",
    "HEIMANN",
    "SMITHS",
    "NUCTECH",
    "ASTROPHYSICS",
)
# X-Ray tünel ölçüsünü gösteren model numaraları (2026-12-03 sahip: "100100,
# 5030, 6040 X-Ray formu"); ör. POWERGUARD 100100 PLUS, SC-5030A, 6040.
XRAY_MODEL_OLCULERI = ("5030", "6040", "6550", "8065", "10080", "100100", "150180")


def sablon_tahmin(marka: str | None, model: str | None) -> str:
    """Marka/modelden form türü (değiştirilebilir): X-Ray markası ya da tünel
    ölçülü model numarası (5030, 6040, 100100 …) → XRAY; diğerleri kapı dedektörü."""
    metin = f"{marka or ''} {model or ''}".upper()
    rakamlar = "".join(c if c.isdigit() else " " for c in metin).split()
    if any(i in metin for i in XRAY_IPUCLARI) or any(r in XRAY_MODEL_OLCULERI for r in rakamlar):
        return "XRAY"
    return "KAPI_DEDEKTORU"


def sablon_dogrula(sablon: str | None) -> str | None:
    if sablon is None:
        return None
    if sablon not in SABLONLAR:
        raise ServisGirdiHatasi(f"Bilinmeyen bakım formu türü: {sablon}")
    return sablon


# --- Cihaz türü kataloğu (Güvenlik bakım açılışı, 2026-12-03) -------------------
# Türler Denge fiyat listesinin bölümleri; X-Ray ve kapı dedektörü madde formu
# alır, diğerlerinde form YOK (yalnız cihaz notu — sahip kararı).
CIHAZ_TURLERI = {
    "XRAY": "X-Ray",
    "KAPI_DEDEKTORU": "Kapı dedektörü",
    "EL_DEDEKTORU": "El dedektörü",
    "ARAC_ALTI": "Araç altı kontrol",
    "BOMBA_DEDEKTORU": "Bomba dedektörü",
    "DIGER": "Diğer",
}
FORMLU_TURLER = ("XRAY", "KAPI_DEDEKTORU")
# Fiyat listesi 2025 (Güvenlik) modelleri: (tür, marka, model).
# 2026-12-22 sahip isteği: GARRETT, CEIA ve HIKVISION da seçilir (modeller
# üreticilerin ürün sayfalarından). Listede olmayan model ekranda elle yazılır.
CIHAZ_KATALOGU: tuple[tuple[str, str, str], ...] = (
    *(
        ("XRAY", "POWERGUARD", m)
        for m in (
            "5030 A PLUS", "5030 C PLUS", "6040 PLUS", "6550 PLUS", "8065 PLUS", "10080 PLUS",
            "100100 PLUS", "150150 PLUS", "AT5030 A", "SC5030 A", "SC 5030 C",
            "SC6040 A (80 KV)", "SC6040", "SC6550 A (80 KV)", "SC6550", "SC8065", "SC10080",
            "SC100100",
        )
    ),
    *(
        ("XRAY", "DAHUA", m)
        for m in ("PG&DH 5030 AC", "PG&DH 5030 A", "PG&DH 5030 C", "PG&DH 6040",
                  "PG&DH 6550 A", "PG&DH 6550", "PG&DH 8065", "PG&DH 100100")
    ),
    *(
        ("KAPI_DEDEKTORU", "DAHUA", m)
        for m in ("PG&DH D106", "PG&DH D109", "PG&DH D118", "PG&DH D733")
    ),
    *(
        ("KAPI_DEDEKTORU", "POWERGUARD", m)
        for m in ("PG-2000 KING", "PG-3000 KING", "PG-4000 KING", "PG-9001", "PG 1800 WP")
    ),
    *(
        ("KAPI_DEDEKTORU", "CEIA", m)
        for m in ("HI-PE", "HI-PE PLUS", "PMD2 PLUS", "PMD2 PLUS ELLIPTIC", "SMD600 PLUS",
                  "SMD601 PLUS", "OPENGATE")
    ),
    *(("KAPI_DEDEKTORU", "GARRETT", m) for m in ("PD 6500i", "MZ 6100", "PARAGON")),
    *(
        ("KAPI_DEDEKTORU", "HIKVISION", m)
        for m in ("ISD-SMG1118L", "ISD-SMG1112L", "ISD-SMG212L", "ISD-SMG318LT-D", "NP-SG118")
    ),
    *(
        ("XRAY", "HIKVISION", m)
        for m in ("ISD-SC5030SA-2CL", "ISD-SC5030SA-ECL", "ISD-SC5030S-2CVL",
                  "ISD-SC5030S-H2CVL", "ISD-SC6550D-4CVL", "ISD-SC100100S-4CVL",
                  "ISD-SC100100D-4CVL")
    ),
    *(
        ("EL_DEDEKTORU", "GARRETT", m)
        for m in ("SUPER SCANNER", "SUPER SCANNER V", "SUPERWAND", "THD TACTICAL")
    ),
    *(("EL_DEDEKTORU", "CEIA", m) for m in ("PD240", "PD140E", "PD140N")),
    ("EL_DEDEKTORU", "POWERGUARD", "PD-900"),
    ("EL_DEDEKTORU", "DAHUA", "DH&PG - H001"),
    ("EL_DEDEKTORU", "DAHUA", "DH&PG - H002"),
    ("ARAC_ALTI", "POWERGUARD", "ATS-1000"),
    ("ARAC_ALTI", "POWERGUARD", "ATS-2000"),
    ("BOMBA_DEDEKTORU", "POWERGUARD", "HD-300"),
    ("BOMBA_DEDEKTORU", "POWERGUARD", "E2008 PLUS"),
)  # fmt: skip


def katalog() -> dict[str, Any]:
    return {
        "turler": [
            {"kod": k, "ad": a, "formlu": k in FORMLU_TURLER} for k, a in CIHAZ_TURLERI.items()
        ],
        "modeller": [{"tur": t, "marka": m, "model": mo} for t, m, mo in CIHAZ_KATALOGU],
    }


def cihaz_turu(form: dict[str, Any] | None) -> str | None:
    if not form:
        return None
    return form.get("cihaz_turu") or form.get("sablon")


def seri_sarti_var_mi(form: dict[str, Any] | None) -> bool:
    """Kapanışta seri şartı (2026-12-03): Güvenlik bakımında yalnız X-Ray'de
    ("kapı dedektörlerinin hepsinin seri numarası yok"); bakım formu olmayan
    (başka işteki) serisiz cihazda şart sürer."""
    if not form:
        return True
    return cihaz_turu(form) == "XRAY"


def bos_form(sablon: str | None, tur: str | None = None) -> dict[str, Any]:
    """Cihazın form kaydı; formsuz türde `sablon` None (yalnız tür ve not)."""
    return {"sablon": sablon, "cihaz_turu": tur or sablon, "maddeler": {}}


def tamam_mi(form: dict[str, Any] | None) -> bool:
    """Bütün maddeler cevaplı mı (ölçüm maddesinde değer de)?"""
    if not form:
        return True
    maddeler = form.get("maddeler") or {}
    for m in SABLONLAR.get(form.get("sablon", ""), ()):
        cevap = maddeler.get(m.kod) or {}
        if cevap.get("sonuc") not in SONUCLAR:
            return False
        # Ölçüm maddesi yapıldıysa (uygun ya da değil) değer zorunlu.
        if m.olcum and cevap.get("sonuc") != "YAPILMADI" and not (cevap.get("deger") or "").strip():
            return False
    return True


def sozluk() -> dict[str, Any]:
    """Form-verileri için şablonlar (ekran çizimi)."""
    return {
        "sablonlar": [
            {
                "kod": kod,
                "ad": SABLON_ADLARI[kod],
                "maddeler": [
                    {"kod": m.kod, "etiket": m.etiket, "baslik": m.baslik, "olcum": m.olcum}
                    for m in maddeler
                ],
            }
            for kod, maddeler in SABLONLAR.items()
        ],
        "sonuclar": [{"kod": k, "ad": a} for k, a in SONUCLAR.items()],
    }


def _temiz_form(sablon: str, maddeler: dict[str, Any], not_: str | None) -> dict[str, Any]:
    kodlar = {m.kod: m for m in SABLONLAR[sablon]}
    temiz: dict[str, Any] = {}
    for kod, cevap in (maddeler or {}).items():
        if kod not in kodlar:
            raise ServisGirdiHatasi(f"Bu formda olmayan madde: {kod}")
        sonuc = (cevap or {}).get("sonuc")
        if sonuc is None:
            continue
        if sonuc not in SONUCLAR:
            raise ServisGirdiHatasi(f"Bilinmeyen sonuç: {sonuc}")
        satir: dict[str, Any] = {"sonuc": sonuc}
        deger = ((cevap or {}).get("deger") or "").strip()[:60]
        if deger:
            satir["deger"] = deger
        temiz[kod] = satir
    form: dict[str, Any] = {"sablon": sablon, "maddeler": temiz}
    if not_ and not_.strip():
        form["not"] = not_.strip()[:1000]
    return form


async def kaydet(
    db: AsyncSession,
    so: ServiceOrder,
    satir: ServiceOrderSerial,
    *,
    sablon: str,
    maddeler: dict[str, Any],
    not_: str | None,
    ayni_modele: bool,
    user: User,
    clock: Clock,
) -> list[int]:
    """Cihazın formunu yazar; `ayni_modele` ise aynı marka/modeldeki diğer
    cihazlara da (formu olsun olmasın) aynı cevaplar yazılır. Yazılan satır
    kimlikleri döner. Kapalı/iptal işte 409 (çağıran denetler)."""
    from sqlalchemy import select

    from app.models import ServiceOrderSerial
    from app.services.teknik_servis import gecmis

    sablon_dogrula(sablon)
    form = _temiz_form(sablon, maddeler, not_)
    form["cihaz_turu"] = sablon
    form["dolduran_id"] = user.id
    form["doldurma_at"] = clock.now().isoformat()
    hedefler = [satir]
    if ayni_modele:
        digerleri = (
            await db.scalars(
                select(ServiceOrderSerial).where(
                    ServiceOrderSerial.service_order_id == so.id,
                    ServiceOrderSerial.is_active.is_(True),
                    ServiceOrderSerial.id != satir.id,
                    ServiceOrderSerial.marka.is_not_distinct_from(satir.marka),
                    ServiceOrderSerial.model.is_not_distinct_from(satir.model),
                )
            )
        ).all()
        hedefler.extend(digerleri)
    for h in hedefler:
        h.bakim_formu = dict(form)
        h.updated_by = user.id
    await db.flush()
    await gecmis.olay_yaz(
        db,
        so,
        "NOT",
        f"Bakım formu dolduruldu: {len(hedefler)} cihaz ({SABLON_ADLARI[sablon]})",
        user=user,
        clock=clock,
        veri={"seri_idler": [h.id for h in hedefler], "tamam": tamam_mi(form)},
    )
    return [h.id for h in hedefler]


async def kapanis_dogrula(db: AsyncSession, so: ServiceOrder, hedef: str, kaynak: str) -> None:
    """`durum_dogrula`: bakım formu atanmış cihazın formu eksikse iş tamamlanamaz."""
    if hedef not in ("TAMAMLANDI", "KAPATILDI"):
        return
    from sqlalchemy import select

    from app.models import ServiceOrderSerial

    satirlar = (
        await db.scalars(
            select(ServiceOrderSerial).where(
                ServiceOrderSerial.service_order_id == so.id,
                ServiceOrderSerial.is_active.is_(True),
                ServiceOrderSerial.bakim_formu.is_not(None),
            )
        )
    ).all()
    eksik = sum(1 for s in satirlar if not tamam_mi(s.bakim_formu))
    if eksik:
        raise ServisHatasi(f"{eksik} cihazın bakım formu doldurulmadı; kapanıştan önce doldurun")


from app.services.teknik_servis import kancalar as _kancalar  # noqa: E402

_kancalar.kaydet("durum_dogrula", kapanis_dogrula)
