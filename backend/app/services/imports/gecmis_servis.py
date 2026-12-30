"""Geçmiş servis kayıtları profili: kâğıt servis formları → servis işleri.

Kaynak, formlardan hazırlanan çok sayfalı "Servis_Formlari_ERP_Aktarim.xlsx"
dosyasıdır ve OLDUĞU GİBİ yüklenir: "İşler" sayfasındaki her satır bir iştir;
"Gidişler (Formlar)", "Cihazlar" ve "Parçalar" sayfaları Servis No ile bağlanır.

Kurallar (KARARLAR 2026-12-29):
- Servis numarası dosyadaki numaradır (`2025-0001`: yıl + yıl içi sıra).
  Haberleşme işlerinin sırası ayrıdır ve önek alır (`H-2026-0001`).
- "Birim" sütunu yoksa ya da boşsa iş Güvenlik Sistemleri'nindir.
- KAPALI → KAPATILDI, kapanış formdaki tarih. AÇIK ve KONTROL EDİLECEK →
  PLANLAMADA; "Kararınız" sütununda "Kapat" yazıyorsa son gidiş tarihiyle
  KAPATILDI.
- Aynı arızanın bütün gidişleri tek iştir; gidişler `gecmis_bilgi`de durur.
- Mükerrer kontrolü iki katlıdır: (1) aynı form ikinci kez aktarılmaz (kaynak
  anahtarı ilk gidişin fotoğrafından gelir; servis numarası sonradan kaysa da
  değişmez). (2) ERP'de aynı seri ya da aynı müşteri için yakın tarihli iş
  varsa satır ÇAKIŞMA olur ve kullanıcı seçmedikçe açılmaz.
- `ERP_BASLANGICI` ve sonrasında açılan işler ERP'ye zaten girilmiş olabilir;
  onlar da çakışmadır.
- Müşteri uydurulmaz: kesin eşleşme yoksa iş formdaki adla açılır.
- Kesin okunamayan seri numarası kütükteki cihaza BAĞLANMAZ, notla yazılır.
- Kapalı işe teknisyenler tayin edilir; açık işe EDİLMEZ (eski işler
  teknisyenin iş listesine düşmesin). Adlar her durumda gidişte yazılıdır.
- Stok, fatura, bildirim ve SLA etkisi yoktur (`sla_kaynak=GECIS`).
"""

import hashlib
import json
import re
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.migration import servis_goc
from app.models import Account, ServiceOrder, ServiceOrderAssignment, ServiceOrderSerial
from app.services.imports.cekirdek import DosyaHatasi, Okuma, Profil, SatirSonucu, Sutun
from app.services.imports.servis_talep import ServisTalepProfili, plaka_coz
from app.services.normalize import clean_cell, normalize_seri, tr_normkey
from app.services.teknik_servis.is_emirleri import TUR_KURALLARI
from app.services.teknik_servis.veri_kalitesi import hesap_esleyici
from app.services.teknik_servis.yerel_zaman import yerel_gun

KAYNAK_ONEKI = "GecmisForm:"
VARSAYILAN_BIRIM = "GUVENLIK"
BIRIM_ESLEME = {
    "guvenlik": "GUVENLIK",
    "guvenlik sistemleri": "GUVENLIK",
    "haberlesme": "HABERLESME",
}
NO_ONEKI = {"GUVENLIK": "", "HABERLESME": "H-"}
ERP_BASLANGICI = date(2026, 12, 1)
MUSTERI_YAKINLIK_GUN = 10
SERI_YAKINLIK_GUN = 30
SUPHELI_NOTU = "Seri no formdan kesin okunamadı; kontrol edin."

TUR_ESLEME = {
    "periyodik bakim": "PLANSIZ_BAKIM",
    "ariza / onarim": "ARIZA",
    "kurulum / teslim": "KURULUM",
    "iade / sokum": "DEMONTAJ",
    "egitim": "DESTEK",
    "destek": "DESTEK",
    "bakim": "PLANSIZ_BAKIM",
    "ariza": "ARIZA",
    "kurulum": "KURULUM",
    "demontaj": "DEMONTAJ",
    "kesif": "KESIF",
    "programlama": "FREKANS_AYARLAMA",
}
DURUM_ESLEME = {
    "kapali": "KAPATILDI",
    "acik": "PLANLAMADA",
    "kontrol edilecek": "PLANLAMADA",
}
KARAR_KAPAT = {"kapat", "kapali", "kapatilsin"}
KARAR_ACIK = {"", "acik", "acik kalsin", "ac"}
CIHAZ_TIPLERI = {
    "x-ray": "X-Ray",
    "kmd": "Kapı dedektörü",
    "kapi": "Kapı dedektörü",
    "emd": "El dedektörü",
    "el": "El dedektörü",
}
# Formlarda geçen, model adından ayrılabilen markalar (uzun olan önce).
MARKALAR = (
    "Smiths Heimann",
    "Smiths Detection",
    "PowerGuard",
    "Power Guard",
    "Astrophysics",
    "Secustar",
    "Hikvision",
    "Motorola",
    "Rapiscan",
    "Heimann",
    "Elektrol",
    "Garrett",
    "Aselsan",
    "Secuda",
    "Hytera",
    "InHand",
    "Vertex",
    "Smiths",
    "Dahua",
    "Entel",
    "Ceia",
    "Icom",
)
_SERVIS_NO = re.compile(r"^(?P<onek>H-)?(?P<yil>20\d{2})-\d{4,}$")
_SORU = re.compile(r"\s*\(\?\)\s*$")
_TIP = re.compile(r"\s*\(([^()]*)\)\s*$")

_tablo = ServiceOrder.__table__.c
KONU_SINIRI = _tablo.konu.type.length
MUSTERI_SINIRI = _tablo.customer_name_raw.type.length
ILGILI_SINIRI = _tablo.iletisim_ad.type.length
TELEFON_SINIRI = _tablo.iletisim_telefon.type.length
VEREN_SINIRI = _tablo.is_emri_veren.type.length
MARKA_SINIRI = ServiceOrderSerial.__table__.c.marka.type.length
MODEL_SINIRI = ServiceOrderSerial.__table__.c.model.type.length
SERI_SINIRI = ServiceOrderSerial.__table__.c.seri_no.type.length

SUTUNLAR = (
    Sutun("no", ("Servis No",), zorunlu=True, aciklama="Yıl-sıra (2025-0001)."),
    Sutun("cari", ("Cari",), zorunlu=True),
    Sutun("yapilan", ("Yapılan İşler",), zorunlu=True, ham=True),
    Sutun("acilis", ("Açılış",), zorunlu=True, aciklama="İlk gidiş tarihi (GG.AA.YYYY)."),
    Sutun("durum", ("Durum",), zorunlu=True, aciklama="KAPALI / AÇIK / KONTROL EDİLECEK."),
    Sutun("tur", ("İş Türü",), zorunlu=True),
    Sutun("kapanis", ("Kapanış",)),
    Sutun("musteri_ham", ("Formdaki Müşteri Adı",)),
    Sutun("adres", ("Adres / Şube",)),
    Sutun("ilgili", ("İlgili Kişi", "Yetkili")),
    Sutun("telefon", ("İlgili Kişi Telefonu", "Yetkili Telefonu")),
    Sutun("ariza", ("Bildirilen Arıza",)),
    Sutun("teknisyenler", ("Teknisyenler",)),
    Sutun("veren", ("İş Emrini Veren",)),
    Sutun("plaka", ("Araç Plakası",)),
    Sutun("kalan", ("Kalan İş / Açıklama",)),
    Sutun("karar", ("Kararınız",), ham=True, aciklama="Kapat / Açık kalsın (boş = açık)."),
    Sutun("form_no", ("Form No",)),
    Sutun("kontrol", ("Kontrol Edilecek Bilgi",)),
    Sutun("birim", ("Birim",), aciklama="Güvenlik / Haberleşme (boş = Güvenlik)."),
)

GIDIS_ALANLARI = {
    "tarih": ("Tarih",),
    "baslangic": ("Başlangıç",),
    "bitis": ("Bitiş",),
    "form_no": ("Form No",),
    "teknisyenler": ("Teknisyen",),
    "imzalayan": ("Formu İmzalayan Müşteri",),
    "is_emri_veren": ("İş Emrini Veren",),
    "plaka": ("Araç Plakası",),
    "planlanan_is": ("İş Planında Yazan İş",),
    "yapilan": ("Yapılan İşlem",),
    "sonuc": ("Formdaki Sonuç",),
    "foto": ("Fotoğraf Adı",),
}
CIHAZ_ALANLARI = {
    "model": ("Marka / Model",),
    "seri": ("Seri No",),
    "supheli": ("Emin değil",),
}
PARCA_ALANLARI = {"parca": ("Parça",), "adet": ("Adet",)}


def gun_coz(deger: Any) -> date | None:
    """Tarih hücresi: gerçek tarih, `2025-01-31 00:00:00` ya da `31.01.2025`."""
    if isinstance(deger, datetime):
        return deger.date()
    if isinstance(deger, date):
        return deger
    metin = str(deger or "").strip()
    for bicim, uzunluk in (("%Y-%m-%d", 10), ("%d.%m.%Y", 10)):
        try:
            return datetime.strptime(metin[:uzunluk], bicim).date()
        except ValueError:
            continue
    return None


def _an(gun: date) -> datetime:
    """Formda saat yok: Türkiye öğlesi (gün hiçbir dilimde kaymaz)."""
    return datetime.combine(gun, time(9, 0), tzinfo=UTC)


def marka_model_ayir(ham: str) -> dict[str, str | None]:
    """ "Garrett PD 6500i (KMD)" → marka, model, cihaz tipi. Tanınmayan marka modelde kalır."""
    metin, tip = ham.strip(), None
    m = _TIP.search(metin)
    if m and tr_normkey(m.group(1)) in CIHAZ_TIPLERI:
        tip, metin = CIHAZ_TIPLERI[tr_normkey(m.group(1))], metin[: m.start()].strip()
    marka = next((x for x in MARKALAR if tr_normkey(metin).startswith(tr_normkey(x) + " ")), None)
    if marka:
        metin = metin[len(marka) :].strip()
    return {
        "marka": marka[:MARKA_SINIRI] if marka else None,
        "model": metin[:MODEL_SINIRI] or None,
        "cihaz_tipi": tip,
    }


def seri_ayikla(cihaz: dict[str, Any]) -> tuple[str, bool]:
    """Cihaz satırı → (seri no, şüpheli mi). Sondaki "(?)" işarettir, numara değildir."""
    ham = clean_cell(cihaz.get("seri"))
    temiz = _SORU.sub("", ham).strip()
    supheli = bool(cihaz.get("supheli")) or "?" in ham
    return (temiz if seri_mi(temiz) else ""), supheli


def seri_mi(ham: str) -> bool:
    """ "—", "KMD", "seri yok" seri değildir; en az bir rakam ve üç karakter ister."""
    norm = normalize_seri(ham)
    return len(ham) <= SERI_SINIRI and len(norm) >= 3 and any(c.isdigit() for c in norm)


def _hucre(deger: Any) -> str | None:
    if isinstance(deger, datetime | date):
        gun = gun_coz(deger)
        return gun.isoformat() if gun else None
    if isinstance(deger, time):
        return deger.strftime("%H:%M")
    if isinstance(deger, float) and deger.is_integer():
        deger = int(deger)
    return str(deger).strip() or None if deger is not None else None


def _sayfa(wb: Any, ad: str, alanlar: dict[str, tuple[str, ...]]) -> dict[str, list[dict]]:
    """Alt sayfa → Servis No'ya göre satırlar. Sayfa ya da ana sütun yoksa hata."""
    if ad not in wb.sheetnames:
        raise DosyaHatasi(f"Dosyada '{ad}' sayfası yok; aktarım dosyasını olduğu gibi yükleyin.")
    satirlar = iter(wb[ad].iter_rows(values_only=True))
    indeks: dict[str, int] = {}
    for satir in satirlar:
        baslik = {tr_normkey(str(h)): i for i, h in enumerate(satir) if h is not None}
        if "servis no" not in baslik:
            continue
        indeks = {"no": baslik["servis no"]}
        for alan, yazimlar in alanlar.items():
            i = next((baslik[tr_normkey(y)] for y in yazimlar if tr_normkey(y) in baslik), None)
            if i is not None:
                indeks[alan] = i
        break
    if not indeks:
        raise DosyaHatasi(f"'{ad}' sayfasında 'Servis No' başlığı bulunamadı.")
    sonuc: dict[str, list[dict]] = defaultdict(list)
    for satir in satirlar:
        kayit = {a: _hucre(satir[i]) for a, i in indeks.items() if i < len(satir)}
        no = kayit.pop("no", None)
        if no:
            sonuc[no].append({k: v for k, v in kayit.items() if v is not None})
    return sonuc


def _ayni_is_isaretleri(wb: Any) -> dict[str, str]:
    """ "Emin Olunmayan Eşleşme" sayfasında "Evet" denen çiftler: 2. iş → 1. iş."""
    ad = "Emin Olunmayan Eşleşme"
    if ad not in wb.sheetnames:
        return {}
    sonuc: dict[str, str] = {}
    indeks: dict[str, int] = {}
    for satir in wb[ad].iter_rows(values_only=True):
        anahtarlar = [tr_normkey(str(h or "")) for h in satir]
        if not indeks:
            if {"1. is", "2. is", "ayni is mi?"} <= set(anahtarlar):
                indeks = {a: anahtarlar.index(a) for a in ("1. is", "2. is", "ayni is mi?")}
            continue
        if anahtarlar[indeks["ayni is mi?"]].startswith("evet"):
            sonuc[str(satir[indeks["2. is"]]).strip()] = str(satir[indeks["1. is"]]).strip()
    return sonuc


class GecmisServisProfili(Profil):
    kod = "gecmis_servis"
    ad = "Geçmiş Servis Kayıtları"
    aciklama = (
        "Kâğıt servis formlarından hazırlanan aktarım dosyası → geçmiş servis işleri. "
        "Dosya bütün sayfalarıyla, olduğu gibi yüklenir."
    )
    sutunlar = SUTUNLAR
    guncelleme_destekli = False

    def dosya_oku(self, dosya_adi: str, icerik: bytes) -> Okuma:
        import io

        import openpyxl

        from app.services.imports.cekirdek import oku

        if not (dosya_adi or "").lower().endswith((".xlsx", ".xlsm")):
            raise DosyaHatasi("Geçmiş servis kayıtları yalnız Excel (.xlsx) dosyasından alınır.")
        try:
            wb = openpyxl.load_workbook(io.BytesIO(icerik), read_only=True, data_only=True)
        except Exception as exc:  # openpyxl çeşitli hata tipleri atıyor
            raise DosyaHatasi(f"Excel dosyası okunamadı: {exc}") from exc
        try:
            if "İşler" not in wb.sheetnames:
                raise DosyaHatasi("Dosyada 'İşler' sayfası yok.")
            gidisler = _sayfa(wb, "Gidişler (Formlar)", GIDIS_ALANLARI)
            cihazlar = _sayfa(wb, "Cihazlar", CIHAZ_ALANLARI)
            parcalar = _sayfa(wb, "Parçalar", PARCA_ALANLARI)
            ayni = _ayni_is_isaretleri(wb)
        finally:
            wb.close()
        okuma = oku(dosya_adi, icerik, self, sayfa="İşler")
        for s in okuma.satirlar:
            no = s.get("no", "")
            s["_gidisler"] = json.dumps(gidisler.get(no, []), ensure_ascii=False)
            s["_cihazlar"] = json.dumps(cihazlar.get(no, []), ensure_ascii=False)
            s["_parcalar"] = json.dumps(parcalar.get(no, []), ensure_ascii=False)
            if no in ayni:
                s["_ayni_is"] = ayni[no]
        return okuma

    async def dogrula(self, db: AsyncSession, satirlar: list[dict]) -> list[SatirSonucu]:
        esleyici = await hesap_esleyici(db)
        kisi_esleyici = await ServisTalepProfili()._esleyici(db)
        sonuclar: list[SatirSonucu] = []
        gorulen_ref: dict[str, str] = {}
        gorulen_no: set[str] = set()
        for sira, h in enumerate(satirlar, start=1):
            r = SatirSonucu(
                satir_no=sira,
                ham={k: str(v) for k, v in h.items() if not k.startswith("_")},
            )
            sonuclar.append(r)
            birim = BIRIM_ESLEME.get(tr_normkey(h.get("birim", ""))) if h.get("birim") else None
            if h.get("birim") and birim is None:
                r.hatalar.append(f"Birim tanınmadı: {h['birim']} (Güvenlik / Haberleşme)")
            birim = birim or VARSAYILAN_BIRIM
            no = h.get("no", "")
            yil = _SERVIS_NO.match(no)
            if yil is None or (yil["onek"] or "") != NO_ONEKI[birim]:
                r.hatalar.append(
                    f"Servis no biçimi yanlış: {no or 'boş'} ({NO_ONEKI[birim]}2025-0001 olmalı)"
                )
            elif no in gorulen_no:
                r.hatalar.append("Bu servis no dosyada iki kez var")
            gorulen_no.add(no)

            tur = TUR_ESLEME.get(tr_normkey(h.get("tur", "")))
            if tur is None:
                r.hatalar.append(f"İş türü tanınmadı: {h.get('tur') or 'boş'}")
            elif birim not in (TUR_KURALLARI[tur].birim_kisiti or {birim}):
                r.hatalar.append(f"Bu iş türü bu birimde açılmaz: {h.get('tur')}")
            durum = DURUM_ESLEME.get(tr_normkey(h.get("durum", "")))
            if durum is None:
                r.hatalar.append(f"Durum tanınmadı: {h.get('durum') or 'boş'}")
            karar = tr_normkey(h.get("karar", ""))
            if karar not in KARAR_KAPAT | KARAR_ACIK:
                r.hatalar.append(f"Kararınız sütunu 'Kapat' ya da 'Açık kalsın' olmalı: {karar}")

            acilis = gun_coz(h.get("acilis"))
            if acilis is None:
                r.hatalar.append(f"Açılış tarihi okunamadı: {h.get('acilis') or 'boş'}")
            elif yil and acilis.year != int(yil["yil"]):
                r.hatalar.append("Servis no'daki yıl ile açılış yılı farklı")

            gidisler = json.loads(h.get("_gidisler") or "[]")
            if not gidisler:
                r.hatalar.append("Bu işin gidiş (form) kaydı yok")
            gunler = [g for g in (gun_coz(x.get("tarih")) for x in gidisler) if g]
            son_gun = max(gunler, default=acilis)

            kapanis = gun_coz(h.get("kapanis"))
            if durum == "KAPATILDI" and karar and karar in KARAR_ACIK:
                durum, kapanis = "PLANLAMADA", None
            elif durum == "PLANLAMADA":
                kapanis = son_gun if karar in KARAR_KAPAT else None
                durum = "KAPATILDI" if karar in KARAR_KAPAT else durum
            if durum == "KAPATILDI" and kapanis is None:
                r.hatalar.append("Kapalı işin kapanış tarihi yok")
            if kapanis and acilis and kapanis < acilis:
                r.hatalar.append("Kapanış tarihi açılıştan önce")

            if h.get("_ayni_is"):
                r.hatalar.append(
                    f"'Aynı iş' denmiş: {h['_ayni_is']} ile birleştirilip numaralar yenilenmeli"
                )

            ilk = gidisler[0] if gidisler else {}
            kimlik = f"{ilk.get('foto') or no}|{ilk.get('form_no') or ''}|{ilk.get('tarih') or ''}"
            ref = KAYNAK_ONEKI + hashlib.sha1(kimlik.encode()).hexdigest()[:24]  # noqa: S324
            if ref in gorulen_ref:
                r.hatalar.append(f"Aynı form {gorulen_ref[ref]} numaralı işte de var")
            gorulen_ref.setdefault(ref, no)

            adres = h.get("adres") or None
            cari = h.get("cari", "")
            es = esleyici.esle(cari)
            if es.account_id is None and h.get("musteri_ham"):
                es = esleyici.esle(h["musteri_ham"])
            if es.account_id is not None and es.address_id is None and adres:
                tesisli = esleyici.esle(cari, adres)
                es = tesisli if tesisli.account_id == es.account_id else es
            if es.account_id is None:
                r.uyarilar.append("Müşteri hesabı bulunamadı; formdaki adla açılacak")
            if h.get("kontrol"):
                r.uyarilar.append(f"Formda kesin okunamayan: {h['kontrol']}")

            kisiler: list[int] = []
            if durum == "KAPATILDI":
                kisiler, _ = kisi_esleyici.esle(h.get("teknisyenler"))
            r.veri.update(
                {
                    "ref": ref,
                    "no": no,
                    "birim": birim,
                    "tur": tur,
                    "durum": durum,
                    "eski_durum": h.get("durum"),
                    "acilis": acilis.isoformat() if acilis else None,
                    "son_gun": son_gun.isoformat() if son_gun else None,
                    "kapanis": kapanis.isoformat() if kapanis else None,
                    "hesap_id": es.account_id,
                    "adres_id": es.address_id,
                    "cari": cari,
                    "atamalar": ",".join(f"{u}:{kisi_esleyici.kisiler[u][1]}" for u in kisiler)
                    or None,
                    "gidisler": h.get("_gidisler"),
                    "cihazlar": h.get("_cihazlar"),
                    "parcalar": h.get("_parcalar"),
                    **{
                        k: h.get(k) or None
                        for k in (
                            "musteri_ham",
                            "adres",
                            "ilgili",
                            "telefon",
                            "ariza",
                            "yapilan",
                            "teknisyenler",
                            "veren",
                            "plaka",
                            "kalan",
                            "form_no",
                            "kontrol",
                        )
                    },
                }
            )
        await self._aktarilmislar(db, sonuclar)
        await self._erpdeki_benzerler(db, sonuclar)
        return sonuclar

    async def _aktarilmislar(self, db: AsyncSession, sonuclar: list[SatirSonucu]) -> None:
        gecerli = [r for r in sonuclar if r.gecerli]
        if not gecerli:
            return
        refler = {
            ref: so_no
            for ref, so_no in (
                await db.execute(
                    select(ServiceOrder.source_ref, ServiceOrder.so_no).where(
                        ServiceOrder.source_system == servis_goc.GOC_SISTEMI,
                        ServiceOrder.source_ref.in_([r.veri["ref"] for r in gecerli]),
                    )
                )
            ).all()
        }
        nolar = set(
            (
                await db.scalars(
                    select(ServiceOrder.so_no).where(
                        ServiceOrder.so_no.in_([r.veri["no"] for r in gecerli])
                    )
                )
            ).all()
        )
        for r in gecerli:
            if r.veri["ref"] in refler:
                r.hatalar.append(f"Bu form daha önce aktarılmış ({refler[r.veri['ref']]})")
            elif r.veri["no"] in nolar:
                r.hatalar.append(
                    "Bu servis no ERP'de başka bir işte; sonradan eklenen forma "
                    "yılın son numarasından sonra numara verilmeli"
                )

    async def _erpdeki_benzerler(self, db: AsyncSession, sonuclar: list[SatirSonucu]) -> None:
        """ERP'de açılmış (geçmiş kayıt olmayan) işlerle tarih + müşteri/seri kıyası.

        Kıyas birim içindedir: aynı müşterinin Güvenlik işi Haberleşme işinin eşi değildir.
        """
        gruplar: dict[str, list[SatirSonucu]] = defaultdict(list)
        for r in sonuclar:
            if r.gecerli:
                gruplar[r.veri["birim"]].append(r)
        for birim, gecerli in gruplar.items():
            await self._birim_kiyasi(db, birim, gecerli)

    async def _birim_kiyasi(self, db: AsyncSession, birim: str, gecerli: list[SatirSonucu]) -> None:
        pay = timedelta(days=SERI_YAKINLIK_GUN + 1)
        bas = min(date.fromisoformat(r.veri["acilis"]) for r in gecerli) - pay
        bit = max(date.fromisoformat(r.veri["son_gun"]) for r in gecerli) + pay
        satirlar = (
            await db.execute(
                select(
                    ServiceOrder.id,
                    ServiceOrder.so_no,
                    ServiceOrder.created_at,
                    ServiceOrder.reported_at,
                    ServiceOrder.customer_id,
                    ServiceOrder.customer_name_raw,
                    Account.title,
                )
                .outerjoin(Account, Account.id == ServiceOrder.customer_id)
                .where(
                    ServiceOrder.birim == birim,
                    ServiceOrder.is_deleted.is_(False),
                    ServiceOrder.gecmis_bilgi.is_(None),
                    ServiceOrder.created_at >= _an(bas),
                    ServiceOrder.created_at <= _an(bit),
                )
                .order_by(ServiceOrder.created_at, ServiceOrder.id)
            )
        ).all()
        seriler: dict[int, set[str]] = defaultdict(set)
        if satirlar:
            for so_id, norm in (
                await db.execute(
                    select(ServiceOrderSerial.service_order_id, ServiceOrderSerial.seri_norm).where(
                        ServiceOrderSerial.service_order_id.in_([s.id for s in satirlar]),
                        ServiceOrderSerial.seri_norm.is_not(None),
                    )
                )
            ).all():
                seriler[so_id].add(norm)
        erp = [
            (
                s,
                yerel_gun(s.reported_at or s.created_at),
                {k for k in map(musteri_anahtari, (s.title, s.customer_name_raw)) if k},
            )
            for s in satirlar
        ]
        for r in gecerli:
            v = r.veri
            ilk, son = date.fromisoformat(v["acilis"]), date.fromisoformat(v["son_gun"])
            adlar = {k for k in map(musteri_anahtari, (v["cari"], v["musteri_ham"])) if k}
            form_seri = {
                normalize_seri(s)
                for s, _ in map(seri_ayikla, json.loads(v["cihazlar"] or "[]"))
                if s
            }
            bulunan: list[tuple[int, str]] = []
            kayit_id = None
            for s, gun, erp_adlari in erp:
                fark = 0 if ilk <= gun <= son else min(abs((gun - ilk).days), abs((gun - son).days))
                ayni_musteri = (s.customer_id is not None and s.customer_id == v["hesap_id"]) or (
                    bool(adlar & erp_adlari)
                )
                if fark <= SERI_YAKINLIK_GUN and form_seri & seriler[s.id]:
                    neden = "aynı seri no"
                elif fark <= MUSTERI_YAKINLIK_GUN and ayni_musteri:
                    neden = "aynı müşteri"
                else:
                    continue
                bulunan.append((fark, f"{s.so_no} ({gun:%d.%m.%Y}, {neden})"))
                kayit_id = kayit_id or s.id
            if bulunan:
                bulunan.sort(key=lambda x: x[0])
                ek = f" ve {len(bulunan) - 3} iş daha" if len(bulunan) > 3 else ""
                r.cakisma = {
                    "tip": "BENZER_IS",
                    "kayit_id": kayit_id,
                    "aciklama": "ERP'de benzer iş var: "
                    + ", ".join(m for _, m in bulunan[:3])
                    + ek,
                }
            elif ilk >= ERP_BASLANGICI:
                r.cakisma = {
                    "tip": "BENZER_IS",
                    "kayit_id": None,
                    "aciklama": f"{ERP_BASLANGICI:%d.%m.%Y} ve sonrası: iş ERP'ye girilmiş "
                    "olabilir, kontrol edin",
                }

    async def yaz(
        self,
        db: AsyncSession,
        satirlar: list[dict],
        *,
        clock: Clock,
        user_id: int | None,
        kararlar: dict[int, str],
    ) -> dict[str, int]:
        sayac = self.bos_sayac()
        bag = await servis_goc.yazma_baglami(db, user_id=user_id)
        for satir, _ in self.uygulanacaklar(satirlar, kararlar):
            v: dict[str, Any] = satir["veri"]
            if v["no"] in bag.kullanilan_nolar:
                raise ValueError(
                    f"{v['no']} numarası önizlemeden sonra kullanılmış; dosyayı yeniden yükleyin"
                )
            t = taslak(v)
            so_id = await servis_goc.is_yaz(db, t, bag)
            if so_id is None:
                continue
            sayac["eklendi"] += 1
            atamalar = [
                (int(p.split(":")[0]), p.split(":")[1])
                for p in (v.get("atamalar") or "").split(",")
                if ":" in p
            ]
            sorumlu = next((u for u, rol in atamalar if rol == "TEKNISYEN"), None)
            if sorumlu is None and atamalar:
                sorumlu = atamalar[0][0]
            for uid, rol in atamalar:
                db.add(
                    ServiceOrderAssignment(
                        service_order_id=so_id,
                        user_id=uid,
                        rol=rol,
                        is_lead=uid == sorumlu,
                        assigned_at=t.acilis,
                        assigned_by=user_id,
                    )
                )
            await db.flush()
        sayac["atlandi"] = len(satirlar) - sayac["eklendi"]
        return sayac


def musteri_anahtari(ad: str | None) -> str:
    """Kıyas anahtarı: ilk iki sözcük ("Kent AVM Yönetimi" = "KENT AVM"); "T.C." atlanır."""
    return " ".join(re.findall(r"[0-9a-z]{2,}", tr_normkey(ad or ""))[:2])


def taslak(v: dict[str, Any]) -> servis_goc.IsTaslagi:
    """Doğrulanmış satır → yazılmaya hazır iş."""
    ekler: list[str] = []
    gidisler = json.loads(v.get("gidisler") or "[]")
    cihazlar = json.loads(v.get("cihazlar") or "[]")
    kapali = v["durum"] == "KAPATILDI"
    acilis = _an(date.fromisoformat(v["acilis"]))
    kapanis = _an(date.fromisoformat(v["kapanis"])) if v.get("kapanis") else None

    seriler: list[str] = []
    seri_bilgisi: dict[str, dict[str, Any]] = {}
    supheli: set[str] = set()
    gorulen: set[str] = set()
    # Aynı seri bir formda net, diğerinde şüpheli okunmuşsa net olan alınır.
    for c in sorted(cihazlar, key=lambda x: seri_ayikla(x)[1]):
        ham, belirsiz = seri_ayikla(c)
        if not ham or normalize_seri(ham) in gorulen:
            continue
        gorulen.add(normalize_seri(ham))
        seriler.append(ham)
        bilgi: dict[str, Any] = marka_model_ayir(c.get("model") or "")
        if belirsiz:
            supheli.add(ham)
            bilgi["notlar"] = SUPHELI_NOTU
        else:
            bilgi["notlar"] = None
        seri_bilgisi[ham] = bilgi

    # Konu listede görünür: bildirilen arıza → iş planındaki iş → yapılan iş.
    planlanan = next((g["planlanan_is"] for g in gidisler if g.get("planlanan_is")), None)
    konu_ham = v.get("ariza") or planlanan or v.get("yapilan") or "(iş yazılmamış)"
    konu = servis_goc.sigdir(" ".join(konu_ham.split()), KONU_SINIRI, "Konu", ekler)
    if v.get("kalan"):
        ekler.append(f"Kalan iş: {v['kalan']}")

    telefonlar = [p.strip() for p in (v.get("telefon") or "").split(",") if p.strip()]
    ilgili = v.get("ilgili")
    ek_iletisim = None
    if len(telefonlar) > 1 or len(ilgili or "") > ILGILI_SINIRI:
        ek_iletisim = " / ".join(x for x in (ilgili, v.get("telefon")) if x)
    bilgi = {
        "gidisler": gidisler,
        "cihazlar": cihazlar,
        "parcalar": json.loads(v.get("parcalar") or "[]"),
        "form_no": v.get("form_no"),
        "formdaki_durum": v.get("eski_durum"),
        "kalan_is": v.get("kalan"),
        "kontrol": v.get("kontrol"),
        "plakalar": v.get("plaka"),
        "teknisyenler": v.get("teknisyenler"),
        "ek_iletisim": ek_iletisim,
    }
    return servis_goc.IsTaslagi(
        ref=v["ref"],
        eski_no=v["no"],
        birim=v.get("birim") or VARSAYILAN_BIRIM,
        tur=v["tur"],
        durum=v["durum"],
        kanal="YERINDE" if kapali else None,
        hesap_id=int(v["hesap_id"]) if v.get("hesap_id") else None,
        adres_id=int(v["adres_id"]) if v.get("adres_id") else None,
        musteri_ham=(v.get("musteri_ham") or v["cari"])[:MUSTERI_SINIRI]
        if v.get("hesap_id")
        else v["cari"][:MUSTERI_SINIRI],
        lokasyon_ham=v.get("adres"),
        konu=konu or "",
        aciklama="\n".join(ekler) or None,
        acilis=acilis,
        guncelleme=kapanis or acilis,
        tamamlanma=kapanis if kapali else None,
        kapanis=kapanis if kapali else None,
        sonuc_metni=v.get("yapilan"),
        arac_plaka=plaka_coz(v.get("plaka")),
        gecmis_bilgi={k: x for k, x in bilgi.items() if x},
        is_emri_veren=(v.get("veren") or "")[:VEREN_SINIRI] or None,
        iletisim_ad=(ilgili or "")[:ILGILI_SINIRI] or None,
        iletisim_telefon=telefonlar[0][:TELEFON_SINIRI] if telefonlar else None,
        sla_kaynak="GECIS",
        seriler=seriler,
        seri_bilgisi=seri_bilgisi,
        supheli_seriler=frozenset(supheli),
    )


PROFIL = GecmisServisProfili()
# Toplu geçmiş veri yükleme teknisyen işi değildir (`servis.yaz` onlarda da var).
PROFIL_IZNI = "sistem.goc"
