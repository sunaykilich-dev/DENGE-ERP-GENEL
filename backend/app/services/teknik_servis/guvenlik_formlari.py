"""Güvenlik Sistemleri çıktıları: Teknik Servis Formu ve Servis Bakım Formu (2026-12-03).

Sahip kararı: Güvenlik işinde onarım/bakım fişi ve genel servis formu yerine
Denge'nin kâğıt formları (PR.07-FR.08) sistemde doldurulur ve aynı düzende
basılır; formdaki numara iş emri numarasıdır (`so_no`, 2026-12-04). Diğer birimlerin
çıktıları değişmez.

* **Teknik Servis Formu** (bakım dışı işler): servis türü kutuları, saatler,
  yapılan işlem, sonuç ve not `service_orders.teknik_servis_formu`'na yazılır.
  Boş alanlar işten önerilir (tür → kutu, sonuç → sonuç, süre kaydı → saat).
  Firma, adres, vergi, yetkili, ürün (marka-model/seri), kullanılan parça,
  ekip ve imza işten gelir.
* **Servis Bakım Formu** (Bakım işleri): cihaz başına doldurulan form
  (`servis_bakim_formu`) basılır.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select

from app.models import Account, ServiceOrder
from app.services.teknik_servis import servis_bakim_formu as sbf
from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi
from app.services.teknik_servis.yerel_zaman import YEREL, yerel_bugun

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.clock import Clock
    from app.models import User

FORMLU_BIRIM = "GUVENLIK"
BAKIM_TURLERI = ("PLANSIZ_BAKIM", "PB")

# 2026-12-04 sahip kararı: Güvenlik'te gereksiz olan KİRALAMA ve NAKLİYE kutuları kaldırıldı.
SERVIS_TURLERI = {
    "GARANTI": "GARANTİ",
    "GARANTI_DISI": "GARANTİ DIŞI",
    "BAKIM": "BAKIM",
    "SOZLESMELI": "SÖZLEŞMELİ",
    "KESIF": "KEŞİF",
    "KURULUM": "KURULUM",
    "MERKEZ_SERVIS": "MERKEZ SERVİS",
    "YEDEK_PARCA": "YEDEK PARÇA",
    "DIGER": "DİĞER",
}
SONUCLAR = {
    "TAMAMLANDI": "TAMAMLANDI",
    "TEKRAR_GIDILECEK": "TEKRAR GİDİLECEK",
    "TEKLIF_CEKILECEK": "TEKLİF ÇEKİLECEK",
    "SERVISE_ALINDI": "SERVİSE ALINDI",
    "SERVIS_IPTAL": "SERVİS İPTAL",
}
_TUR_ONERISI = {
    "PLANSIZ_BAKIM": "BAKIM",
    "PB": "BAKIM",
    "KESIF": "KESIF",
    "KURULUM": "KURULUM",
    "ATOLYE": "MERKEZ_SERVIS",
}
_SONUC_ONERISI = {
    "COZULDU": "TAMAMLANDI",
    "TEKRAR_GIDILECEK": "TEKRAR_GIDILECEK",
    "TEKLIF_SUNULACAK": "TEKLIF_CEKILECEK",
}
ALT_NOT = (
    "SERVİS HİZMET SÜRESİ EN FAZLA 20 İŞ GÜNÜDÜR, SERVİS HİZMET SÜRESİNE MÜTEAKİBEN "
    "90 GÜN İÇERİSİNDE ALINMAYAN ÜRÜNLERDEN FİRMAMIZ SORUMLU DEĞİLDİR."
)
FORM_KODU = "PR.07-FR.08/00"


def formlu_mu(so: ServiceOrder) -> bool:
    return so.birim == FORMLU_BIRIM


def bakim_mi(so: ServiceOrder) -> bool:
    return so.tur in BAKIM_TURLERI


def _saat(deger: str | None) -> str | None:
    deger = (deger or "").strip()
    if not deger:
        return None
    parca = deger.split(":")
    if len(parca) != 2 or not all(p.isdigit() for p in parca):
        raise ServisGirdiHatasi("Saat SS:DD biçiminde olmalı (ör. 09:30)")
    s, d = int(parca[0]), int(parca[1])
    if not (0 <= s < 24 and 0 <= d < 60):
        raise ServisGirdiHatasi("Geçersiz saat")
    return f"{s:02d}:{d:02d}"


async def _sure_saatleri(db: AsyncSession, so_id: int) -> tuple[str | None, str | None]:
    """Süre kayıtlarından ilk başlangıç ve son bitiş (yerel saat)."""
    from app.models import ServiceTimeEntry

    ilk, son = (
        await db.execute(
            select(
                func.min(ServiceTimeEntry.started_at), func.max(ServiceTimeEntry.ended_at)
            ).where(
                ServiceTimeEntry.service_order_id == so_id,
                ServiceTimeEntry.is_deleted.is_(False),
            )
        )
    ).one()
    bicim = lambda z: z.astimezone(YEREL).strftime("%H:%M") if z else None  # noqa: E731
    return bicim(ilk), bicim(son)


def _gecmis_yapilan(so: ServiceOrder) -> str | None:
    """Açık kalan geçmiş kayıtta sonuç yoktur; formlarda yazan işler basılır."""
    gidisler = _gidisler(so)
    if len(gidisler) == 1:
        return gidisler[0].get("yapilan")
    satirlar = []
    for i, g in enumerate(gidisler, start=1):
        if g.get("yapilan"):
            gun = ".".join(reversed((g.get("tarih") or "")[:10].split("-")))
            satirlar.append(f"{i}. gidiş {gun}: {g['yapilan']}")
    return "\n".join(satirlar) or None


def _gecmis_parcalar(so: ServiceOrder) -> list[dict[str, Any]]:
    """Kâğıt formda yazan parçalar (stok kaydı değildir)."""
    return [
        {"ad": p.get("parca") or "—", "miktar": p.get("adet") or "", "birim": ""}
        for p in (so.gecmis_bilgi or {}).get("parcalar") or []
    ]


def _seri_yazisi(so: ServiceOrder, s: Any) -> str:
    """Geçmiş kayıtta kesin okunamayan seri basılı formda da "(?)" ile gösterilir."""
    isaret = " (?)" if so.gecmis_bilgi and "kesin okunamadı" in (s.notlar or "") else ""
    return f"{s.seri_no}{isaret}" if s.seri_no else "—"


def _gidisler(so: ServiceOrder) -> list[dict[str, Any]]:
    """Geçmiş kaydın kâğıt formları; ERP'de açılmış işte boş."""
    return (so.gecmis_bilgi or {}).get("gidisler") or []


async def teknik_form(db: AsyncSession, so: ServiceOrder) -> dict[str, Any]:
    """Ekrana: kayıtlı alanlar + boşlar için öneriler (`oneri_*`)."""
    from app.services.teknik_servis import sonuc as sonuc_svc

    kayit = dict(so.teknik_servis_formu or {})
    gecerli = await sonuc_svc.gecerli_sonuc(db, so)
    bas, bit = await _sure_saatleri(db, so.id)
    if len(gidisler := _gidisler(so)) == 1:
        # Tek gidişli geçmiş kayıtta saat, kâğıt formda yazan saattir.
        bas = bas or gidisler[0].get("baslangic")
        bit = bit or gidisler[0].get("bitis")
    oneri_sonuc = None
    if so.status == "IPTAL":
        oneri_sonuc = "SERVIS_IPTAL"
    elif so.kategori == "ATOLYE":
        oneri_sonuc = "SERVISE_ALINDI"
    elif gecerli is not None:
        oneri_sonuc = _SONUC_ONERISI.get(gecerli.sonuc)
    return {
        "form_no": so.so_no,
        "servis_turleri": [t for t in kayit["servis_turleri"] if t in SERVIS_TURLERI]
        if "servis_turleri" in kayit
        else ([_TUR_ONERISI[so.tur]] if so.tur in _TUR_ONERISI else []),
        "baslangic_saati": kayit.get("baslangic_saati") or bas,
        "bitis_saati": kayit.get("bitis_saati") or bit,
        "yapilan_islem": kayit.get("yapilan_islem")
        or (gecerli.yapilan_islem if gecerli is not None else None)
        or _gecmis_yapilan(so),
        "sonuc": kayit.get("sonuc") or oneri_sonuc,
        "not": kayit.get("not"),
        "kayitli": bool(kayit),
    }


async def teknik_form_kaydet(
    db: AsyncSession, so: ServiceOrder, degerler: dict[str, Any], *, user: User, clock: Clock
) -> dict[str, Any]:
    from app.services.teknik_servis import gecmis

    if not formlu_mu(so):
        raise ServisHatasi("Teknik Servis Formu yalnız Güvenlik Sistemleri işinde doldurulur")
    if so.status in ("KAPATILDI",):
        raise ServisHatasi("Kapatılmış işte form değişmez")
    turler = list(dict.fromkeys(degerler.get("servis_turleri") or []))
    bilinmeyen = [t for t in turler if t not in SERVIS_TURLERI]
    if bilinmeyen:
        raise ServisGirdiHatasi(f"Bilinmeyen servis türü: {', '.join(bilinmeyen)}")
    sonuc = degerler.get("sonuc")
    if sonuc is not None and sonuc not in SONUCLAR:
        raise ServisGirdiHatasi(f"Bilinmeyen sonuç: {sonuc}")
    form = {
        "servis_turleri": turler,
        "baslangic_saati": _saat(degerler.get("baslangic_saati")),
        "bitis_saati": _saat(degerler.get("bitis_saati")),
        "yapilan_islem": (degerler.get("yapilan_islem") or "").strip()[:4000] or None,
        "sonuc": sonuc,
        "not": (degerler.get("not") or "").strip()[:2000] or None,
    }
    so.teknik_servis_formu = form
    so.updated_by = user.id
    await db.flush()
    await gecmis.olay_yaz(
        db, so, "NOT", "Teknik Servis Formu güncellendi", user=user, clock=clock,
        veri={"alanlar": sorted(k for k, v in form.items() if v)},
    )  # fmt: skip
    return await teknik_form(db, so)


async def _ortak(db: AsyncSession, so: ServiceOrder, clock: Clock) -> dict[str, Any]:
    from app.services.teknik_servis import onay

    bolum = await onay._is_bolumu(db, so)
    hesap = await db.get(Account, so.customer_id) if so.customer_id else None
    if so.completed_at or so.gecmis_bilgi:
        tarih = (so.completed_at or so.created_at).astimezone(YEREL).date()
    else:
        tarih = yerel_bugun(clock)
    return {
        "firma": await onay._firma(db),
        "s": bolum,
        "form_no": so.so_no,
        "tarih": tarih.strftime("%d.%m.%Y"),
        "vergi_dairesi": hesap.tax_office if hesap else None,
        "vergi_no": hesap.tax_no if hesap else None,
        "telefon": so.iletisim_telefon,
        "is_emri_veren": so.is_emri_veren,
        # Birden çok araçla gidilen geçmiş kayıtta plakaların tamamı ayrıntıda.
        "arac_plaka": (so.gecmis_bilgi or {}).get("plakalar") or so.arac_plaka,
        "gecmis": so.gecmis_bilgi is not None,
        "imzalayan": next(
            (g["imzalayan"] for g in _gidisler(so)[::-1] if g.get("imzalayan")), None
        ),
        "alt_not": ALT_NOT,
        "form_kodu": FORM_KODU,
    }


async def teknik_baglam(db: AsyncSession, so: ServiceOrder, clock: Clock) -> dict[str, Any]:
    from app.services.teknik_servis import is_emirleri, servis_fisleri

    if not formlu_mu(so):
        raise ServisHatasi("Teknik Servis Formu yalnız Güvenlik Sistemleri işinde basılır")
    ortak = await _ortak(db, so, clock)
    form = await teknik_form(db, so)
    seriler = await is_emirleri.aktif_seriler(db, so)
    # 2026-12-04 sahip kararı: formda işaret kutusu yok; servis türü ve sonuç
    # işten yazı olarak basılır (kayıtlı form değeri varsa o, yoksa işin türü).
    turler = [SERVIS_TURLERI[t] for t in form["servis_turleri"] if t in SERVIS_TURLERI]
    return {
        **ortak,
        "baslik": "TEKNİK SERVİS FORMU",
        "form": form,
        "servis_turu": ", ".join(turler) or is_emirleri.TUR_ADLARI.get(so.tur, so.tur),
        "sonuc": SONUCLAR.get(form["sonuc"] or "", None)
        or is_emirleri.DURUM_ADLARI.get(so.status, so.status),
        "urunler": [
            {
                "marka_model": " ".join(x for x in (s.marka, s.model) if x) or "—",
                "seri": _seri_yazisi(so, s),
            }
            for s in seriler
        ],
        "parcalar": (_gecmis_parcalar(so) or await servis_fisleri.parcalar(db, so.id))[:12],
    }


async def bakim_baglam(db: AsyncSession, so: ServiceOrder, clock: Clock) -> dict[str, Any]:
    from app.services.teknik_servis import is_emirleri

    if not formlu_mu(so):
        raise ServisHatasi("Servis Bakım Formu yalnız Güvenlik Sistemleri işinde basılır")
    ortak = await _ortak(db, so, clock)
    form = await teknik_form(db, so)
    cihazlar = []
    for i, s in enumerate(await is_emirleri.aktif_seriler(db, so), start=1):
        kayit = s.bakim_formu or {}
        sablon = kayit.get("sablon")
        cevaplar = kayit.get("maddeler") or {}
        cihazlar.append(
            {
                "sira": i,
                "marka_model": " ".join(x for x in (s.marka, s.model) if x) or "—",
                "seri": _seri_yazisi(so, s),
                "sablon": sbf.SABLON_ADLARI.get(sbf.cihaz_turu(kayit) or "")
                or sbf.CIHAZ_TURLERI.get(sbf.cihaz_turu(kayit) or ""),
                "not": kayit.get("not"),
                "maddeler": [
                    {
                        "etiket": m.etiket,
                        "baslik": m.baslik,
                        "isaret": {"UYGUN": "✓", "UYGUNSUZ": "✗", "YAPILMADI": "—"}.get(
                            (cevaplar.get(m.kod) or {}).get("sonuc"), ""
                        ),
                        "deger": (cevaplar.get(m.kod) or {}).get("deger"),
                    }
                    for m in sbf.SABLONLAR.get(sablon, ())
                ],
            }
        )
    return {
        **ortak,
        "baslik": "SERVİS BAKIM FORMU",
        "form": form,
        "cihazlar": cihazlar,
    }


async def pdf(db: AsyncSession, so: ServiceOrder, tur: str, clock: Clock) -> bytes:
    from app.services.pdf import pdf_uret_async

    if tur == "bakim":
        return await pdf_uret_async("servis_bakim_formu.html", **await bakim_baglam(db, so, clock))
    return await pdf_uret_async("teknik_servis_formu.html", **await teknik_baglam(db, so, clock))


def sozluk() -> dict[str, Any]:
    return {
        "servis_turleri": [{"kod": k, "ad": a} for k, a in SERVIS_TURLERI.items()],
        "sonuclar": [{"kod": k, "ad": a} for k, a in SONUCLAR.items()],
    }
