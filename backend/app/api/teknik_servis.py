"""Servis işleri, panel, tanımlar (arıza/bekleme nedenleri) uçları (TS-020…037).

- Okuma `servis.gor`; açılış, not, saha durumu, bekleme, seri, bağlı yeni
  iş `servis.yaz`; sonuç `servis.tamamla`; kapat/iptal `servis.kapat`;
  kalite onayı `servis.kalite_onay`. Kapanmış iş YENİDEN AÇILMAZ (M1.7):
  eski `yeniden-ac` ucu 409 ile "bağlı yeni iş"e yönlendirir. Atama ve
  toplu atama `servis.planla`; açılışta çözüldü `servis.yaz` +
  `servis.uzaktan_coz`; arıza nedeni kataloğu `servis.tanim`; bekleme nedeni
  kataloğu `operasyon.yonet`; Excel `servis.gor` + `servis_rapor.disaaktar`
  (KD-06: servis rollerine `rapor.disaaktar` verilmez).
- Kapsam: liste SQL'de (`kapsam.kapsam_isler`), tek kayıt `_kapsamli_is` ile
  — kapsam dışı iş 404 ve HİÇBİR yazma yapılmaz (kapsam yazmadan ÖNCE
  çözülür; `test_router_kapsam_taramasi` her `{so_id}` ucunu tarar).
- Telefon: `servis.yaz` ya da `servis.irtibat_gor` olmayana `kvkk.maskele`
  ile maskeli döner (liste, detay, Excel — K11).
- Hata kodları: kural 409, girdi 400, izin 403, kapsam/yok 404, toplu sınır
  422. Servis katmanı commit etmez; denetim izi commit'ten ÖNCE yazılır.
- Panel/onay/PDF uçları D1-C'nin servis fonksiyonlarına (`s/panel.py`,
  `s/onay.py`) devreder; uç ve kapsam burada, iş kuralı orada.

Statik yollar (`/isler/form-verileri`, `/isler/toplu-atama` ...) `{so_id}`
yollarından ÖNCE tanımlanır.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    status,
)
from pydantic import BaseModel, Field, ValidationError, model_validator
from sqlalchemy import func, select

from app.api.deps import (
    ClockDep,
    DbDep,
    client_ip,
    require_any_permission,
    require_permission,
    sayfala,
)
from app.api.search import AramaSonucu, arayici_kaydet
from app.models import (
    ServiceApproval,
    ServiceFaultReason,
    ServiceHoldReason,
    ServiceOrder,
    ServiceOrderAssignment,
    ServiceOrderSerial,
    ServiceResult,
    User,
)
from app.models.rbac import BIRIM_KODLARI
from app.models.servis_atolye import AKSESUAR_TURLERI
from app.models.teknik_servis import (
    CIHAZ_DURUMLARI,
    COZUM_KANALLARI,
    DURUM_GRUPLARI,
    ONCELIKLER,
    SERI_ELLE_GEREKCELERI,
    SERI_OKUMA_KAYNAKLARI,
    SERVIS_DURUMLARI,
    SERVIS_SONUCLARI,
    TALEP_KANALLARI,
)
from app.models.teknik_servis import durum_grubu as durum_grubu_hesapla
from app.permissions import BIRIMLER, SERVIS_YAZMA_IZINLERI
from app.services import audit, kvkk, sirketler
from app.services import export as export_svc
from app.services.accounts import kapsam_disinda_mi as hesap_kapsam_disinda_mi
from app.services.normalize import normalize_seri
from app.services.pdf import PdfUretilemedi
from app.services.teknik_servis import (
    atama,
    bekletme,
    cihaz_bilgisi,
    cihaz_notlari,
    gecmis,
    guvenlik_formlari,
    is_emirleri,
    kapsam,
    programlama,
    role_montaj,
    seri_okutma,
    servis_bakim_formu,
    sonuc,
)
from app.services.teknik_servis import atolye as atolye_svc
from app.services.teknik_servis.kancalar import ServisGirdiHatasi, ServisHatasi

router = APIRouter(prefix="/api/teknik-servis", tags=["teknik-servis"])

Okuyucu = Annotated[User, Depends(require_permission("servis.gor"))]
# Ekip yönetimi ekranları (2026-11-09): saha teknisyeninde `takip.gor` yok.
TakipOkuyucu = Annotated[User, Depends(require_permission("servis.gor", "takip.gor"))]
Yazici = Annotated[User, Depends(require_permission("servis.yaz"))]
# İş açmadan işe yazan uçlar: `servis.yaz` ya da saha teknisyeninin `servis.saha_yaz`'ı
# (kapsam `KENDI_ISLERI` ile tayinli işlerle sınırlı). İş AÇAN uçlar `Yazici`/`IsAcici`.
SahaYazici = Annotated[User, Depends(require_any_permission(*SERVIS_YAZMA_IZINLERI))]
# İş açılışı: `servis.yaz` (her tür) ya da yalnız KURULUM açan satış destek
# (`servis.kurulum_ac`, rol testi B3); tür kuralı `_acilis_on_kontrol`'de.
IsAcici = Annotated[User, Depends(require_any_permission("servis.yaz", "servis.kurulum_ac"))]
# Sözlük (form verileri): servis ekranları ve Servis Maliyet raporu (Finans,
# `maliyet.gor`; rol testi 2/B-07) — yalnız katalog, kayıt yok.
SozlukOkuyucu = Annotated[User, Depends(require_any_permission("servis.gor", "maliyet.gor"))]
Tamamlayici = Annotated[User, Depends(require_permission("servis.tamamla"))]
Kapatici = Annotated[User, Depends(require_permission("servis.kapat"))]
Planlayici = Annotated[User, Depends(require_permission("servis.planla"))]
KaliteOnaylayici = Annotated[User, Depends(require_permission("servis.gor", "servis.kalite_onay"))]
# Toplu onay (2026-11-17): ekip lideri (kalite) ya da müdür (son onay/kapatma).
# Hangi adımın verilebileceği her işte ayrıca sınanır.
TopluOnaylayici = Annotated[
    User, Depends(require_any_permission("servis.kalite_onay", "servis.kapat"))
]
UzaktanCozucu = Annotated[User, Depends(require_permission("servis.yaz", "servis.uzaktan_coz"))]
Aktarici = Annotated[User, Depends(require_permission("servis.gor", "servis_rapor.disaaktar"))]
Tanimci = Annotated[User, Depends(require_permission("servis.tanim"))]
BeklemeTanimci = Annotated[User, Depends(require_permission("operasyon.yonet"))]

EXCEL_UST_SINIR = 20_000
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# --- Şemalar ------------------------------------------------------------------------


class SeriOkumaIn(BaseModel):
    """Bir serinin nasıl girildiği (2026-11-23, `seri_okutma`). OKUTMA: kamera ya
    da el okuyucu; ELLE: yazıldı — sabit listeden neden zorunlu, DIGER'de açıklama."""

    seri_no: str = Field(min_length=1, max_length=200)
    okuma_kaynagi: Literal[SERI_OKUMA_KAYNAKLARI]  # type: ignore[valid-type]
    elle_gerekce: Literal[SERI_ELLE_GEREKCELERI] | None = None  # type: ignore[valid-type]
    elle_aciklama: str | None = Field(default=None, max_length=200)

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"seri_no": "SN-1", "okuma_kaynagi": "OKUTMA"},
                {"seri_no": "SN-2", "okuma_kaynagi": "ELLE", "elle_gerekce": "ETIKET_YOK"},
            ]
        }
    }


def _okumalar(liste: list[SeriOkumaIn] | None) -> list[seri_okutma.SeriOkuma]:
    try:
        return [
            seri_okutma.okuma(o.seri_no, o.okuma_kaynagi, o.elle_gerekce, o.elle_aciklama)
            for o in liste or ()
        ]
    except ServisGirdiHatasi as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


def _okumalari_serilere_kat(seriler: list[str], okumalar: list[SeriOkumaIn]) -> list[str]:
    """Okunan seriler `seriler`'e eklenir: mükerrer kontrolü tek listeye bakar."""
    return [*seriler, *(o.seri_no for o in okumalar if o.seri_no not in seriler)]


class CihazAksesuariIn(BaseModel):
    kind: str = Field(min_length=1, max_length=20)
    qty: int = Field(default=1, ge=1, le=99)
    description: str | None = Field(default=None, max_length=120)


class CihazBilgisiAlanlari(BaseModel):
    """Cihaz başına bilgi (2026-11-24; `cihaz_notlari`). Not ve müşteri
    şikâyeti yalnız personel görür; durum ve onarım onarım fişine basılır."""

    notlar: str | None = Field(default=None, max_length=4000)
    musteri_sikayeti: str | None = Field(default=None, max_length=4000)
    cihaz_durumu: Literal[CIHAZ_DURUMLARI] | None = None  # type: ignore[valid-type]
    cihaz_durumu_aciklama: str | None = Field(default=None, max_length=500)
    onarim_bilgisi: str | None = Field(default=None, max_length=4000)
    # 2026-11-25: cihazla gelen aksesuarlar (atölye türleri; doğrulama serviste).
    aksesuarlar: list[CihazAksesuariIn] | None = Field(default=None, max_length=50)
    # 2026-11-30: listeden seçilen ya da "Diğer" ile elle yazılan marka/model.
    marka: str | None = Field(default=None, max_length=60)
    model: str | None = Field(default=None, max_length=80)
    # 2026-12-04: cihaz tipi (her birimde; listeden ya da elle).
    cihaz_tipi: str | None = Field(default=None, max_length=60)


class CihazNotuIn(CihazBilgisiAlanlari):
    seri_no: str = Field(min_length=1, max_length=200)


class CihazDuzenleIn(CihazBilgisiAlanlari):
    """Cihaz bilgisi düzenleme; `seri_no` verilirse seri girilir/düzeltilir (2026-12-03)."""

    seri_no: str | None = Field(default=None, max_length=200)


class SerisizCihazIn(CihazBilgisiAlanlari):
    """Açılış formundaki tek cihaz kartı (seri sonra; 2026-12-03). Güvenlik
    Bakım işinde `bakim_sablonu` (KAPI_DEDEKTORU/XRAY) formun türünü seçer."""

    bakim_sablonu: Literal["KAPI_DEDEKTORU", "XRAY"] | None = None


class BakimFormuIn(BaseModel):
    """Cihazın Servis Bakım Formu (2026-12-03). `maddeler`: kod → {sonuc, deger}."""

    sablon: Literal["KAPI_DEDEKTORU", "XRAY"]
    maddeler: dict[str, dict[str, str | None]] = Field(default_factory=dict, max_length=80)
    not_: str | None = Field(default=None, max_length=1000, alias="not")
    seri_no: str | None = Field(default=None, max_length=200)
    # Aynı marka/modeldeki diğer cihazlara da aynı cevaplar (20 cihazı tek seferde).
    ayni_modele: bool = False

    model_config = {"populate_by_name": True}


class CihazGrubuIn(BaseModel):
    """Toplu açılış: aynı marka/modelden `adet` cihaz; seriler kapanışta girilir."""

    marka: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=80)
    adet: int = Field(ge=1, le=200)


class AtamaSatiriIn(BaseModel):
    user_id: int
    rol: Literal["SEF", "TEKNISYEN"] = "TEKNISYEN"
    is_lead: bool = False


class ProgramlamaIn(BaseModel):
    """Telsiz frekans programlama kaydı (yalnız Frekans Ayarlama işi). Maliyet
    `maliyet.gor` olmayan kullanıcıdan gelirse sessizce yok sayılır."""

    siparis_id: int | None = None
    siparis_no: str | None = Field(default=None, max_length=40)
    irsaliye_no: str | None = Field(default=None, max_length=40)
    satis_temsilcisi_id: int | None = None
    cikis_tarihi: date | None = None
    teslim_alan: str | None = Field(default=None, max_length=120)
    programlama_turu: str | None = Field(default=None, max_length=30)
    programlama_tarihi: date | None = None
    birim_maliyet_usd: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    notlar: str | None = Field(default=None, max_length=4000)


class IsAcIn(BaseModel):
    """Ekrandan servis işi açılışı (E01-02/09). Sözlük doğrulaması serviste (400)."""

    birim: str = Field(min_length=1, max_length=20)
    tur: str = Field(min_length=1, max_length=20)
    konu: str = Field(min_length=1, max_length=200)
    customer_id: int
    address_id: int | None = None
    contact_id: int | None = None
    oncelik: str = Field(default="NORMAL", max_length=10)
    talep_kanali: str | None = Field(default=None, max_length=20)
    reported_at: datetime | None = None
    iletisim_ad: str | None = Field(default=None, max_length=120)
    iletisim_telefon: str | None = Field(default=None, max_length=20)
    proje: str | None = Field(default=None, max_length=120)
    sistem: str | None = Field(default=None, max_length=120)
    aciklama: str | None = Field(default=None, max_length=4000)
    seriler: list[str] = Field(default_factory=list, max_length=200)
    iliskili_is_id: int | None = None
    iliski_turu: str | None = Field(default=None, max_length=20)
    # 2026-12-03: seri olmadan açılan cihaz grupları (marka/model + adet).
    cihaz_gruplari: list[CihazGrubuIn] = Field(default_factory=list, max_length=20)
    # 2026-12-03: seri olmadan açılan cihaz kartları (marka/model seçilip adet
    # yazılınca ekranda o kadar kart açılır; her kart bir cihaz).
    serisiz_cihazlar: list[SerisizCihazIn] = Field(default_factory=list, max_length=200)
    # Açık işte aynı seri varsa 409; kullanıcı uyarıyı görüp geçerse true.
    mukerrer_gec: bool = False
    # Geçiş/içe aktarma kaydı (rol testi B5; `servis.gecis_kaydi`): asıl
    # bildirim tarihi 7 günden eski olabilir, SLA ölçülmez (`sla_kaynak=GECIS`).
    # Haberleşme saha işinde zorunlu, çoktan seçmeli (KARARLAR §10).
    nitelikler: list[str] | None = Field(default=None, max_length=8)
    # SAHA / ATOLYE (2026-12-15); verilmezse türün varsayılanı.
    calisma_yeri: str | None = Field(default=None, max_length=10)
    gecis_kaydi: bool = False
    gecis_gerekcesi: str | None = Field(default=None, max_length=500)
    # Serilerin nasıl girildiği (cihazlı işte ayar açıkken her seri için zorunlu).
    seri_okumalari: list[SeriOkumaIn] = Field(default_factory=list, max_length=200)
    # Açılışta tayin (2026-11-24 sahip kararı): `servis.planla` olan kişi işi
    # açarken ekibi de verir; kurallar `PUT /isler/{id}/atama` ile AYNI
    # (`atama.ata`), tek işlemde — tayin reddedilirse iş de açılmaz.
    atamalar: list[AtamaSatiriIn] = Field(default_factory=list, max_length=30)
    # Cihaz başına bilgi (seriye göre eşlenir; seri `seriler`'de olmalı).
    cihaz_bilgileri: list[CihazNotuIn] = Field(default_factory=list, max_length=200)
    # 2026-12-15: Frekans Ayarlama işinin programlama kaydı (aynı işlemde).
    programlama: ProgramlamaIn | None = None

    @model_validator(mode="after")
    def _okunanlari_kat(self) -> IsAcIn:
        self.seriler = _okumalari_serilere_kat(self.seriler, self.seri_okumalari)
        return self

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "birim": "GUVENLIK",
                    "tur": "ARIZA",
                    "konu": "Kamera görüntü vermiyor",
                    "customer_id": 1,
                    "talep_kanali": "TELEFON",
                    "iletisim_ad": "Saha Yetkilisi",
                }
            ]
        }
    }


class UzaktanIn(IsAcIn):
    """Açılışta telefonla/uzaktan çözüldü (TS-024): açılış + sonuç tek istekte."""

    cozum_kanali: Literal["TELEFON", "UZAKTAN"]
    yapilan_islem: str = Field(min_length=1, max_length=4000)
    ariza_nedeni_id: int | None = None

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "birim": "GUVENLIK",
                    "tur": "DESTEK",
                    "konu": "Parola sıfırlama",
                    "customer_id": 1,
                    "talep_kanali": "TELEFON",
                    "iletisim_ad": "Saha Yetkilisi",
                    "cozum_kanali": "TELEFON",
                    "yapilan_islem": "Telefonla yönlendirildi",
                }
            ]
        }
    }


class IsPatch(BaseModel):
    """Temel bilgi düzeltme (TS-031). `version` ZORUNLU (iyimser kilit)."""

    version: int
    gerekce: str | None = Field(default=None, max_length=500)
    konu: str | None = Field(default=None, max_length=200)
    aciklama: str | None = Field(default=None, max_length=4000)
    oncelik: str | None = Field(default=None, max_length=10)
    tur: str | None = Field(default=None, max_length=20)
    # Yalnız `servis.kapat` + gerekçe (E01-16); PB/PLANLI_BAKIM 409.
    kategori: str | None = Field(default=None, max_length=20)
    proje: str | None = Field(default=None, max_length=120)
    sistem: str | None = Field(default=None, max_length=120)
    nitelikler: list[str] | None = Field(default=None, max_length=8)
    calisma_yeri: str | None = Field(default=None, max_length=10)
    talep_kanali: str | None = Field(default=None, max_length=20)
    reported_at: datetime | None = None
    iletisim_ad: str | None = Field(default=None, max_length=120)
    iletisim_telefon: str | None = Field(default=None, max_length=20)
    customer_id: int | None = None
    address_id: int | None = None
    contact_id: int | None = None
    birim: str | None = Field(default=None, max_length=20)

    model_config = {"json_schema_extra": {"examples": [{"version": 1, "konu": "Düzeltilmiş konu"}]}}


class SerilerIn(BaseModel):
    seriler: list[str] = Field(default_factory=list, max_length=50)
    gerekce: str | None = Field(default=None, max_length=500)
    # Yeni eklenen serilerin okuma kaynağı (isteğe bağlı; verilmezse NULL).
    seri_okumalari: list[SeriOkumaIn] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def _okunanlari_kat(self) -> SerilerIn:
        self.seriler = _okumalari_serilere_kat(self.seriler, self.seri_okumalari)
        return self

    model_config = {"json_schema_extra": {"examples": [{"seriler": ["SN-1"]}]}}


class BagliIsIn(BaseModel):
    """Kapanmış işe bağlı yeni iş (M1.7). Verilmeyen alan önceki işten
    kopyalanır (müşteri, lokasyon, irtibat, cihaz, konu); açılış kuralları
    (talep eden kişi + telefon, lokasyon, tek cihaz) aynen uygulanır."""

    konu: str | None = Field(default=None, max_length=200)
    aciklama: str | None = Field(default=None, max_length=4000)
    tur: str | None = Field(default=None, max_length=20)
    oncelik: str | None = Field(default=None, max_length=10)
    talep_kanali: str | None = Field(default=None, max_length=20)
    reported_at: datetime | None = None
    iletisim_ad: str | None = Field(default=None, max_length=120)
    iletisim_telefon: str | None = Field(default=None, max_length=20)
    address_id: int | None = None
    contact_id: int | None = None
    # None = önceki işin aktif serileri; [] = cihazsız.
    seriler: list[str] | None = Field(default=None, max_length=50)
    # Önceki işte olmayan (yeni) serinin okuma kaynağı; önceki işin serisi devralınır.
    seri_okumalari: list[SeriOkumaIn] = Field(default_factory=list, max_length=50)
    mukerrer_gec: bool = False
    # Rol testi tur 2 (5_teknisyen B8): bağın türü (iliskili_is_id = önceki iş).
    # Verilmezse yalnız `onceki_is_id` bağı kurulur (eski davranış).
    iliski_turu: Literal["TEKRAR_ARIZA", "BAKIM_BULGUSU", "DEVAM"] | None = None

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "konu": "Arıza tekrarladı",
                    "talep_kanali": "TELEFON",
                    "iliski_turu": "TEKRAR_ARIZA",
                }
            ]
        }
    }


class KaliteOnayIn(BaseModel):
    version: int
    not_: str | None = Field(default=None, max_length=500, alias="not")

    model_config = {"populate_by_name": True, "json_schema_extra": {"examples": [{"version": 1}]}}


class KaliteRedIn(BaseModel):
    """Kalite reddi (rol testi tur 2): gerekçe ≥10 karakter; `hedef` ISLEMDE
    (kayıt/sonuç düzeltmesi) ya da PLANLAMADA (yeniden ziyaret, varsayılan)."""

    version: int
    gerekce: str = Field(max_length=500)
    hedef: Literal["ISLEMDE", "PLANLAMADA"] = "PLANLAMADA"

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"version": 3, "gerekce": "Etiket eksik, fotoğraf yok", "hedef": "ISLEMDE"}
            ]
        }
    }


class KaliteTopluSatir(BaseModel):
    id: int
    version: int


class KaliteTopluIn(BaseModel):
    """Toplu kalite onayı: her iş kendi `version`'ıyla (iyimser kilit)."""

    isler: list[KaliteTopluSatir] = Field(min_length=1, max_length=200)
    not_: str | None = Field(default=None, max_length=500, alias="not")

    model_config = {
        "populate_by_name": True,
        "json_schema_extra": {"examples": [{"isler": [{"id": 1, "version": 4}]}]},
    }


class TopluDurumIn(BaseModel):
    """Listeden toplu durum değişikliği: yalnız genel saha durumları
    (PLANLAMADA/YOLA_CIKILDI/SAHADA/ISLEMDE/ATOLYEDE). Bilgi isteyen geçişler
    (planla, bekleme, sonuç, iptal) tek tek kendi pencerelerinden yapılır."""

    isler: list[KaliteTopluSatir] = Field(min_length=1, max_length=200)
    hedef: Literal["PLANLAMADA", "YOLA_CIKILDI", "SAHADA", "ISLEMDE", "ATOLYEDE"]


class GeriAlIn(BaseModel):
    """Şef tamamlanmış/kapatılmış işi geri çeker (2026-12-25)."""

    version: int
    hedef: Literal["ISLEMDE", "PLANLAMADA"]
    gerekce: str = Field(min_length=3, max_length=500)

    model_config = {
        "json_schema_extra": {
            "examples": [{"version": 5, "hedef": "PLANLAMADA", "gerekce": "Arıza sürüyor"}]
        }
    }


class YolaCikisGeriAlIn(BaseModel):
    """Yönetici yola çıkışı geri alır (YOLA_CIKILDI → PLANLANDI); gerekçe ≥10."""

    version: int
    gerekce: str = Field(min_length=10, max_length=500)

    model_config = {
        "json_schema_extra": {"examples": [{"version": 5, "gerekce": "Yanlış işe basıldı"}]}
    }


class IliskiIn(BaseModel):
    iliskili_is_id: int | None = None
    iliski_turu: Literal["MUKERRER", "TEKRAR_ARIZA", "DEVAM"] | None = None

    model_config = {"json_schema_extra": {"examples": [{"iliskili_is_id": None}]}}


class DurumIn(BaseModel):
    """Genel saha durumu (PLANLAMADA/YOLA_CIKILDI/SAHADA/ISLEMDE/ATOLYEDE).

    Diğer hedefler kendi uçlarındadır: PLANLANDI planlama, BEKLEMEDE bekleme,
    TAMAMLANDI sonuç, KAPATILDI/IPTAL kapat/iptal (400). TEKRAR_ACILDI'ya
    hiçbir uçtan geçilmez (M1.7).
    """

    hedef: Literal[SERVIS_DURUMLARI]  # type: ignore[valid-type]
    beklenen_durum: Literal[SERVIS_DURUMLARI] | None = None  # type: ignore[valid-type]
    gerekce: str | None = Field(default=None, max_length=500)

    model_config = {"json_schema_extra": {"examples": [{"hedef": "ISLEMDE"}]}}


class KapatIn(BaseModel):
    beklenen_durum: Literal[SERVIS_DURUMLARI] | None = None  # type: ignore[valid-type]
    gerekce: str | None = Field(default=None, max_length=500)

    model_config = {"json_schema_extra": {"examples": [{}]}}


class GerekceIn(BaseModel):
    gerekce: str = Field(min_length=3, max_length=500)
    beklenen_durum: Literal[SERVIS_DURUMLARI] | None = None  # type: ignore[valid-type]

    model_config = {"json_schema_extra": {"examples": [{"gerekce": "Müşteri vazgeçti"}]}}


class BeklemeIn(BaseModel):
    neden: str = Field(min_length=1, max_length=30)
    aciklama: str | None = Field(default=None, max_length=500)
    beklenen_bitis_at: datetime | None = None
    # Ekranda görülen durum. TAMAMLANDI/KAPATILDI verilirse şef kapanmış işi
    # bilerek askıya alıyor demektir; verilmezse kapanmış iş bekletilmez (409).
    beklenen_durum: Literal[SERVIS_DURUMLARI] | None = None  # type: ignore[valid-type]

    model_config = {"json_schema_extra": {"examples": [{"neden": "MALZEME"}]}}


class BeklemeBitirIn(BaseModel):
    not_: str | None = Field(default=None, max_length=200, alias="not")

    model_config = {"populate_by_name": True, "json_schema_extra": {"examples": [{}]}}


class SonucIn(BaseModel):
    sonuc: Literal[SERVIS_SONUCLARI]  # type: ignore[valid-type]
    cozum_kanali: Literal[COZUM_KANALLARI]  # type: ignore[valid-type]
    yapilan_islem: str = Field(min_length=1, max_length=4000)
    ariza_nedeni_id: int | None = None
    saha_seri_no: str | None = Field(default=None, max_length=200)
    saha_bolge: str | None = Field(default=None, max_length=120)
    sure_eksik_onay: bool = False
    # Kapanışta okutulan cihaz serisi (cihazlı işte yerinde/atölyede tamamlarken zorunlu).
    kapanis_okuma: SeriOkumaIn | None = None

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"sonuc": "COZULDU", "cozum_kanali": "YERINDE", "yapilan_islem": "Kablo yenilendi"}
            ]
        }
    }


class NotIn(BaseModel):
    metin: str = Field(min_length=1, max_length=500)

    model_config = {"json_schema_extra": {"examples": [{"metin": "Müşteri aranacak"}]}}


class AtamaIn(BaseModel):
    atamalar: list[AtamaSatiriIn] = Field(default_factory=list, max_length=30)

    model_config = {"json_schema_extra": {"examples": [{"atamalar": []}]}}


class TopluAtamaIn(BaseModel):
    is_idler: list[int] = Field(min_length=1, max_length=1000)
    atamalar: list[AtamaSatiriIn] = Field(default_factory=list, max_length=30)
    mod: Literal["EKLE", "DEGISTIR"] = "DEGISTIR"


class ArizaNedeniIn(BaseModel):
    """Arıza nedeni ekle (`id` yok) / güncelle (`id` + `version`)."""

    id: int | None = None
    birim: str = Field(min_length=1, max_length=20)
    ad: str = Field(min_length=1, max_length=80)
    sira: int = Field(default=0, ge=0, le=999)
    is_active: bool = True
    version: int | None = None


class BeklemeNedeniIn(BaseModel):
    """Bekleme nedeni ekle/güncelle (kod anahtar; var olanda `version`)."""

    kod: str = Field(min_length=2, max_length=30)
    ad: str = Field(min_length=1, max_length=80)
    sla_durdurur: bool = False
    aciklama_zorunlu: bool = False
    sira: int = Field(default=0, ge=0, le=999)
    is_active: bool = True
    version: int | None = None


class OnayIn(BaseModel):
    tur: Literal["IMZA", "SOZLU", "BASILI_FORM", "ALINAMADI"]
    imzalayan_ad: str | None = Field(default=None, max_length=120)
    imzalayan_unvan: str | None = Field(default=None, max_length=80)
    ek_id: int | None = None
    eksik_nedeni: str | None = Field(default=None, max_length=300)

    model_config = {
        "json_schema_extra": {"examples": [{"tur": "ALINAMADI", "eksik_nedeni": "Yetkili yok"}]}
    }


class ZiyaretOnayIn(OnayIn):
    is_idler: list[int] = Field(min_length=1, max_length=100)


class EkipmandanIsIn(BaseModel):
    """Kütükten toplu "Servis işi aç" (E03-11 toplu işlem): seçili her ekipman
    için bir iş. Birim/müşteri/lokasyon/seri/irtibat ekipmandan gelir."""

    ekipman_idler: list[int] = Field(min_length=1, max_length=1000)
    tur: str = Field(default="ARIZA", min_length=1, max_length=20)
    konu: str = Field(min_length=1, max_length=200)
    talep_kanali: str = Field(min_length=1, max_length=20)
    oncelik: str = Field(default="NORMAL", max_length=10)
    aciklama: str | None = Field(default=None, max_length=4000)
    reported_at: datetime | None = None
    # Ekipmanın kayıtlı irtibatı yoksa kullanılır (talep eden kişi).
    iletisim_ad: str | None = Field(default=None, max_length=120)
    iletisim_telefon: str | None = Field(default=None, max_length=20)
    mukerrer_gec: bool = False
    # Geçiş/içe aktarma kaydı (KARARLAR 2026-11-05 §9.8): `servis.gecis_kaydi` +
    # gerekçe; kaynakta talep eden yoksa ad/telefon aranmaz, SLA ölçülmez.
    gecis_kaydi: bool = False
    gecis_gerekcesi: str | None = Field(default=None, max_length=500)

    model_config = {
        "json_schema_extra": {
            "examples": [
                {
                    "ekipman_idler": [1],
                    "konu": "Yıllık kontrol talebi",
                    "talep_kanali": "TELEFON",
                    "iletisim_ad": "Saha Yetkilisi",
                }
            ]
        }
    }


# --- Yardımcılar ----------------------------------------------------------------------


def _hata(exc: Exception) -> HTTPException:
    """Servis hatalarını HTTP koduna çevirir (00 §1.4; alt sınıf önce)."""
    if isinstance(exc, is_emirleri.IsEmriYetkiHatasi):
        return HTTPException(status.HTTP_403_FORBIDDEN, str(exc))
    if isinstance(exc, is_emirleri.IsEmriKapsamDisi | atama.AtamaKapsamDisi):
        return HTTPException(status.HTTP_404_NOT_FOUND, str(exc))
    if isinstance(exc, atama.AtamaSinirHatasi):
        return HTTPException(422, str(exc))
    if isinstance(exc, ServisGirdiHatasi | gecmis.KisiselVeriHatasi):
        return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    if isinstance(exc, ServisHatasi):
        return HTTPException(status.HTTP_409_CONFLICT, str(exc))
    return HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))


_HATALAR = (ServisHatasi, ServisGirdiHatasi, atama.AtamaSinirHatasi, gecmis.KisiselVeriHatasi)


def _hazir_degil(exc: NotImplementedError) -> HTTPException:
    return HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"Bu işlev henüz hazır değil ({exc})")


async def _kapsamli_is(db, so_id: int, user: User) -> ServiceOrder:
    """İşi KAPSAM SÜZGECİ uygulanarak getirir; yoksa 404 (yazmadan önce)."""
    so = await db.get(ServiceOrder, so_id)
    if so is None or so.is_deleted or await kapsam.is_erisimi_yok_mu(db, user, so):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Servis işi bulunamadı")
    return so


def _irtibat_tam(user: User) -> bool:
    return user.has("servis.yaz") or user.has("servis.irtibat_gor")


def _telefon(user: User, deger: str | None) -> str | None:
    return deger if _irtibat_tam(user) else kvkk.maskele(deger)


def _gecmis_bilgi(user: User, so: ServiceOrder) -> dict[str, Any] | None:
    """Geçmiş servis kaydı ayrıntısı; ek telefon irtibat yetkisi olmayana gitmez."""
    if so.gecmis_bilgi is None:
        return None
    if _irtibat_tam(user):
        return so.gecmis_bilgi
    return {k: v for k, v in so.gecmis_bilgi.items() if k != "ek_iletisim"}


def _beklenen(so: ServiceOrder, beklenen: str | None) -> None:
    if beklenen is not None and so.status != beklenen:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"İşin durumu değişmiş ({is_emirleri.DURUM_ADLARI[so.status]}); sayfayı yenileyin",
        )


async def _kisi_adlari(db, kimlikler: set[int]) -> dict[int, str]:
    kimlikler = {k for k in kimlikler if k is not None}
    if not kimlikler:
        return {}
    satirlar = await db.execute(select(User.id, User.full_name).where(User.id.in_(kimlikler)))
    return dict(satirlar.all())


async def _ekipler(db, so_idler: list[int]) -> dict[int, list[ServiceOrderAssignment]]:
    sonuc: dict[int, list[ServiceOrderAssignment]] = {i: [] for i in so_idler}
    if not so_idler:
        return sonuc
    for a in (
        await db.scalars(
            select(ServiceOrderAssignment)
            .where(
                ServiceOrderAssignment.service_order_id.in_(so_idler),
                ServiceOrderAssignment.removed_at.is_(None),
            )
            .order_by(ServiceOrderAssignment.is_lead.desc(), ServiceOrderAssignment.id)
        )
    ).all():
        sonuc[a.service_order_id].append(a)
    return sonuc


async def _satirlar(db, sos: list[ServiceOrder], user: User) -> list[dict[str, Any]]:
    """Liste satırları (toplu sorgularla)."""
    idler = [s.id for s in sos]
    musteriler = await is_emirleri.musteri_ozetleri(
        db, {s.customer_id for s in sos if s.customer_id}
    )
    lokasyonlar = await is_emirleri.lokasyon_ozetleri(
        db, {s.address_id for s in sos if s.address_id}
    )
    ekipler = await _ekipler(db, idler)
    adlar = await _kisi_adlari(
        db, {a.user_id for e in ekipler.values() for a in e} | {s.created_by for s in sos}
    )
    beklemeler = await is_emirleri.aktif_bekleme_nedenleri(db, idler)
    satirlar = []
    for s in sos:
        ekip = ekipler.get(s.id, [])
        sorumlu = next((a for a in ekip if a.is_lead), None)
        satirlar.append(
            {
                "id": s.id,
                "so_no": s.so_no,
                "birim": s.birim,
                "tur": s.tur,
                "kategori": s.kategori,
                "calisma_yeri": s.calisma_yeri,
                "status": s.status,
                "durum_grubu": durum_grubu_hesapla(s.status),
                "oncelik": s.oncelik,
                "musteri": musteriler.get(s.customer_id) if s.customer_id else None,
                "customer_name_raw": s.customer_name_raw,
                "location_raw": s.location_raw,
                "gecmis_kayit": s.gecmis_bilgi is not None,
                "is_emri_veren": s.is_emri_veren,
                "lokasyon": lokasyonlar.get(s.address_id) if s.address_id else None,
                "konu": s.konu,
                "seriler": [x.seri_no for x in s.seriler if x.is_active and x.seri_no],
                # 2026-12-04: ekipman sütununda cihaz tipi, kısa ve büyük harfle
                # (X-RAY, KMD, TELSİZ, RÖLE); eski kayıtta bakım formundan/modelden.
                "cihaz_tipleri": cihaz_notlari.ekipman_tipleri(list(s.seriler), s.konu),
                "talep_kanali": s.talep_kanali,
                "reported_at": s.reported_at,
                "created_at": s.created_at,
                "completed_at": s.completed_at,
                "closed_at": s.closed_at,
                "sorumlu": (
                    {"id": sorumlu.user_id, "ad": adlar.get(sorumlu.user_id)} if sorumlu else None
                ),
                "ekip_sayisi": len(ekip),
                # Kaydı açan personel (2026-11-30, listede bildirenin yanında).
                "acan": (
                    {"id": s.created_by, "ad": adlar.get(s.created_by)} if s.created_by else None
                ),
                "iletisim_ad": s.iletisim_ad,
                "iletisim_telefon": _telefon(user, s.iletisim_telefon),
                "aktif_bekleme": beklemeler.get(s.id),
                "reopen_count": s.reopen_count,
                "onceki_is_id": s.onceki_is_id,
                "kalite_onay_at": s.kalite_onay_at,
                "version": s.version,
                # Listedeki hızlı durum menüsü (sağ tık / ⋯, 2026-11-18): yalnız
                # kullanıcının yetkili olduğu geçişler; kurallar detaydakiyle aynı.
                "gecisler": [g for g in is_emirleri.gecis_secenekleri(s, user) if g["yetkili"]],
            }
        )
    return satirlar


async def _detay(db, so: ServiceOrder, user: User, clock) -> dict[str, Any]:
    """Tek iş çıktısı (gömülü müşteri/lokasyon/irtibat — teknisyende `hesap.gor` yok)."""
    from app.models import Contact

    await db.refresh(so)
    (satir,) = await _satirlar(db, [so], user)
    ekip = await atama.aktif_ekip(db, so)
    kisiler = await db.execute(
        select(User.id, User.full_name, User.giris_acik).where(
            User.id.in_({a.user_id for a in ekip} or {0})
        )
    )
    kisi_harita = {i: (ad, giris) for i, ad, giris in kisiler.all()}
    irtibat = None
    if so.contact_id is not None:
        kisi = await db.get(Contact, so.contact_id)
        if kisi is not None:
            irtibat = {
                "id": kisi.id,
                "full_name": kisi.full_name,
                "unvan": kisi.title,
                "telefon": _telefon(user, kisi.phone),
            }
    aktif = await bekletme.aktif_bekleme(db, so)
    bekleme = None
    if aktif is not None:
        neden = await db.scalar(
            select(ServiceHoldReason).where(ServiceHoldReason.kod == aktif.neden)
        )
        bekleme = {
            "id": aktif.id,
            "neden": aktif.neden,
            "neden_adi": neden.ad if neden else aktif.neden,
            "aciklama": aktif.aciklama,
            "onceki_durum": aktif.onceki_durum,
            "started_at": aktif.started_at,
            "beklenen_bitis_at": aktif.beklenen_bitis_at,
            "sla_durdurur": aktif.sla_durdurur,
        }
    gecerli = await sonuc.gecerli_sonuc(db, so)
    aktif_seriler = await is_emirleri.aktif_seriler(db, so)
    okutma_acik = await seri_okutma.acik_mi(db)
    sonuc_cikti = None
    if gecerli is not None:
        neden_adi = None
        if gecerli.ariza_nedeni_id is not None:
            ariza = await db.get(ServiceFaultReason, gecerli.ariza_nedeni_id)
            neden_adi = ariza.ad if ariza else None
        sonuc_cikti = {
            "id": gecerli.id,
            "sonuc": gecerli.sonuc,
            "cozum_kanali": gecerli.cozum_kanali,
            "yapilan_islem": gecerli.yapilan_islem,
            "ariza_nedeni_id": gecerli.ariza_nedeni_id,
            "ariza_nedeni": neden_adi,
            "saha_seri_no": gecerli.saha_seri_no,
            "saha_bolge": gecerli.saha_bolge,
            "created_at": gecerli.created_at,
            **seri_okutma.kapanis_ozeti(gecerli, [s.seri_norm for s in aktif_seriler]),
        }
    bekleme_dk = await bekletme.toplam_bekleme_dk(db, [so.id], clock)
    satir.update(
        {
            "address_id": so.address_id,
            "customer_id": so.customer_id,
            "contact_id": so.contact_id,
            "irtibat": irtibat,
            "proje": so.proje,
            "sistem": so.sistem,
            "nitelikler": so.nitelikler,
            "nitelik_sorulur": role_montaj.nitelik_sorulur_mu(so.birim, so.tur),
            "role_montaj_eksik": await role_montaj.eksikler(db, so),
            "cihazsiz": seri_okutma.cihazsiz_mi(so, aktif_seriler),
            "cihaz_bilgisi_kurali": cihaz_bilgisi.kural(so),
            "cihaz_bilgisi_eksik": await cihaz_bilgisi.eksikler(db, so),
            "aciklama": so.aciklama,
            "arac_plaka": so.arac_plaka,
            "gecmis_bilgi": _gecmis_bilgi(user, so),
            "seriler": [
                {
                    "id": x.id,
                    "seri_no": x.seri_no,
                    "seri_norm": x.seri_norm,
                    "okuma_kaynagi": x.okuma_kaynagi,
                    "elle_gerekce": x.elle_gerekce,
                    "elle_aciklama": x.elle_aciklama,
                    "okuma_etiketi": seri_okutma.etiket(
                        x.okuma_kaynagi, x.elle_gerekce, x.elle_aciklama
                    ),
                    **cihaz_notlari.cikti(x),
                    "bakim_formu": x.bakim_formu,
                    "bakim_formu_tamam": servis_bakim_formu.tamam_mi(x.bakim_formu),
                }
                for x in aktif_seriler
            ],
            "programlama": await programlama.cikti(db, so, user, len(aktif_seriler))
            if so.tur == programlama.PROGRAMLAMA_TURU
            else None,
            # Cihazlı işte açılış/kapanış okutması isteniyor mu (ekran alanı gösterir).
            "seri_okutma_zorunlu": okutma_acik
            and seri_okutma.kapsamda(so.tur, gecis=so.sla_kaynak == "GECIS")
            and not seri_okutma.cihazsiz_mi(so, aktif_seriler),
            "ekip": [
                {
                    "user_id": a.user_id,
                    "ad": kisi_harita.get(a.user_id, ("?", True))[0],
                    "giris_acik": kisi_harita.get(a.user_id, ("?", True))[1],
                    "rol": a.rol,
                    "is_lead": a.is_lead,
                    "assigned_at": a.assigned_at,
                }
                for a in ekip
            ],
            "bekleme": bekleme,
            "bekleme_dk_toplam": bekleme_dk.get(so.id, 0),
            "sonuc": sonuc_cikti,
            "first_completed_at": so.first_completed_at,
            "cancelled_at": so.cancelled_at,
            "cancel_reason": so.cancel_reason,
            "equipment_id": so.equipment_id,
            "iliskili_isler": await is_emirleri.bagli_isler(db, user, so),
            "kalite": await is_emirleri.kalite_durumu(db, so, user),
            "sure_durumu": await _sure_durumu(db, so),
            "sonraki_durumlar": is_emirleri.sonraki_durumlar(so),
            "gecisler": is_emirleri.gecis_secenekleri(so, user),
            "updated_at": so.updated_at,
        }
    )
    return satir


async def _sure_durumu(db, so: ServiceOrder) -> str:
    """Süre özeti durumu (TAM/KISMI/EKSIK/BEKLENMIYOR) — kapanmış işte
    "süre eksik" işareti için (M1.10/M9.4: kayıt yoksa EKSIK, 0 değil)."""
    from app.services.teknik_servis import zaman

    return (await zaman.sure_ozeti(db, so.id)).sure_durumu


def _girdi(payload: IsAcIn) -> is_emirleri.ServisIsiGirdisi:
    return is_emirleri.ServisIsiGirdisi(
        birim=payload.birim,
        tur=payload.tur,
        konu=payload.konu,
        customer_id=payload.customer_id,
        address_id=payload.address_id,
        contact_id=payload.contact_id,
        oncelik=payload.oncelik,
        talep_kanali=payload.talep_kanali,
        reported_at=payload.reported_at,
        iletisim_ad=payload.iletisim_ad,
        iletisim_telefon=payload.iletisim_telefon,
        proje=payload.proje,
        sistem=payload.sistem,
        aciklama=payload.aciklama,
        seriler=list(payload.seriler),
        iliskili_is_id=payload.iliskili_is_id,
        iliski_turu=payload.iliski_turu,
        gecis_kaydi=payload.gecis_kaydi,
        nitelikler=payload.nitelikler,
        nitelik_zorunlu=True,
        calisma_yeri=payload.calisma_yeri,
        seri_okumalari=_okumalar(payload.seri_okumalari),
        okutma_denetimi=True,
        cihaz_gruplari=[
            is_emirleri.CihazGrubu(marka=g.marka, model=g.model, adet=g.adet)
            for g in payload.cihaz_gruplari
        ],
        serisiz_cihazlar=[c.model_dump(exclude_unset=True) for c in payload.serisiz_cihazlar],
    )


GECIS_GEREKCE_ALT = 10


def _acilis_yetkisi(payload: IsAcIn, user: User) -> None:
    """Tür ve geçiş kaydı yetkisi (rol testi B3/B5).

    `servis.yaz` olmayan (yalnız `servis.kurulum_ac`) kullanıcı yalnız KURULUM
    açar. Geçiş kaydı `servis.gecis_kaydi` ve gerekçe ister: SLA ölçülmediği
    için gerekçesiz/izinsiz kullanılırsa SLA'dan kaçış yolu olurdu.
    """
    if not user.has("servis.yaz") and payload.tur != "KURULUM":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Yalnız Kurulum işi açabilirsiniz (servis.kurulum_ac)",
        )
    _gecis_dogrula(payload.gecis_kaydi, payload.gecis_gerekcesi, user)


def _gecis_dogrula(gecis: bool, gerekce: str | None, user: User) -> None:
    if not gecis:
        return
    if not user.has("servis.gecis_kaydi"):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Geçiş kaydı için yetkiniz yok (servis.gecis_kaydi)"
        )
    if len((gerekce or "").strip()) < GECIS_GEREKCE_ALT:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Geçiş kaydında gerekçe zorunlu (en az {GECIS_GEREKCE_ALT} karakter)",
        )


async def _talep_bilgisi_dogrula(
    db,
    address_id: int | None,
    contact_id: int | None,
    iletisim_ad: str | None,
    iletisim_telefon: str | None,
    *,
    gecis: bool = False,
) -> None:
    """M1.2 (Faz A): ekrandan açılan işte talep eden kişinin adı + telefonu
    zorunlu. Lokasyon 2026-11-24 sahip kararıyla İSTEĞE BAĞLI (elden/kargo
    gelen cihazda, lokasyonu tanımlanmamış müşteride iş açılabilmeli);
    `address_id` parametresi imza uyumu için durur. Ad/telefon elle girilir ya da seçilen irtibat
    kişisinin kaydından gelir. PB ve sistem açılışları (bakım üretimi,
    atölye kabulü, kiralama, bakım bulgusu) bu kapıdan geçmez.

    Geçiş kaydında (`servis.gecis_kaydi` + gerekçe; KARARLAR 2026-11-05 §9.8)
    kaynak listede talep eden kişi yoksa ad/telefon aranmaz. Kişi sahada/ilk
    aramada işin irtibatına girilir."""
    from app.models import Contact

    del address_id
    eksik = []
    kisi = await db.get(Contact, contact_id) if contact_id is not None else None
    ad = (iletisim_ad or "").strip() or (kisi.full_name if kisi is not None else "")
    telefon = (iletisim_telefon or "").strip() or ((kisi.phone or "") if kisi is not None else "")
    if not gecis and not (ad or "").strip():
        eksik.append("talep eden kişinin adı")
    if not gecis and not telefon.strip():
        eksik.append("talep eden kişinin telefonu")
    if eksik:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Zorunlu alan eksik: " + ", ".join(eksik))


async def _acilis_on_kontrol(
    db, payload: IsAcIn, user: User, *, talep_zorunlu: bool = True
) -> list[dict[str, Any]]:
    """Ekran açılışının ortak kuralları (TS-020/029). Uyarı listesini döner.

    Kapsam: hedef birim kullanıcının birimlerinde olmalı (TUMU her birime
    açar) → aksi 404; müşteri temsilcisinin kapsamı dışındaki hesap 404.
    """
    _acilis_yetkisi(payload, user)
    if payload.birim not in BIRIM_KODLARI:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Bilinmeyen birim: {payload.birim}")
    # Şirket ayrımı (KARARLAR 2026-11-04 §1): birim etkin şirketin değilse 403 +
    # makine okunur kod (birim bilinen bir katalog öğesi; gizlemenin anlamı yok).
    # Kapsam kontrolünden ÖNCE: TUMU yönetici de yanlış şirkette iş açamaz.
    if not sirketler.birim_etkin_sirkette_mi(user, payload.birim):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"kod": "SIRKET_DISI_BIRIM", "mesaj": sirketler.sirket_disi_mesaji(user)},
        )
    if kapsam.birim_disinda_mi(user, payload.birim, birimsiz_gorunur=False):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Birim bulunamadı")
    if payload.tur not in is_emirleri.TUR_KURALLARI:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Bilinmeyen servis işi türü: {payload.tur}"
        )
    if is_emirleri.TUR_KURALLARI[payload.tur].yalniz_sistem:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"'{is_emirleri.TUR_ADLARI[payload.tur]}' işi bu ekrandan açılamaz",
        )
    if payload.talep_kanali is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Talep kanalı zorunlu")
    if payload.talep_kanali not in TALEP_KANALLARI or payload.talep_kanali == "BAKIM_OTOMATIK":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Geçersiz talep kanalı: {payload.talep_kanali}"
        )
    if await hesap_kapsam_disinda_mi(db, user, payload.customer_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Müşteri bulunamadı")
    await _talep_bilgisi_dogrula(
        db,
        payload.address_id,
        payload.contact_id,
        payload.iletisim_ad,
        payload.iletisim_telefon,
        gecis=payload.gecis_kaydi or not talep_zorunlu,
    )
    if (
        payload.iliski_turu is not None
        and payload.iliski_turu not in is_emirleri.EKRAN_ILISKI_TURLERI
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Bu ilişki türü ekrandan seçilemez")
    try:
        mukerrer, kapsam_disi = await is_emirleri.mukerrer_adaylari(db, user, payload.seriler)
    except _HATALAR as exc:
        raise _hata(exc) from exc
    if (mukerrer or kapsam_disi) and not payload.mukerrer_gec:
        mesaj = "Aynı seri numarasıyla açık servis işi var"
        if mukerrer:
            mesaj += ": " + ", ".join(m["so_no"] for m in mukerrer)
        elif kapsam_disi:
            mesaj += " (başka birimde açık kayıt var)"
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {
                "kod": "MUKERRER",
                "mesaj": mesaj,
                "mevcut_isler": mukerrer,
                "kapsam_disi_var": kapsam_disi,
            },
        )
    uyarilar = []
    for m in mukerrer:
        uyarilar.append({"kod": "MUKERRER_GECILDI", "so_no": m["so_no"], "id": m["id"]})
    # Aynı lokasyondaki açık işler TEK uyarıda toplanır (rol testi B9): 1 cihaz
    # = 1 iş kuralıyla aynı tesiste 6 bakım açılırken 6. işte 5 ayrı uyarı
    # çıkıyordu. `so_no`/`id` ilk iş (geri uyum); hepsi `isler`'de.
    ayni = await is_emirleri.ayni_lokasyon_acik_isler(
        db, user, payload.customer_id, payload.address_id
    )
    if ayni:
        uyarilar.append(
            {
                "kod": "AYNI_LOKASYON",
                "so_no": ayni[0]["so_no"],
                "id": ayni[0]["id"],
                "adet": len(ayni),
                "isler": [{"id": a["id"], "so_no": a["so_no"]} for a in ayni],
            }
        )
    return uyarilar


async def _acilis_denetimi(db, so: ServiceOrder, user: User, request: Request, eylem: str) -> None:
    await audit.log(
        db,
        "service_orders",
        eylem,
        entity_id=so.id,
        new_value={"so_no": so.so_no, "birim": so.birim, "tur": so.tur, "status": so.status},
        user_id=user.id,
        ip=client_ip(request),
        is_personal_data=bool(so.iletisim_ad or so.iletisim_telefon),
    )


# --- Form verileri, mükerrer kontrolü ------------------------------------------------


@router.get("/isler/kutuk-cihazlari", response_model=None)
async def kutuk_cihazlari(
    db: DbDep,
    user: Okuyucu,
    birim: str = Query(max_length=20),
    musteri_id: int = Query(),
    adres_id: int | None = None,
) -> list[dict[str, Any]]:
    """İş açma formu: müşterinin (tesisin) kütükteki cihazları ve kayıtlı
    frekansları (KARARLAR §12). Kapsam ekipman listesiyle aynı."""
    return await cihaz_bilgisi.musteri_cihazlari(
        db, user, birim=birim, musteri_id=musteri_id, adres_id=adres_id
    )


@router.get("/isler/marka-modelleri", response_model=None)
async def marka_modelleri(
    db: DbDep, user: Okuyucu, birim: str | None = Query(default=None, max_length=20)
) -> list[dict[str, Any]]:
    """İş açma formu: cihaz marka/model açılır listesi (2026-11-30). Listede
    olmayan marka/model ekranda "Diğer" ile elle yazılır. Birim seçilmemişse
    etkin şirketin birimleri esas alınır (başka şirketin markası gelmez)."""
    birimler = frozenset({birim}) if birim else sirketler.etkin_birimler(user)
    return await cihaz_notlari.marka_modelleri(db, birimler)


@router.get("/isler/cihaz-tipleri", response_model=None)
async def cihaz_tipleri(
    db: DbDep, user: Okuyucu, birim: str | None = Query(default=None, max_length=20)
) -> list[str]:
    """İş açma formu: birimin cihaz tipi önerileri (2026-12-04). Listede olmayan
    tip elle yazılır. Birim seçilmemişse etkin şirketin birimleri esas alınır."""
    birimler = frozenset({birim}) if birim else sirketler.etkin_birimler(user)
    return await cihaz_notlari.cihaz_tipleri(db, birimler)


@router.get("/isler/form-verileri", response_model=None)
async def form_verileri(db: DbDep, user: SozlukOkuyucu) -> dict[str, Any]:
    """Açılış/filtre formu sözlükleri (tek kaynak: model tuple'ları ve kataloglar)."""
    # TUMU: etkin şirketin bütün birimleri; diğerleri kendi birimleri (kesişim).
    birimler = kapsam.gorunur_birimler(user)
    nedenler = await bekletme.neden_katalogu(db)
    return {
        "birimler": [{"kod": b, "ad": BIRIMLER[b]} for b in birimler],
        "turler": [
            {
                "kod": t,
                "ad": is_emirleri.TUR_ADLARI[t],
                "kategori": k.kategori,
                "seri_zorunlu": k.seri_zorunlu,
                "ekrandan": not k.yalniz_sistem,
                # None = her birimde açılır; dolu ise yalnız bu birimlerde.
                "birimler": sorted(k.birim_kisiti) if k.birim_kisiti else None,
            }
            for t, k in is_emirleri.TUR_KURALLARI.items()
        ],
        "kategoriler": [{"kod": k, "ad": a} for k, a in is_emirleri.KATEGORI_ADLARI.items()],
        "durumlar": [{"kod": d, "ad": is_emirleri.DURUM_ADLARI[d]} for d in SERVIS_DURUMLARI],
        "durum_gruplari": {g: sorted(v) for g, v in DURUM_GRUPLARI.items()},
        "oncelikler": list(ONCELIKLER),
        "talep_kanallari": [{"kod": k, "ad": a} for k, a in is_emirleri.KANAL_ADLARI.items()],
        # Cihaz başına aksesuar kutucukları (atölye kabulüyle aynı liste).
        # 2026-12-03: Güvenlik Servis Bakım Formu şablonları (cihaz başına).
        "bakim_formu": servis_bakim_formu.sozluk(),
        # 2026-12-03: Güvenlik Teknik Servis Formu kutuları.
        "teknik_servis_formu": guvenlik_formlari.sozluk(),
        "aksesuar_turleri": [
            {"kod": k, "ad": atolye_svc.AKSESUAR_ADLARI[k]} for k in AKSESUAR_TURLERI
        ],
        # 2026-12-03: Güvenlik işinde telsiz aksesuarları yok (birim → izinli türler).
        "birim_aksesuarlari": {b: list(t) for b, t in cihaz_notlari.BIRIM_AKSESUARLARI.items()},
        "iliski_turleri": [
            {"kod": k, "ad": is_emirleri.ILISKI_ADLARI[k]} for k in is_emirleri.EKRAN_ILISKI_TURLERI
        ],
        "sonuclar": [{"kod": k, "ad": sonuc.SONUC_ADLARI[k]} for k in SERVIS_SONUCLARI],
        "cozum_kanallari": [{"kod": k, "ad": sonuc.KANAL_ADLARI[k]} for k in COZUM_KANALLARI],
        "bekleme_nedenleri": [
            {"kod": n.kod, "ad": n.ad, "aciklama_zorunlu": n.aciklama_zorunlu} for n in nedenler
        ],
        "olay_turleri": [{"kod": k, "ad": a} for k, a in gecmis.OLAY_ADLARI.items()],
        "seri_okutma": {
            "zorunlu": await seri_okutma.acik_mi(db),
            "cihazli_turler": sorted(seri_okutma.CIHAZLI_TURLER),
            "elle_gerekceleri": [
                {"kod": k, "ad": a} for k, a in seri_okutma.ELLE_GEREKCE_ADLARI.items()
            ],
        },
    }


@router.get("/isler/mukerrer-kontrol", response_model=None)
async def mukerrer_kontrol(
    db: DbDep,
    user: Okuyucu,
    seri: Annotated[list[str] | None, Query(max_length=50)] = None,
    musteri_id: int | None = None,
    adres_id: int | None = None,
    haric_id: int | None = None,
) -> dict[str, Any]:
    """Form canlı uyarısı: açık işte aynı seri (kapsam dışı numara verilmez) ve
    aynı müşteri + lokasyonda açık iş (yalnız uyarı)."""
    try:
        mukerrer, kapsam_disi = await is_emirleri.mukerrer_adaylari(
            db, user, seri or [], haric_id=haric_id
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    ayni = []
    if musteri_id is not None and not await hesap_kapsam_disinda_mi(db, user, musteri_id):
        ayni = await is_emirleri.ayni_lokasyon_acik_isler(
            db, user, musteri_id, adres_id, haric_id=haric_id
        )
    return {"mukerrer": mukerrer, "kapsam_disi_var": kapsam_disi, "ayni_lokasyon": ayni}


# --- Liste ve Excel (TS-026) ------------------------------------------------------------


def _filtre(
    birim, kategori, tur, durum, durum_grubu_, oncelik, musteri_id, adres_id, teknisyen_id,
    atanmamis, bas, bit, q, kapali_dahil, kpi, donem, siralama, kalite=None, sef_id=None,
    sonuc_=None, alan=None, gecmis=None,
) -> is_emirleri.ListeFiltresi:  # fmt: skip
    return is_emirleri.ListeFiltresi(
        birim=birim,
        kategori=kategori,
        tur=tur,
        durum=list(durum or []),
        durum_grubu=durum_grubu_,
        oncelik=oncelik,
        musteri_id=musteri_id,
        adres_id=adres_id,
        teknisyen_id=teknisyen_id,
        atanmamis=atanmamis,
        bas=bas,
        bit=bit,
        q=q,
        kapali_dahil=kapali_dahil,
        kpi=kpi,
        donem=donem,
        siralama=siralama,
        kalite=kalite,
        sef_id=sef_id,
        sonuc=sonuc_,
        alan=alan,
        gecmis=gecmis,
    )


def _sorgu(user: User, f: is_emirleri.ListeFiltresi, clock):
    try:
        return is_emirleri.liste_sorgusu(user, f, clock)
    except NotImplementedError as exc:
        raise _hazir_degil(exc) from exc
    except (ValueError, KeyError) as exc:
        if isinstance(exc, ServisHatasi):
            raise _hata(exc) from exc
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/isler", response_model=None)
async def listele(
    db: DbDep,
    clock: ClockDep,
    user: Okuyucu,
    response: Response,
    birim: str | None = None,
    kategori: str | None = None,
    tur: str | None = None,
    durum: Annotated[list[str] | None, Query()] = None,
    durum_grubu: str | None = None,
    oncelik: str | None = None,
    musteri_id: int | None = None,
    adres_id: int | None = None,
    teknisyen_id: int | None = None,
    atanmamis: bool = False,
    bas: date | None = None,
    bit: date | None = None,
    q: str | None = Query(default=None, max_length=100),
    kapali_dahil: bool = False,
    kpi: str | None = Query(default=None, max_length=40),
    donem: str | None = Query(default=None, max_length=20),
    siralama: str = "yeni",
    kalite: str | None = Query(default=None, max_length=10),
    sef_id: int | None = None,
    sonuc_: Annotated[str | None, Query(alias="sonuc", max_length=20)] = None,
    alan: str | None = Query(default=None, max_length=10),
    gecmis: bool | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    """Servis işleri (sunucu süzgeci, SQL'de kapsam, sayfalı; `X-Toplam-Kayit`).

    Parametresiz: açık işler + son 90 günde kapananlar. `kpi=<kod>` panel
    kutusunun AYNI süzgecidir (sayı = liste). `kalite=BEKLEYEN` kalite onayı
    bekleyen tamamlanmış işler (Faz A). `sonuc=TEKLIF_SUNULACAK` geçerli sonucu
    "teklif sunulacak" olan işler (rol testi tur 2, satış destek listesi).
    """
    f = _filtre(
        birim, kategori, tur, durum, durum_grubu, oncelik, musteri_id, adres_id, teknisyen_id,
        atanmamis, bas, bit, q, kapali_dahil, kpi, donem, siralama, kalite, sef_id, sonuc_,
        alan, gecmis,
    )  # fmt: skip
    stmt = _sorgu(user, f, clock)
    satirlar = await sayfala(db, response, stmt, limit=limit, offset=offset)
    return await _satirlar(db, [s for (s,) in satirlar], user)


_EXCEL_SUTUNLARI = [
    export_svc.Sutun("İş No", "metin"),
    export_svc.Sutun("Birim"),
    export_svc.Sutun("Tür"),
    export_svc.Sutun("Kategori"),
    export_svc.Sutun("Durum"),
    export_svc.Sutun("Durum Grubu"),
    export_svc.Sutun("Öncelik"),
    export_svc.Sutun("Müşteri"),
    export_svc.Sutun("Lokasyon"),
    export_svc.Sutun("İl"),
    export_svc.Sutun("Konu"),
    export_svc.Sutun("Seri No", "metin"),
    export_svc.Sutun("Talep Kanalı"),
    export_svc.Sutun("Bildirim", "zaman"),
    export_svc.Sutun("Açılış", "zaman"),
    export_svc.Sutun("Tamamlanma", "zaman"),
    export_svc.Sutun("Kapanış", "zaman"),
    export_svc.Sutun("Sorumlu"),
    export_svc.Sutun("Ekip"),
    export_svc.Sutun("İrtibat"),
    export_svc.Sutun("Telefon", "metin"),
    export_svc.Sutun("Yapılan İşlem"),
    export_svc.Sutun("Arıza Nedeni"),
    export_svc.Sutun("Sonuç"),
    export_svc.Sutun("Çözüm Kanalı"),
    export_svc.Sutun("Bekleme (dk)", "tamsayi"),
    export_svc.Sutun("Yeniden Açılma", "tamsayi"),
]


@router.get("/isler.xlsx")
async def disa_aktar(
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: Aktarici,
    birim: str | None = None,
    kategori: str | None = None,
    tur: str | None = None,
    durum: Annotated[list[str] | None, Query()] = None,
    durum_grubu: str | None = None,
    oncelik: str | None = None,
    musteri_id: int | None = None,
    adres_id: int | None = None,
    teknisyen_id: int | None = None,
    atanmamis: bool = False,
    bas: date | None = None,
    bit: date | None = None,
    q: str | None = Query(default=None, max_length=100),
    kapali_dahil: bool = False,
    kpi: str | None = Query(default=None, max_length=40),
    donem: str | None = Query(default=None, max_length=20),
    siralama: str = "yeni",
    kalite: str | None = Query(default=None, max_length=10),
    sonuc_: Annotated[str | None, Query(alias="sonuc", max_length=20)] = None,
    alan: str | None = Query(default=None, max_length=10),
    gecmis: bool | None = None,
) -> Response:
    """Ekrandaki süzgecin AYNISIYLA Excel (Servis İşleri + Durum Özeti).

    `X-Toplam-Kayit` = Excel satır sayısı = liste toplamı. Seri/iş no/telefon
    METİN, tarihler Türkiye saatiyle gerçek tarih hücresi. Telefon kurala göre
    maskeli. Kişisel veri dışa aktarımı olarak denetime yazılır.
    """
    f = _filtre(
        birim, kategori, tur, durum, durum_grubu, oncelik, musteri_id, adres_id, teknisyen_id,
        atanmamis, bas, bit, q, kapali_dahil, kpi, donem, siralama, kalite, sonuc_=sonuc_,
        alan=alan, gecmis=gecmis,
    )  # fmt: skip
    stmt = _sorgu(user, f, clock)
    toplam = await db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    if (toplam or 0) > EXCEL_UST_SINIR:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"{toplam} kayıt var; Excel en çok {EXCEL_UST_SINIR} satır alır, süzgeci daraltın",
        )
    sos = list((await db.scalars(stmt.order_by(ServiceOrder.id))).all())
    satirlar = await _satirlar(db, sos, user)
    idler = [s.id for s in sos]
    ekipler = await _ekipler(db, idler)
    adlar = await _kisi_adlari(db, {a.user_id for e in ekipler.values() for a in e})
    sonuclar: dict[int, ServiceResult] = {}
    if idler:
        for r in (
            await db.scalars(
                select(ServiceResult)
                .where(
                    ServiceResult.service_order_id.in_(idler), ServiceResult.gecersiz_at.is_(None)
                )
                .order_by(ServiceResult.id)
            )
        ).all():
            sonuclar[r.service_order_id] = r
    nedenler = {
        n.id: n.ad
        for n in (
            await db.scalars(
                select(ServiceFaultReason).where(
                    ServiceFaultReason.id.in_(
                        {r.ariza_nedeni_id for r in sonuclar.values() if r.ariza_nedeni_id} or {0}
                    )
                )
            )
        ).all()
    }
    bekleme_dk = await bekletme.toplam_bekleme_dk(db, idler, clock)
    tablo = []
    ozet: dict[str, dict[str, int]] = {}
    for s, satir in zip(sos, satirlar, strict=True):
        r = sonuclar.get(s.id)
        ekip = ekipler.get(s.id, [])
        lok = satir["lokasyon"] or {}
        tablo.append(
            [
                s.so_no,
                BIRIMLER.get(s.birim, s.birim),
                is_emirleri.TUR_ADLARI.get(s.tur, s.tur),
                is_emirleri.KATEGORI_ADLARI.get(s.kategori, s.kategori),
                is_emirleri.DURUM_ADLARI.get(s.status, s.status),
                durum_grubu_hesapla(s.status),
                s.oncelik,
                (satir["musteri"] or {}).get("title") or s.customer_name_raw,
                lok.get("ad"),
                lok.get("il"),
                s.konu,
                ", ".join(satir["seriler"]),
                is_emirleri.KANAL_ADLARI.get(s.talep_kanali or "", s.talep_kanali),
                s.reported_at,
                s.created_at,
                s.completed_at,
                s.closed_at,
                (satir["sorumlu"] or {}).get("ad"),
                ", ".join(adlar.get(a.user_id, "?") for a in ekip),
                s.iletisim_ad,
                satir["iletisim_telefon"],
                r.yapilan_islem if r else None,
                nedenler.get(r.ariza_nedeni_id) if r and r.ariza_nedeni_id else None,
                sonuc.SONUC_ADLARI.get(r.sonuc) if r else None,
                sonuc.KANAL_ADLARI.get(r.cozum_kanali) if r else None,
                bekleme_dk.get(s.id, 0),
                s.reopen_count,
            ]
        )
        ozet.setdefault(s.birim, {})
        ozet[s.birim][s.status] = ozet[s.birim].get(s.status, 0) + 1
    ozet_basliklar = ["Birim", *(is_emirleri.DURUM_ADLARI[d] for d in SERVIS_DURUMLARI), "Toplam"]
    ozet_satirlar = []
    toplamlar = dict.fromkeys(SERVIS_DURUMLARI, 0)
    for b in BIRIM_KODLARI:
        if b not in ozet:
            continue
        sayilar = [ozet[b].get(d, 0) for d in SERVIS_DURUMLARI]
        for d in SERVIS_DURUMLARI:
            toplamlar[d] += ozet[b].get(d, 0)
        ozet_satirlar.append([BIRIMLER[b], *sayilar, sum(sayilar)])
    ozet_satirlar.append(["Toplam", *toplamlar.values(), sum(toplamlar.values())])
    icerik = await export_svc.sayfalari_xlsx_async(
        [
            export_svc.Sayfa("Servis İşleri", list(_EXCEL_SUTUNLARI), tablo),
            export_svc.Sayfa(
                "Durum Özeti",
                [export_svc.Sutun(ozet_basliklar[0])]
                + [export_svc.Sutun(b, "tamsayi") for b in ozet_basliklar[1:]],
                ozet_satirlar,
            ),
        ]
    )
    await audit.log(
        db,
        "service_orders",
        "servis.disa_aktar",
        new_value={"satir": len(tablo), "kpi": kpi, "q": q, "birim": birim},
        user_id=user.id,
        ip=client_ip(request),
        is_personal_data=True,
    )
    await db.commit()
    return Response(
        content=icerik,
        media_type=XLSX,
        headers={
            "Content-Disposition": 'attachment; filename="servis-isleri.xlsx"',
            "X-Toplam-Kayit": str(len(tablo)),
        },
    )


# --- Açılış (TS-020/024/029) -------------------------------------------------------------


@router.post("/isler", status_code=status.HTTP_201_CREATED, response_model=None)
async def olustur(
    payload: IsAcIn, request: Request, db: DbDep, clock: ClockDep, user: IsAcici
) -> dict[str, Any]:
    """Servis işi açar. Mükerrer seri 409 (`mukerrer_gec` ile geçilir);
    aynı müşteri+lokasyonda açık iş yalnız `uyarilar`'da döner."""
    uyarilar = await _acilis_on_kontrol(db, payload, user)
    if payload.atamalar and not user.has("servis.planla"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Tayin yetkiniz yok (servis.planla)")
    try:
        so = await is_emirleri.olustur(db, _girdi(payload), user=user, clock=clock)
        if payload.cihaz_bilgileri:
            cihaz_notlari.acilista_yaz(
                list(await is_emirleri.aktif_seriler(db, so)),
                [b.model_dump() for b in payload.cihaz_bilgileri],
                so.birim,
            )
            await db.flush()
        if payload.atamalar:
            with atama.uyari_toplayici() as tayin_uyarilari:
                await atama.ata(
                    db,
                    so,
                    [atama.AtamaSatiri(a.user_id, a.rol, a.is_lead) for a in payload.atamalar],
                    user=user,
                    clock=clock,
                )
            uyarilar.extend({"kod": "YETKINLIK", "mesaj": m} for m in tayin_uyarilari)
        if payload.programlama is not None:
            await programlama.yaz(
                db, so, payload.programlama.model_dump(exclude_unset=True), user=user
            )
        if any(u["kod"] == "MUKERRER_GECILDI" for u in uyarilar):
            await gecmis.olay_yaz(
                db,
                so,
                "NOT",
                "Mükerrer seri uyarısı geçildi: "
                + ", ".join(u["so_no"] for u in uyarilar if u["kod"] == "MUKERRER_GECILDI"),
                user=user,
                clock=clock,
                veri={
                    "mukerrer_gecildi": [
                        u["id"] for u in uyarilar if u["kod"] == "MUKERRER_GECILDI"
                    ]
                },
            )
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    if payload.gecis_kaydi:
        await gecmis.olay_yaz(
            db,
            so,
            "NOT",
            "Geçiş/içe aktarma kaydı: bildirim tarihi kaynaktan korundu, SLA ölçülmez. "
            f"Gerekçe: {(payload.gecis_gerekcesi or '').strip()}",
            user=user,
            clock=clock,
            veri={"gecis_kaydi": True},
        )
    await _acilis_denetimi(db, so, user, request, "olustur")
    await db.commit()
    cikti = await _detay(db, so, user, clock)
    cikti["uyarilar"] = uyarilar
    return cikti


@router.get("/isler/toplu-bakim/katalog", response_model=None)
async def toplu_bakim_katalogu(user: IsAcici) -> dict[str, Any]:
    """Güvenlik bakım açılışı: cihaz türleri ve fiyat listesindeki modeller."""
    return servis_bakim_formu.katalog()


@router.get("/isler/toplu-bakim/tayin-adaylari", response_model=None)
async def toplu_bakim_tayin_adaylari(
    db: DbDep, user: IsAcici, birim: str = Query(default="GUVENLIK", max_length=20)
) -> list[dict[str, Any]]:
    """Toplu bakım açılışında tayin edilebilecekler: önce birimin Saha ve
    Operasyon Takım Liderleri, sonra saha personeli (2026-12-03). Planlama
    yetkisi istemez (açan kişi yalnız bu listeden tayin eder)."""
    from app.services.teknik_servis import personel as personel_svc
    from app.services.teknik_servis.takim_lideri import takim_liderleri

    if kapsam.birim_disinda_mi(user, birim, birimsiz_gorunur=False):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Birim bulunamadı")
    liderler = await takim_liderleri(db, birim)
    lider_idler = {x.id for x in liderler}
    sonuc = [
        {"id": x.id, "ad": x.full_name, "saha_rolu": x.saha_rolu or "SEF", "takim_lideri": True}
        for x in liderler
    ]
    for k in await personel_svc.atanabilir_personel(
        db, user, birim, personel_svc.ATANABILIR_SAHA_ROLLERI
    ):
        if k.id not in lider_idler:
            sonuc.append({"id": k.id, "ad": k.ad, "saha_rolu": k.saha_rolu, "takim_lideri": False})
    return sonuc


class TopluBakimGrubuIn(BaseModel):
    """Aynı marka/modelden `adet` cihaz; her cihaz AYRI bakım iş emri olur."""

    marka: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=80)
    adet: int = Field(ge=1, le=200)
    # Cihaz türü (Güvenlik kataloğu): X-Ray ve kapı dedektörü madde formu alır,
    # diğerleri formsuz (yalnız not). Verilmezse marka/modelden tahmin.
    cihaz_turu: (
        Literal["XRAY", "KAPI_DEDEKTORU", "EL_DEDEKTORU", "ARAC_ALTI", "BOMBA_DEDEKTORU", "DIGER"]
        | None
    ) = None
    bakim_sablonu: Literal["KAPI_DEDEKTORU", "XRAY"] | None = None
    # Cihaz başına not (sıra = cihaz sırası; eksik olan boş geçer).
    notlar: list[str | None] = Field(default_factory=list, max_length=200)


class TopluBakimIn(IsAcIn):
    gruplar: list[TopluBakimGrubuIn] = Field(min_length=1, max_length=20)
    # Planlı bakım müşteri talebi değildir: kanal "Diğer", talep eden isteğe bağlı.
    talep_kanali: str | None = Field(default="DIGER", max_length=20)
    tur: str = Field(default="PLANSIZ_BAKIM", max_length=20)
    birim: str = Field(default="GUVENLIK", max_length=20)


TOPLU_BAKIM_UST_SINIR = 200


@router.post("/isler/toplu-bakim", status_code=status.HTTP_201_CREATED, response_model=None)
async def toplu_bakim(
    payload: TopluBakimIn, request: Request, db: DbDep, clock: ClockDep, user: IsAcici
) -> dict[str, Any]:
    """Güvenlik toplu bakım (2026-12-03 sahip kararı): aynı cari altında marka/
    model + adet → HER CİHAZ İÇİN AYRI Bakım iş emri (kendi form sıra nosu ve
    Servis Bakım Formu ile). Seri sonra; işler toplu seçilip tayin edilir.
    Hepsi tek işlemde: biri açılamazsa hiçbiri açılmaz."""
    import dataclasses

    if payload.birim != "GUVENLIK" or payload.tur != "PLANSIZ_BAKIM":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Toplu bakım yalnız Güvenlik Sistemleri Bakım işinde açılır",
        )
    toplam = sum(g.adet for g in payload.gruplar)
    if toplam > TOPLU_BAKIM_UST_SINIR:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Tek seferde en çok {TOPLU_BAKIM_UST_SINIR} cihaz"
        )
    # 2026-12-03 sahip kararı: bakımı açan kişi (servis planlaması yapmaz) işi
    # açarken Saha ve Operasyon Takım Liderine ya da personele tayin eder —
    # `servis.planla` İSTENMEZ; tayin kuralları (birim, saha rolü) `atama.ata`'da.
    await _acilis_on_kontrol(db, payload, user, talep_zorunlu=False)
    temel = dataclasses.replace(_girdi(payload), seriler=[], seri_okumalari=[], cihaz_gruplari=[])
    temel.okutma_denetimi = False
    isler = []
    try:
        for g in payload.gruplar:
            for i in range(g.adet):
                not_ = g.notlar[i] if i < len(g.notlar) else None
                cihaz = {
                    "marka": g.marka,
                    "model": g.model,
                    "bakim_sablonu": g.bakim_sablonu,
                    "cihaz_turu": g.cihaz_turu,
                    # 2026-12-04: listede görünen cihaz tipi (türün adı).
                    "cihaz_tipi": servis_bakim_formu.CIHAZ_TURLERI.get(g.cihaz_turu or "")
                    if g.cihaz_turu and g.cihaz_turu != "DIGER"
                    else None,
                }
                if not_ and not_.strip():
                    cihaz["notlar"] = not_.strip()
                girdi = dataclasses.replace(
                    temel,
                    konu=f"{payload.konu} — {g.marka} {g.model} ({i + 1}/{g.adet})"[:200],
                    serisiz_cihazlar=[cihaz],
                )
                so = await is_emirleri.olustur(db, girdi, user=user, clock=clock)
                if payload.atamalar:
                    await atama.ata(
                        db,
                        so,
                        [atama.AtamaSatiri(a.user_id, a.rol, a.is_lead) for a in payload.atamalar],
                        user=user,
                        clock=clock,
                    )
                await _acilis_denetimi(db, so, user, request, "olustur")
                isler.append({"id": so.id, "so_no": so.so_no})
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await db.commit()
    return {"adet": len(isler), "isler": isler}


@router.post("/isler/uzaktan-cozuldu", status_code=status.HTTP_201_CREATED, response_model=None)
async def uzaktan_cozuldu(
    payload: UzaktanIn, request: Request, db: DbDep, clock: ClockDep, user: UzaktanCozucu
) -> dict[str, Any]:
    """Açılışta telefonla/uzaktan çözüldü: tek istekte açılış + TAMAMLANDI.
    İş kapanmaz; şef ayrıca kapatır."""
    uyarilar = await _acilis_on_kontrol(db, payload, user)
    try:
        so = await sonuc.uzaktan_coz(
            db,
            _girdi(payload),
            sonuc.SonucGirdisi(
                sonuc="COZULDU",
                cozum_kanali=payload.cozum_kanali,
                yapilan_islem=payload.yapilan_islem,
                ariza_nedeni_id=payload.ariza_nedeni_id,
            ),
            user=user,
            clock=clock,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await _acilis_denetimi(db, so, user, request, "uzaktan_coz")
    await db.commit()
    cikti = await _detay(db, so, user, clock)
    cikti["uyarilar"] = uyarilar
    return cikti


EkipmandanAcici = Annotated[
    User, Depends(require_any_permission("servis.yaz", "servis.kurulum_ac"))
]
EkipmanOkuyucu = Annotated[User, Depends(require_permission("ekipman.gor"))]


@router.post("/isler/ekipmandan", status_code=status.HTTP_201_CREATED, response_model=None)
async def ekipmandan_ac(
    payload: EkipmandanIsIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: EkipmandanAcici,
    _ekipman: EkipmanOkuyucu,
) -> dict[str, Any]:
    """Kütükten seçili ekipmanlara toplu servis işi (tek transaction).

    Kurallar: üst sınır `servis_toplu_atama_ust_sinir` (aşılırsa 422);
    kapsam dışı/bulunamayan ekipman 404 (hangisi söylenmez); pasif ya da
    müşterisiz ekipman 409 + liste; irtibat yoksa (ekipmanın kayıtlı irtibatı
    da yoksa) 400; açık işte aynı seri 409 `MUKERRER` (`mukerrer_gec` ile
    geçilir). Herhangi bir ihlalde HİÇBİR iş açılmaz.
    """
    from app.services import settings as ayar_svc
    from app.services.teknik_servis import ekipman as ekipman_svc

    idler = list(dict.fromkeys(payload.ekipman_idler))
    ust = int(await ayar_svc.get(db, "servis_toplu_atama_ust_sinir"))
    if len(idler) > ust:
        raise HTTPException(422, f"Tek seferde en çok {ust} ekipman için iş açılabilir")
    if payload.tur not in is_emirleri.TUR_KURALLARI:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Bilinmeyen servis işi türü: {payload.tur}"
        )
    if is_emirleri.TUR_KURALLARI[payload.tur].yalniz_sistem:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"'{is_emirleri.TUR_ADLARI[payload.tur]}' işi bu ekrandan açılamaz",
        )
    if not user.has("servis.yaz") and payload.tur != "KURULUM":
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Yalnız Kurulum işi açabilirsiniz (servis.kurulum_ac)",
        )
    _gecis_dogrula(payload.gecis_kaydi, payload.gecis_gerekcesi, user)
    if payload.talep_kanali not in TALEP_KANALLARI or payload.talep_kanali == "BAKIM_OTOMATIK":
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Geçersiz talep kanalı: {payload.talep_kanali}"
        )
    ekipmanlar = []
    for eid in idler:
        try:
            ekipmanlar.append(await ekipman_svc.kapsamli_ekipman(db, user, eid))
        except ekipman_svc.EkipmanBulunamadi as exc:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND, "Seçilen ekipmanlardan biri bulunamadı"
            ) from exc
    for e in ekipmanlar:
        if kapsam.birim_disinda_mi(user, e.birim, birimsiz_gorunur=False):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Seçilen ekipmanlardan biri bulunamadı")

    def _etiket(e) -> str:
        return f"#{e.id}" + (f" ({e.serial_no})" if e.serial_no else "")

    sorunlu = [_etiket(e) for e in ekipmanlar if not e.is_active or e.account_id is None]
    if sorunlu:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Pasif ya da müşterisi olmayan ekipmana servis işi açılamaz: " + ", ".join(sorunlu),
        )
    irtibat_var = any((x or "").strip() for x in (payload.iletisim_ad, payload.iletisim_telefon))
    # M1.2 (Faz A): her işte lokasyon + talep eden kişinin adı ve telefonu.
    lokasyonsuz = [_etiket(e) for e in ekipmanlar if e.address_id is None]
    if lokasyonsuz:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Lokasyonu kayıtlı olmayan ekipmana servis işi açılamaz: " + ", ".join(lokasyonsuz),
        )
    irtibatsiz = []
    for e in ekipmanlar:
        try:
            await _talep_bilgisi_dogrula(
                db,
                e.address_id,
                e.contact_id,
                payload.iletisim_ad if e.contact_id is None else None,
                payload.iletisim_telefon if e.contact_id is None else None,
                gecis=payload.gecis_kaydi,
            )
        except HTTPException:
            irtibatsiz.append(_etiket(e))
    if irtibatsiz:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Talep eden kişinin adı ve telefonu eksik (ekipmanın irtibatında telefon yoksa "
            "ad/telefon girin): " + ", ".join(irtibatsiz),
        )
    seriler = [e.serial_no for e in ekipmanlar if e.serial_no]
    mukerrer: list[dict[str, Any]] = []
    kapsam_disi = False
    try:
        # `mukerrer_adaylari` tek işin seri sınırını (50) uygular: parça parça sorulur.
        for i in range(0, len(seriler), is_emirleri.SERI_UST_SINIR):
            m, k = await is_emirleri.mukerrer_adaylari(
                db, user, seriler[i : i + is_emirleri.SERI_UST_SINIR]
            )
            mukerrer.extend(x for x in m if x["id"] not in {y["id"] for y in mukerrer})
            kapsam_disi = kapsam_disi or k
    except _HATALAR as exc:
        raise _hata(exc) from exc
    if (mukerrer or kapsam_disi) and not payload.mukerrer_gec:
        mesaj = "Aynı seri numarasıyla açık servis işi var"
        if mukerrer:
            mesaj += ": " + ", ".join(m["so_no"] for m in mukerrer)
        elif kapsam_disi:
            mesaj += " (başka birimde açık kayıt var)"
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            {"kod": "MUKERRER", "mesaj": mesaj, "mevcut_isler": mukerrer,
             "kapsam_disi_var": kapsam_disi},
        )  # fmt: skip
    acilan: list[ServiceOrder] = []
    try:
        for e in ekipmanlar:
            so = await is_emirleri.olustur(
                db,
                is_emirleri.ServisIsiGirdisi(
                    birim=e.birim,
                    tur=payload.tur,
                    konu=payload.konu,
                    customer_id=e.account_id,
                    address_id=e.address_id,
                    contact_id=e.contact_id,
                    oncelik=payload.oncelik,
                    talep_kanali=payload.talep_kanali,
                    reported_at=payload.reported_at,
                    iletisim_ad=payload.iletisim_ad if e.contact_id is None else None,
                    iletisim_telefon=payload.iletisim_telefon if e.contact_id is None else None,
                    aciklama=payload.aciklama,
                    seriler=[e.serial_no] if e.serial_no else [],
                    equipment_id=e.id,
                    gecis_kaydi=payload.gecis_kaydi,
                ),
                user=user,
                clock=clock,
            )
            if payload.gecis_kaydi:
                await gecmis.olay_yaz(
                    db,
                    so,
                    "NOT",
                    "Geçiş/içe aktarma kaydı: SLA ölçülmez; talep eden kaynakta yoksa "
                    f"sonradan girilir. Gerekçe: {(payload.gecis_gerekcesi or '').strip()}",
                    user=user,
                    clock=clock,
                    veri={"gecis_kaydi": True},
                )
            acilan.append(so)
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "ekipmandan_ac",
        new_value={
            "ekipman_idler": idler,
            "is_idler": [s.id for s in acilan],
            "tur": payload.tur,
            "mukerrer_gecildi": bool(mukerrer),
        },
        user_id=user.id,
        ip=client_ip(request),
        is_personal_data=irtibat_var,
    )
    await db.commit()
    return {
        "acilan": len(acilan),
        "isler": [{"id": s.id, "so_no": s.so_no, "equipment_id": s.equipment_id} for s in acilan],
    }


# --- Toplu atama, ziyaret onayı/formu (statik yollar) ---------------------------------------


@router.put("/isler/toplu-atama", response_model=None)
async def toplu_atama(
    payload: TopluAtamaIn, request: Request, db: DbDep, clock: ClockDep, user: Planlayici
) -> dict[str, Any]:
    """Çok işe aynı ekip (tek transaction). Üst sınır `servis_toplu_atama_ust_sinir`
    (aşılırsa 422); kapsam dışı iş 404; kapalı/karışık birim 409 — hiçbir iş değişmez."""
    try:
        with atama.uyari_toplayici() as uyarilar:
            isler = await atama.toplu_ata(
                db,
                payload.is_idler,
                [atama.AtamaSatiri(a.user_id, a.rol, a.is_lead) for a in payload.atamalar],
                mod=payload.mod,
                user=user,
                clock=clock,
            )
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "toplu_atama",
        new_value={
            "is_idler": [s.id for s in isler],
            "mod": payload.mod,
            "ekip": [a.model_dump() for a in payload.atamalar],
        },
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return {
        "guncellenen": len(isler),
        "isler": [{"id": s.id, "so_no": s.so_no} for s in isler],
        "uyarilar": uyarilar,
    }


@router.post("/isler/toplu-onay", response_model=None)
async def toplu_onay(
    payload: KaliteTopluIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: TopluOnaylayici,
) -> dict[str, Any]:
    """İş Emri Onayı ekranının toplu onayı (2026-11-17, kullanıcı isteği):
    çoklu seçilen işlere onaylayanın SIRADAKİ adımı verilir.

    - Kalite onayı bekleyen iş ve onaylayanda `servis.kalite_onay` varsa →
      ekip lideri (kalite) onayı.
    - Aksi halde TAMAMLANDI iş → son onay: iş KAPATILDI'ya geçer
      (`servis.kapat`; iki aşamalı zincir açıksa lider onayı ve
      `servis.son_onay` şart — tekli kapatmanın kuralı).

    Bir tıklama tek adım verir: müdür kalite onayı da verebiliyorsa iş ikinci
    tıklamada kapanır (lider onayı ile son onay ayrı kalır). Her iş tekli
    uçların kuralıyla (iyimser kilit, görevler ayrılığı, kapanış denetimleri)
    ayrı ayrı sınanır; uymayan iş nedeniyle `atlanan`da döner. Her adım ayrı
    denetim satırıdır."""
    onaylanan: list[dict[str, Any]] = []
    atlanan: list[dict[str, Any]] = []
    for satir in {s.id: s for s in payload.isler}.values():
        so = await db.get(ServiceOrder, satir.id)
        if so is None or so.is_deleted or await kapsam.is_erisimi_yok_mu(db, user, so):
            atlanan.append({"id": satir.id, "so_no": None, "neden": "Servis işi bulunamadı"})
            continue
        kalite_bekliyor = so.status in is_emirleri.KALITE_DURUMLARI and so.kalite_onay_at is None
        adim = "kalite" if kalite_bekliyor and user.has(is_emirleri.KALITE_IZNI) else "kapanis"
        try:
            if satir.version != so.version:
                raise is_emirleri.IsEmriHatasi(
                    "Kayıt başka biri tarafından değiştirildi; sayfayı yenileyin"
                )
            if adim == "kapanis" and so.status != "TAMAMLANDI":
                raise is_emirleri.IsEmriHatasi("İş onay beklemiyor")
            async with db.begin_nested():
                if adim == "kalite":
                    await is_emirleri.kalite_onayla(
                        db, so, user=user, clock=clock, version=satir.version,
                        notu=payload.not_,
                    )  # fmt: skip
                else:
                    await is_emirleri.durum_degistir(
                        db, so, "KAPATILDI", kaynak="kapat", user=user, clock=clock,
                        gerekce=payload.not_,
                    )  # fmt: skip
        except _HATALAR as exc:
            await db.refresh(so)
            atlanan.append({"id": so.id, "so_no": so.so_no, "neden": str(exc)})
            continue
        await audit.log(
            db,
            "service_orders",
            "kalite_onayi" if adim == "kalite" else "durum.kapat",
            entity_id=so.id,
            new_value=(
                {"kalite_onay_at": so.kalite_onay_at.isoformat(), "toplu": True}
                if adim == "kalite"
                else {"status": "KAPATILDI", "gerekce": payload.not_, "toplu": True}
            ),
            user_id=user.id,
            ip=client_ip(request),
        )
        onaylanan.append({"id": so.id, "so_no": so.so_no, "adim": adim})
    await db.commit()
    return {"onaylanan": onaylanan, "atlanan": atlanan}


@router.post("/isler/toplu-durum", response_model=None)
async def toplu_durum(
    payload: TopluDurumIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: SahaYazici,
) -> dict[str, Any]:
    """Servis İşleri listesinde çoklu seçimle durum değişikliği (2026-11-18,
    kullanıcı isteği: "kayıtları hızlıca planlamada/işlemde/atölyede… çekmek").

    Her iş tekli `/durum` ucunun kuralıyla (kapsam, iyimser kilit, durum
    makinesi, kancalar) ayrı ayrı sınanır; uymayan iş nedeniyle `atlanan`da
    döner, diğerleri taşınır (toplu onaydaki kısmi sonuç gibi). Durum olayı
    her işin geçmişine yazılır."""
    from app.services.teknik_servis import zaman

    tasinan: list[dict[str, Any]] = []
    atlanan: list[dict[str, Any]] = []
    for satir in {s.id: s for s in payload.isler}.values():
        so = await db.get(ServiceOrder, satir.id)
        if so is None or so.is_deleted or await kapsam.is_erisimi_yok_mu(db, user, so):
            atlanan.append({"id": satir.id, "so_no": None, "neden": "Servis işi bulunamadı"})
            continue
        try:
            if satir.version != so.version:
                raise is_emirleri.IsEmriHatasi(
                    "Kayıt başka biri tarafından değiştirildi; sayfayı yenileyin"
                )
            async with db.begin_nested():
                await is_emirleri.durum_degistir(
                    db, so, payload.hedef, kaynak="genel", user=user, clock=clock
                )
                await zaman.durumla_isle(db, so, user=user, clock=clock)
        except _HATALAR as exc:
            await db.refresh(so)
            atlanan.append({"id": so.id, "so_no": so.so_no, "neden": str(exc)})
            continue
        tasinan.append({"id": so.id, "so_no": so.so_no})
    if tasinan:
        await audit.log(
            db,
            "service_orders",
            "toplu_durum",
            new_value={"hedef": payload.hedef, "is_idler": [x["id"] for x in tasinan]},
            user_id=user.id,
            ip=client_ip(request),
        )
    await db.commit()
    return {"tasinan": tasinan, "atlanan": atlanan}


@router.post("/isler/toplu-kalite-onayi", response_model=None)
async def toplu_kalite_onayi(
    payload: KaliteTopluIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: KaliteOnaylayici,
) -> dict[str, Any]:
    """Toplu kalite onayı (rol testi tur 2 O3, G1.9). Her iş tekli onayın
    kuralıyla (iyimser kilit, görevler ayrılığı, tamamlanmış iş) ayrı ayrı
    sınanır; uygun olanlar onaylanır, olmayanlar nedeniyle `atlanan`da döner
    (kısmi sonuç bilinçli: kalite onayı mali işaret değildir, bir işin engeli
    diğer 44 işi bekletmesin). Kapsam dışı/bulunamayan iş "bulunamadı" olarak
    atlanır (iş no verilmez). Her onay ayrı denetim satırıdır."""
    onaylanan: list[dict[str, Any]] = []
    atlanan: list[dict[str, Any]] = []
    for satir in {s.id: s for s in payload.isler}.values():
        so = await db.get(ServiceOrder, satir.id)
        if so is None or so.is_deleted or await kapsam.is_erisimi_yok_mu(db, user, so):
            atlanan.append({"id": satir.id, "so_no": None, "neden": "Servis işi bulunamadı"})
            continue
        try:
            async with db.begin_nested():
                await is_emirleri.kalite_onayla(
                    db, so, user=user, clock=clock, version=satir.version, notu=payload.not_
                )
        except _HATALAR as exc:
            await db.refresh(so)
            atlanan.append({"id": so.id, "so_no": so.so_no, "neden": str(exc)})
            continue
        await audit.log(
            db,
            "service_orders",
            "kalite_onayi",
            entity_id=so.id,
            new_value={
                "kalite_onay_at": so.kalite_onay_at.isoformat(),
                "not": so.kalite_notu,
                "toplu": True,
            },
            user_id=user.id,
            ip=client_ip(request),
        )
        onaylanan.append({"id": so.id, "so_no": so.so_no})
    await db.commit()
    return {"onaylanan": onaylanan, "atlanan": atlanan}


async def _onay_isleri(db, user: User, is_idler: list[int]) -> list[ServiceOrder]:
    isler = []
    for so_id in dict.fromkeys(is_idler):
        isler.append(await _kapsamli_is(db, so_id, user))
    return isler


def _onay_cikti(o: ServiceApproval, user: User) -> dict[str, Any]:
    return {
        "id": o.id,
        "service_order_id": o.service_order_id,
        "tur": o.tur,
        "imzalayan_ad": o.imzalayan_ad if _irtibat_tam(user) else None,
        "imzalayan_unvan": o.imzalayan_unvan,
        "ek_id": o.ek_id,
        "eksik_nedeni": o.eksik_nedeni,
        "gecersiz_kilan_id": o.gecersiz_kilan_id,
        "onay_grubu": str(o.onay_grubu) if o.onay_grubu else None,
        "approved_at": o.approved_at,
    }


def _onay_girdisi(payload: OnayIn):
    from app.services.teknik_servis import onay

    return onay.OnayGirdisi(
        tur=payload.tur,
        imzalayan_ad=payload.imzalayan_ad,
        imzalayan_unvan=payload.imzalayan_unvan,
        ek_id=payload.ek_id,
        eksik_nedeni=payload.eksik_nedeni,
    )


@router.post("/isler/ziyaret-onayi", status_code=status.HTTP_201_CREATED, response_model=None)
async def ziyaret_onayi(
    payload: ZiyaretOnayIn, request: Request, db: DbDep, clock: ClockDep, user: SahaYazici
) -> list[dict[str, Any]]:
    """Aynı müşteri + adres + gündeki işlere tek onay (`onay_grubu`, TS-036).
    Kapsam dışı iş 404 (hiçbiri yazılmaz); kural `s/onay.py`'de (D1-C)."""
    from app.services.teknik_servis import onay

    isler = await _onay_isleri(db, user, payload.is_idler)
    try:
        onaylar = await onay.ziyaret_onayi(
            db, [s.id for s in isler], _onay_girdisi(payload), user=user, clock=clock
        )
    except NotImplementedError as exc:
        raise _hazir_degil(exc) from exc
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_approvals",
        "ziyaret_onayi",
        new_value={"is_idler": [s.id for s in isler], "tur": payload.tur},
        user_id=user.id,
        ip=client_ip(request),
        is_personal_data=bool(payload.imzalayan_ad),
    )
    await db.commit()
    return [_onay_cikti(o, user) for o in onaylar]


@router.get("/isler/ziyaret-formu.pdf")
async def ziyaret_formu(
    db: DbDep,
    clock: ClockDep,
    user: Okuyucu,
    is_id: Annotated[list[int], Query(min_length=1, max_length=100)],
) -> Response:
    """Ziyaret toplu servis formu PDF'i (fiyatsız; bağlam `s/onay.py`, D1-C)."""
    from app.services.teknik_servis import onay

    isler = await _onay_isleri(db, user, is_id)
    try:
        icerik = await onay.ziyaret_formu_pdf(db, [s.id for s in isler], clock=clock)
    except PdfUretilemedi as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except NotImplementedError as exc:
        raise _hazir_degil(exc) from exc
    except _HATALAR as exc:
        raise _hata(exc) from exc
    return Response(
        content=icerik,
        media_type="application/pdf",
        headers={"Content-Disposition": 'inline; filename="ziyaret-formu.pdf"'},
    )


# --- Tek iş (TS-020/027) -----------------------------------------------------------------


@router.get("/isler/{so_id}", response_model=None)
async def getir(so_id: int, db: DbDep, clock: ClockDep, user: Okuyucu) -> dict[str, Any]:
    so = await _kapsamli_is(db, so_id, user)
    return await _detay(db, so, user, clock)


@router.patch("/isler/{so_id}", response_model=None)
async def guncelle(
    so_id: int, payload: IsPatch, request: Request, db: DbDep, clock: ClockDep, user: Yazici
) -> dict[str, Any]:
    """Temel bilgi / müşteri-lokasyon düzeltme (TS-031). Eski `version` 409;
    kapalı işte `servis.kapat` + gerekçe; açık işte müşteri `servis.planla`;
    PB'de müşteri/tür 409; teknisyen 403; birim 400."""
    so = await _kapsamli_is(db, so_id, user)
    degisiklik = payload.model_dump(exclude_unset=True)
    degisiklik["version"] = payload.version
    try:
        await is_emirleri.guncelle(db, so, degisiklik, user=user, clock=clock)
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await db.commit()
    return await _detay(db, so, user, clock)


@router.put("/isler/{so_id}/programlama", response_model=None)
async def programlama_guncelle(
    so_id: int, payload: ProgramlamaIn, db: DbDep, clock: ClockDep, user: Yazici
) -> dict[str, Any]:
    """Frekans Ayarlama işinin programlama kaydını açar/düzeltir (yalnız
    gönderilen alanlar). Başka türde 409."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await programlama.yaz(db, so, payload.model_dump(exclude_unset=True), user=user)
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await gecmis.olay_yaz(db, so, "NOT", "Programlama kaydı güncellendi", user=user, clock=clock)
    await db.commit()
    return await _detay(db, so, user, clock)


@router.get("/programlama/siparisler", response_model=None)
async def programlama_siparisleri(
    db: DbDep,
    user: IsAcici,
    musteri_id: int | None = None,
    q: str | None = Query(default=None, max_length=60),
) -> list[dict[str, Any]]:
    """Programlama formunda satış siparişi seçimi (no, müşteri, temsilci,
    ürün kalemleri). Müşteri verilirse kapsamı denetlenir."""
    if musteri_id is not None and await hesap_kapsam_disinda_mi(db, user, musteri_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Müşteri bulunamadı")
    return await programlama.siparis_ara(db, musteri_id=musteri_id, q=q)


@router.get("/programlama/temsilciler", response_model=None)
async def programlama_temsilcileri(db: DbDep, user: IsAcici) -> list[dict[str, Any]]:
    """Programlama formunda satış temsilcisi seçimi (satış rollerindeki etkinler)."""
    return await programlama.temsilciler(db)


@router.post("/seri-excel", response_model=None)
async def seri_excel(user: IsAcici, file: UploadFile) -> dict[str, Any]:
    """Excel'in ilk sayfasının ilk sütunundaki seri numaraları (kayıt yazmaz;
    form doldurmak için)."""
    icerik = await file.read(5 * 1024 * 1024 + 1)
    if len(icerik) > 5 * 1024 * 1024:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Excel dosyası 5 MB'ı aşamaz")
    try:
        return {"seriler": programlama.excel_serileri(icerik)}
    except _HATALAR as exc:
        raise _hata(exc) from exc


@router.put("/isler/{so_id}/seriler", response_model=None)
async def seriler(
    so_id: int, payload: SerilerIn, request: Request, db: DbDep, clock: ClockDep, user: SahaYazici
) -> dict[str, Any]:
    """Seri listesini eşitler (eski satır pasiflenir). PB 409; kapalı işte
    `servis.kapat` + gerekçe."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await is_emirleri.serileri_yaz(
            db,
            so,
            payload.seriler,
            user=user,
            clock=clock,
            gerekce=payload.gerekce,
            okumalar=_okumalar(payload.seri_okumalari),
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "seri_degistir",
        entity_id=so.id,
        new_value={"seriler": payload.seriler, "gerekce": payload.gerekce},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return await _detay(db, so, user, clock)


@router.post(
    "/isler/{so_id}/bagli-yeni-is", status_code=status.HTTP_201_CREATED, response_model=None
)
async def bagli_yeni_is(
    so_id: int, payload: BagliIsIn, request: Request, db: DbDep, clock: ClockDep, user: Yazici
) -> dict[str, Any]:
    """Kapanmış işe bağlı YENİ iş (M1.7; yeniden açmanın yerine). Açık işte
    409; açılış kuralları ekran açılışıyla aynıdır (birim/müşteri kapsamı,
    talep eden kişi + telefon, lokasyon, tek cihaz, mükerrer seri 409)."""
    onceki = await _kapsamli_is(db, so_id, user)
    if onceki.status not in is_emirleri.BAGLI_IS_KAYNAK_DURUMLARI:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "İş henüz kapanmadı; bağlı yeni iş yalnız kapanmış işten açılır",
        )
    if onceki.customer_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Müşterisi eşleşmemiş (göç) işe bağlı iş açılamaz"
        )
    varsayilan = is_emirleri.bagli_is_girdisi(
        onceki, [s.seri_no for s in await is_emirleri.aktif_seriler(db, onceki) if s.seri_no]
    )
    degerler = payload.model_dump(exclude_unset=True, by_alias=False)
    degerler.pop("mukerrer_gec", None)
    try:
        acilis = _bagli_acilis(varsayilan, degerler, payload)
    except ValidationError as exc:
        hata = exc.errors()[0]
        alan = ".".join(str(x) for x in hata.get("loc", ()))
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, f"Geçersiz alan ({alan}): {hata.get('msg')}"
        ) from exc
    uyarilar = await _acilis_on_kontrol(db, acilis, user)
    girdi = _girdi(acilis)
    girdi.equipment_id = varsayilan.equipment_id
    # Önceki işin (yeni işte kalan) serisi devralınır: kaynağı da kopyalanır.
    secilen = {normalize_seri(x) for x in acilis.seriler}
    yeni_okunan = {o.norm for o in girdi.seri_okumalari}
    devralinan = [s for s in await is_emirleri.aktif_seriler(db, onceki) if s.seri_norm in secilen]
    for s in devralinan:
        if s.okuma_kaynagi and s.seri_norm not in yeni_okunan:
            girdi.seri_okumalari.append(
                seri_okutma.SeriOkuma(s.seri_no, s.okuma_kaynagi, s.elle_gerekce, s.elle_aciklama)
            )
    girdi.devralinan_seriler = frozenset(s.seri_norm for s in devralinan)
    if payload.iliski_turu is not None:
        girdi.iliskili_is_id = onceki.id
        girdi.iliski_turu = payload.iliski_turu
    try:
        so = await is_emirleri.bagli_yeni_is(db, onceki, girdi, user=user, clock=clock)
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await _acilis_denetimi(db, so, user, request, "bagli_yeni_is")
    await audit.log(
        db,
        "service_orders",
        "bagli_is_acildi",
        entity_id=onceki.id,
        new_value={"sonraki_is_id": so.id, "so_no": so.so_no},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    cikti = await _detay(db, so, user, clock)
    cikti["uyarilar"] = uyarilar
    return cikti


def _bagli_acilis(
    varsayilan: is_emirleri.ServisIsiGirdisi, degerler: dict[str, Any], payload: BagliIsIn
) -> IsAcIn:
    """Önceki işin kopyası + gövdede verilen alanlar → ekran açılış gövdesi."""
    return IsAcIn(
        birim=varsayilan.birim,
        tur=degerler.get("tur") or varsayilan.tur,
        konu=degerler.get("konu") or varsayilan.konu,
        customer_id=varsayilan.customer_id,
        address_id=degerler.get("address_id", varsayilan.address_id),
        contact_id=degerler.get("contact_id", varsayilan.contact_id),
        oncelik=degerler.get("oncelik") or varsayilan.oncelik,
        talep_kanali=degerler.get("talep_kanali") or varsayilan.talep_kanali,
        reported_at=degerler.get("reported_at"),
        iletisim_ad=degerler.get("iletisim_ad", varsayilan.iletisim_ad),
        iletisim_telefon=degerler.get("iletisim_telefon", varsayilan.iletisim_telefon),
        proje=varsayilan.proje,
        sistem=varsayilan.sistem,
        aciklama=degerler.get("aciklama"),
        seriler=varsayilan.seriler if payload.seriler is None else list(payload.seriler),
        mukerrer_gec=payload.mukerrer_gec,
        seri_okumalari=payload.seri_okumalari,
    )


@router.post("/isler/{so_id}/kalite-onayi", response_model=None)
async def kalite_onayi(
    so_id: int,
    payload: KaliteOnayIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: KaliteOnaylayici,
) -> dict[str, Any]:
    """Tamamlanan işe kalite onayı (D3.4, G4.6). İşte tayinli/süre kaydı
    olan ya da sonucu giren kişi 403 (görevler ayrılığı); tamamlanmamış iş,
    verilmiş onay ya da eski `version` 409."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await is_emirleri.kalite_onayla(
            db, so, user=user, clock=clock, version=payload.version, notu=payload.not_
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "kalite_onayi",
        entity_id=so.id,
        new_value={"kalite_onay_at": so.kalite_onay_at.isoformat(), "not": so.kalite_notu},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return await _detay(db, so, user, clock)


class RoleMontajIn(BaseModel):
    """Röle montaj bilgileri (tümü; gönderilmeyen alan silinir). İlk kayıtta
    `version` boş, sonrakilerde son okunan `version` (iyimser kilit)."""

    degerler: dict[str, Any]
    version: int | None = None


@router.get("/isler/{so_id}/role-montaj", response_model=None)
async def role_montaj_getir(so_id: int, db: DbDep, user: Okuyucu) -> dict[str, Any]:
    """Haberleşme kurulum/montaj işinin röle montaj bilgileri: alan tanımları,
    değerler (kayıt yoksa işten öneriler), kapanışı engelleyen eksikler."""
    so = await _kapsamli_is(db, so_id, user)
    cikti = await role_montaj.durum(db, so, user)
    if not _irtibat_tam(user):
        tel = cikti["degerler"].get("sorumlu_telefon")
        if tel:
            cikti["degerler"]["sorumlu_telefon"] = kvkk.maskele(tel)
    return cikti


@router.put("/isler/{so_id}/role-montaj", response_model=None)
async def role_montaj_kaydet(
    so_id: int,
    payload: RoleMontajIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: SahaYazici,
) -> dict[str, Any]:
    """Kısmi kayıt serbest; eksik zorunlu alan yalnız kapanışı engeller (409)."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        kayit = await role_montaj.kaydet(
            db, so, payload.degerler, version=payload.version, user=user, clock=clock
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_role_montaj",
        "kaydet",
        entity_id=kayit.id,
        new_value=role_montaj.denetim_degeri(kayit.alanlar),
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return await role_montaj.durum(db, so, user)


class CihazBilgisiIn(BaseModel):
    """Teknisyen girişi: Güvenlik arızasında seri no; Haberleşme arızasında
    frekans alanları (+ işte seri yoksa seri no). İlk kayıtta `version` boş."""

    seri_no: str | None = Field(default=None, max_length=200)
    frekans: dict[str, Any] | None = None
    version: int | None = None


@router.get("/isler/{so_id}/cihaz-bilgisi", response_model=None)
async def cihaz_bilgisi_getir(so_id: int, db: DbDep, user: Okuyucu) -> dict[str, Any]:
    """Arıza işinin kütükten gelen / girilen cihaz bilgisi ve kapanış eksikleri."""
    so = await _kapsamli_is(db, so_id, user)
    return await cihaz_bilgisi.durum(db, so)


@router.put("/isler/{so_id}/cihaz-bilgisi", response_model=None)
async def cihaz_bilgisi_kaydet(
    so_id: int,
    payload: CihazBilgisiIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: SahaYazici,
) -> dict[str, Any]:
    """Kütükte olmayan seri/frekansı teknisyen girer; eksik yalnız kapanışı engeller."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await cihaz_bilgisi.kaydet(
            db,
            so,
            seri_no=payload.seri_no,
            frekans=payload.frekans,
            version=payload.version,
            user=user,
            clock=clock,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    cikti = await cihaz_bilgisi.durum(db, so)
    await audit.log(
        db,
        "service_frekans_bilgisi",
        "kaydet",
        entity_id=so.id,
        new_value={"kural": cikti["kural"], "seri_no": cikti["seri_no"], **cikti["frekans"]},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return cikti


@router.post("/isler/{so_id}/kalite-reddi", response_model=None)
async def kalite_reddi(
    so_id: int,
    payload: KaliteRedIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: KaliteOnaylayici,
) -> dict[str, Any]:
    """Kalite reddi / geri gönderme (rol testi tur 2 Y5, KARARLAR 2026-11-04 §7.3).

    Tamamlanmış (kapatılmamış) işi gerekçeyle (≥10 karakter, 400) İŞLEMDE ya da
    PLANLAMADA'ya döndürür; sonuç geçersizleşir, bakım formu taslağa döner. Zilde
    `kalite_reddedilen` uyarısı ekibe/şefe düşer. Görevler ayrılığı onayla aynı
    (403); eski `version`, onaylı/faturalanmış/atölye işi 409."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await is_emirleri.kalite_reddet(
            db,
            so,
            user=user,
            clock=clock,
            version=payload.version,
            gerekce=payload.gerekce,
            hedef=payload.hedef,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "kalite_reddi",
        entity_id=so.id,
        new_value={"hedef": payload.hedef, "gerekce": so.kalite_red_gerekcesi},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return await _detay(db, so, user, clock)


@router.post("/isler/{so_id}/yola-cikis-geri-al", response_model=None)
async def yola_cikis_geri_al(
    so_id: int,
    payload: YolaCikisGeriAlIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: Planlayici,
) -> dict[str, Any]:
    """Yönetici/şef yanlış "Yola Çıktım"ı geri alır (rol testi tur 2 Y6): iş
    YOLA_CIKILDI → PLANLANDI, ekibin bu işteki açık YOL sayaçları gerekçeyle
    iptal edilir (kişi-saate girmez). Gerekçe zorunlu (≥10), eski `version` 409,
    yola çıkılmamış iş 409. Denetim izine ve iş geçmişine yazılır."""
    so = await _kapsamli_is(db, so_id, user)
    if payload.version != so.version:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Kayıt başka biri tarafından değiştirildi; sayfayı yenileyin"
        )
    if so.status != "YOLA_CIKILDI":
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Yola çıkış yalnız 'Yola Çıkıldı' durumundaki işte geri alınır",
        )
    from app.services.teknik_servis import zaman

    try:
        iptaller = await zaman.yola_cikisi_geri_al(
            db, so, gerekce=payload.gerekce, user=user, clock=clock
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "yola_cikis_geri_al",
        entity_id=so.id,
        old_value={"status": "YOLA_CIKILDI"},
        new_value={"status": so.status, "gerekce": payload.gerekce, "iptal_bolum": iptaller},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return await _detay(db, so, user, clock)


@router.put("/isler/{so_id}/iliski", response_model=None)
async def iliski(
    so_id: int, payload: IliskiIn, db: DbDep, clock: ClockDep, user: Yazici
) -> dict[str, Any]:
    """Tek üst bağ kurar/kaldırır (TS-030). Bağlanan iş kapsam dışıysa 404."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await is_emirleri.iliski_kur(
            db,
            so,
            payload.iliskili_is_id,
            payload.iliski_turu,
            user=user,
            clock=clock,
            kapsam_user=user,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await db.commit()
    return await _detay(db, so, user, clock)


# --- Durum (TS-021) --------------------------------------------------------------------


async def _durum_ucu(
    db, clock, user: User, so_id: int, hedef: str, kaynak: str, beklenen, gerekce, request
) -> dict[str, Any]:
    so = await _kapsamli_is(db, so_id, user)
    _beklenen(so, beklenen)
    onceki = so.status
    try:
        await is_emirleri.durum_degistir(
            db, so, hedef, kaynak=kaynak, user=user, clock=clock, gerekce=gerekce
        )
        if kaynak == "genel":
            from app.services.teknik_servis import zaman

            await zaman.durumla_isle(db, so, user=user, clock=clock)
    except _HATALAR as exc:
        raise _hata(exc) from exc
    if kaynak in ("kapat", "iptal"):
        await audit.log(
            db,
            "service_orders",
            f"durum.{kaynak}",
            entity_id=so.id,
            old_value={"status": onceki},
            new_value={"status": hedef, "gerekce": gerekce},
            user_id=user.id,
            ip=client_ip(request),
        )
    await db.commit()
    return await _detay(db, so, user, clock)


# --- Saha ulaşımı ve araç km (KARARLAR 2026-11-20 §1) ---------------------------------


class UlasimIn(BaseModel):
    ulasim_turu: Literal["SIRKET_ARACI", "UCAK", "METRO", "OTOBUS"]
    servis_arac_id: int | None = None
    # Havuzda olmayan araç için elle yazılan plaka (KARARLAR 2026-11-25).
    plaka: str | None = Field(default=None, max_length=20)
    baslangic_km: int | None = None
    bitis_km: int | None = None


@router.get("/isler/{so_id}/ulasim", response_model=None)
async def ulasim_getir(so_id: int, db: DbDep, user: Okuyucu) -> dict[str, Any]:
    """Kayıtlı ulaşım bilgisi, plan aracı önerisi ve aracın son km'si."""
    from app.services.teknik_servis import ulasim

    so = await _kapsamli_is(db, so_id, user)
    return await ulasim.ozet(db, so)


@router.put("/isler/{so_id}/ulasim", response_model=None)
async def ulasim_yaz(
    so_id: int, payload: UlasimIn, request: Request, db: DbDep, user: SahaYazici
) -> dict[str, Any]:
    """İşleme alırken (plaka + başlangıç km) ve tamamlarken (son km) yazılır.

    Tamamlanmış/kapatılmış işte değiştirilemez (409).
    """
    from app.services.teknik_servis import ulasim

    so = await _kapsamli_is(db, so_id, user)
    if so.status in ("TAMAMLANDI", "KAPATILDI", "IPTAL"):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Tamamlanmış işin ulaşım bilgisi değiştirilemez"
        )
    try:
        await ulasim.bilgi_yaz(
            db,
            so,
            ulasim_turu=payload.ulasim_turu,
            servis_arac_id=payload.servis_arac_id,
            plaka=payload.plaka,
            baslangic_km=payload.baslangic_km,
            bitis_km=payload.bitis_km,
            user=user,
            ip=client_ip(request),
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await db.commit()
    return await ulasim.ozet(db, so)


@router.post("/isler/{so_id}/durum", response_model=None)
async def durum(
    so_id: int, payload: DurumIn, request: Request, db: DbDep, clock: ClockDep, user: SahaYazici
) -> dict[str, Any]:
    """Genel saha ilerlemesi. Bu uçtan PLANLANDI/BEKLEMEDE/TAMAMLANDI/KAPATILDI/
    IPTAL/TEKRAR_ACILDI istenirse 400 ("ilgili ucu kullanın")."""
    if payload.hedef == "TEKRAR_ACILDI":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, is_emirleri.YENIDEN_ACMA_YOK)
    if payload.hedef not in is_emirleri.UC_HEDEFLERI["genel"]:
        uc = is_emirleri._HEDEF_UCU.get(payload.hedef, ("", ""))[0]
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"'{is_emirleri.DURUM_ADLARI[payload.hedef]}' durumu bu uçtan verilemez; "
            f"ilgili işlemi kullanın ({uc})",
        )
    return await _durum_ucu(
        db, clock, user, so_id, payload.hedef, "genel", payload.beklenen_durum,
        payload.gerekce, request,
    )  # fmt: skip


@router.post("/isler/{so_id}/kapat", response_model=None)
async def kapat(
    so_id: int, payload: KapatIn, request: Request, db: DbDep, clock: ClockDep, user: Kapatici
) -> dict[str, Any]:
    """TAMAMLANDI → KAPATILDI (yalnız `servis.kapat`)."""
    return await _durum_ucu(
        db, clock, user, so_id, "KAPATILDI", "kapat", payload.beklenen_durum,
        payload.gerekce, request,
    )  # fmt: skip


@router.post("/isler/{so_id}/geri-al", response_model=None)
async def geri_al(
    so_id: int, payload: GeriAlIn, request: Request, db: DbDep, clock: ClockDep, user: Kapatici
) -> dict[str, Any]:
    """Şef tamamlanmış/kapatılmış işi İŞLEMDE ya da PLANLAMADA'ya çeker
    (2026-12-25 sahip kararı). Gerekçe zorunlu; tamamlanma/kapanış tarihi ve
    ekip lideri onayı düşer, sonuç geçersizleşir. Eski `version`, faturaya
    iletilmiş iş ve atölye işi 409."""
    so = await _kapsamli_is(db, so_id, user)
    if payload.version != so.version:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Kayıt başka biri tarafından değiştirildi; sayfayı yenileyin"
        )
    eski = is_emirleri.kapanis_ozeti(so)
    try:
        await is_emirleri.durum_degistir(
            db, so, payload.hedef, kaynak="geri_al", user=user, clock=clock, gerekce=payload.gerekce
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "durum.geri_al",
        entity_id=so.id,
        old_value=eski,
        new_value={"status": so.status, "gerekce": payload.gerekce},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return await _detay(db, so, user, clock)


@router.post("/isler/{so_id}/iptal", response_model=None)
async def iptal(
    so_id: int, payload: GerekceIn, request: Request, db: DbDep, clock: ClockDep, user: Kapatici
) -> dict[str, Any]:
    """İptal (gerekçe zorunlu; terminal)."""
    return await _durum_ucu(
        db, clock, user, so_id, "IPTAL", "iptal", payload.beklenen_durum,
        payload.gerekce, request,
    )  # fmt: skip


@router.post("/isler/{so_id}/yeniden-ac", response_model=None)
async def yeniden_ac(so_id: int, payload: GerekceIn, db: DbDep, user: Kapatici) -> dict[str, Any]:
    """KALDIRILDI (M1.7, Faz A): kapanmış iş yeniden açılmaz. Eski istemci
    için uç 409 döner ve `bagli-yeni-is` ucuna yönlendirir; kapsam dışı iş
    yine 404 (varlık sızdırılmaz). Hiçbir şey yazılmaz."""
    await _kapsamli_is(db, so_id, user)
    raise HTTPException(status.HTTP_409_CONFLICT, is_emirleri.YENIDEN_ACMA_YOK)


# --- Bekleme (TS-023) -----------------------------------------------------------------------


def _bekleme_cikti(h, adlar: dict[str, str]) -> dict[str, Any]:
    return {
        "id": h.id,
        "neden": h.neden,
        "neden_adi": adlar.get(h.neden, h.neden),
        "aciklama": h.aciklama,
        "onceki_durum": h.onceki_durum,
        "started_at": h.started_at,
        "beklenen_bitis_at": h.beklenen_bitis_at,
        "released_at": h.released_at,
        "sure_dk": h.sure_dk,
        "sla_durdurur": h.sla_durdurur,
        "otomatik_kapandi": h.otomatik_kapandi,
        "kapanis_notu": h.kapanis_notu,
    }


async def _neden_adlari(db) -> dict[str, str]:
    return dict((await db.execute(select(ServiceHoldReason.kod, ServiceHoldReason.ad))).all())


@router.post("/isler/{so_id}/bekleme", response_model=None)
async def bekleme_baslat(
    so_id: int,
    payload: BeklemeIn,
    request: Request,
    db: DbDep,
    clock: ClockDep,
    user: SahaYazici,
) -> dict[str, Any]:
    """İşi bekletir. Katalog dışı/pasif/sistem nedeni 400; DIGER açıklamasız
    400; aktif bekleme varken 409. Tamamlanmış/kapatılmış işi yalnız şef
    (`servis.kapat`) `beklenen_durum` göndererek askıya alır (403/409)."""
    so = await _kapsamli_is(db, so_id, user)
    _beklenen(so, payload.beklenen_durum)
    geri_al = payload.beklenen_durum in is_emirleri.GERI_ALINABILIR
    eski = is_emirleri.kapanis_ozeti(so)
    try:
        await bekletme.beklet(
            db,
            so,
            payload.neden,
            user=user,
            clock=clock,
            aciklama=payload.aciklama,
            beklenen_bitis_at=payload.beklenen_bitis_at,
            geri_al=geri_al,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    if geri_al:
        await audit.log(
            db,
            "service_orders",
            "durum.geri_al",
            entity_id=so.id,
            old_value=eski,
            new_value={"status": so.status, "neden": payload.neden},
            user_id=user.id,
            ip=client_ip(request),
        )
    await db.commit()
    return await _detay(db, so, user, clock)


@router.post("/isler/{so_id}/bekleme/bitir", response_model=None)
async def bekleme_bitir(
    so_id: int, payload: BeklemeBitirIn, db: DbDep, clock: ClockDep, user: SahaYazici
) -> dict[str, Any]:
    """Beklemeyi bitirir; iş önceki durumuna döner (dönülemiyorsa PLANLAMADA)."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await bekletme.beklemeyi_bitir(db, so, user=user, clock=clock, not_=payload.not_)
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await db.commit()
    return await _detay(db, so, user, clock)


@router.get("/isler/{so_id}/beklemeler", response_model=None)
async def beklemeler(so_id: int, db: DbDep, clock: ClockDep, user: Okuyucu) -> dict[str, Any]:
    """Bekleme geçmişi ve toplam süre (dk)."""
    so = await _kapsamli_is(db, so_id, user)
    adlar = await _neden_adlari(db)
    liste = await bekletme.bekleme_gecmisi(db, so)
    toplam = await bekletme.toplam_bekleme_dk(db, [so.id], clock)
    return {
        "beklemeler": [_bekleme_cikti(h, adlar) for h in liste],
        "toplam_dk": toplam.get(so.id, 0),
    }


# --- Sonuç (TS-024) ------------------------------------------------------------------------


@router.post("/isler/{so_id}/sonuc", response_model=None)
async def sonuc_gir(
    so_id: int, payload: SonucIn, db: DbDep, clock: ClockDep, user: Tamamlayici
) -> dict[str, Any]:
    """Sonuç girer: COZULDU/COZULEMEDI → TAMAMLANDI; TEKRAR_GIDILECEK iş açık
    kalır; TEKLIF_SUNULACAK → TEKLIF beklemesi. Kanal zorunlu."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        await sonuc.sonuc_gir(
            db,
            so,
            sonuc.SonucGirdisi(
                sonuc=payload.sonuc,
                cozum_kanali=payload.cozum_kanali,
                yapilan_islem=payload.yapilan_islem,
                ariza_nedeni_id=payload.ariza_nedeni_id,
                saha_seri_no=payload.saha_seri_no,
                saha_bolge=payload.saha_bolge,
                sure_eksik_onay=payload.sure_eksik_onay,
                kapanis_okuma=_okumalar([payload.kapanis_okuma])[0]
                if payload.kapanis_okuma
                else None,
            ),
            user=user,
            clock=clock,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await db.commit()
    return await _detay(db, so, user, clock)


# --- Geçmiş ve not (TS-022) ---------------------------------------------------------------


@router.get("/isler/{so_id}/onceki-isler", response_model=None)
async def onceki_isler(
    so_id: int,
    db: DbDep,
    user: Okuyucu,
    sinir: Annotated[int, Query(ge=1, le=200)] = 20,
) -> list[dict[str, Any]]:
    """Aynı cari + lokasyondaki önceki işler (2026-12-04): işi açabilen herkese
    hatırlatma; `erisim` false olan satır link olmadan gösterilir. Detay
    kutusu 20 ister (sayı), ayrı sayfa 200."""
    so = await _kapsamli_is(db, so_id, user)
    return await is_emirleri.onceki_isler(db, user, so, sinir=sinir)


@router.get("/isler/{so_id}/gecmis", response_model=None)
async def gecmis_listesi(
    so_id: int,
    db: DbDep,
    user: Okuyucu,
    tur: Annotated[list[str] | None, Query()] = None,
) -> list[dict[str, Any]]:
    """Olay zaman çizelgesi (silinemez). Kişi adları okunurken çözülür."""
    so = await _kapsamli_is(db, so_id, user)
    olaylar = await gecmis.gecmis_listesi(db, so, turler=tur)
    kimlikler: set[int] = {o.user_id for o in olaylar if o.user_id}
    for o in olaylar:
        if o.olay_turu == "ATAMA" and o.veri:
            for anahtar in ("eklenen", "cikan", "degisen"):
                kimlikler |= set(o.veri.get(anahtar) or [])
            if o.veri.get("sorumlu"):
                kimlikler.add(o.veri["sorumlu"])
    adlar = await _kisi_adlari(db, kimlikler)
    sonuc_ = []
    for o in olaylar:
        kisiler = None
        if o.olay_turu == "ATAMA" and o.veri:
            kisiler = {
                anahtar: [adlar.get(i, "?") for i in o.veri.get(anahtar) or []]
                for anahtar in ("eklenen", "cikan", "degisen")
            }
            kisiler["sorumlu"] = adlar.get(o.veri.get("sorumlu")) if o.veri.get("sorumlu") else None
        sonuc_.append(
            {
                "id": o.id,
                "olay_turu": o.olay_turu,
                "olay_adi": gecmis.OLAY_ADLARI.get(o.olay_turu, o.olay_turu),
                "eski_durum": o.eski_durum,
                "yeni_durum": o.yeni_durum,
                "ozet": o.ozet,
                "veri": o.veri,
                "kisiler": kisiler,
                "kullanici": {"id": o.user_id, "ad": adlar.get(o.user_id)} if o.user_id else None,
                "olusma_zamani": o.olusma_zamani,
            }
        )
    return sonuc_


@router.post("/isler/{so_id}/notlar", status_code=status.HTTP_201_CREATED, response_model=None)
async def not_ekle(
    so_id: int, payload: NotIn, db: DbDep, clock: ClockDep, user: SahaYazici
) -> dict[str, Any]:
    """İş notu (NOT olayı); durum ve sürüm değişmez."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        olay = await gecmis.not_ekle(db, so, payload.metin, user=user, clock=clock)
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await db.commit()
    return {"id": olay.id, "olay_turu": olay.olay_turu, "ozet": olay.ozet,
            "olusma_zamani": olay.olusma_zamani}  # fmt: skip


# --- Ekip / atama (TS-025) -----------------------------------------------------------------


async def _ekip_cikti(db, so: ServiceOrder) -> list[dict[str, Any]]:
    ekip = await atama.aktif_ekip(db, so)
    satirlar = await db.execute(
        select(User.id, User.full_name, User.giris_acik, User.saha_rolu).where(
            User.id.in_({a.user_id for a in ekip} or {0})
        )
    )
    harita = {i: (ad, giris, rol) for i, ad, giris, rol in satirlar.all()}
    return [
        {
            "user_id": a.user_id,
            "ad": harita.get(a.user_id, ("?", True, None))[0],
            "giris_acik": harita.get(a.user_id, ("?", True, None))[1],
            "saha_rolu": harita.get(a.user_id, ("?", True, None))[2],
            "rol": a.rol,
            "is_lead": a.is_lead,
            "assigned_at": a.assigned_at,
        }
        for a in ekip
    ]


@router.patch("/isler/{so_id}/cihazlar/{seri_id}", response_model=None)
async def cihaz_bilgisi_duzenle(
    so_id: int,
    seri_id: int,
    payload: CihazDuzenleIn,
    db: DbDep,
    clock: ClockDep,
    user: SahaYazici,
) -> dict[str, Any]:
    """Cihazın notu, müşteri şikâyeti, durumu ve onarım bilgisi (2026-11-24).
    Yalnız gönderilen alanlar yazılır; kapatılmış/iptal işte 409.
    `seri_no` (2026-12-03): serisi girilmemiş cihaza seri girer ya da yanlış
    seriyi düzeltir; satır ve bilgileri korunur."""
    so = await _kapsamli_is(db, so_id, user)
    satir = await db.get(ServiceOrderSerial, seri_id)
    if satir is None or satir.service_order_id != so.id or not satir.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cihaz bu işte yok")
    # TAMAMLANDI'da da düzenlenir (onarım bilgisi sonuçtan sonra yazılabilir);
    # şef kapattıktan ya da iptalden sonra değişmez.
    if so.status in ("KAPATILDI", "IPTAL"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Kapalı işte cihaz bilgisi değişmez")
    try:
        alanlar = payload.model_dump(exclude_unset=True)
        if "seri_no" in alanlar:
            await cihaz_notlari.seri_gir(
                db, so, satir, alanlar.pop("seri_no"), user=user, clock=clock
            )
        await cihaz_notlari.duzenle(db, so, satir, alanlar, user=user, clock=clock)
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await db.commit()
    return {"id": satir.id, "seri_no": satir.seri_no, **cihaz_notlari.cikti(satir)}


@router.put("/isler/{so_id}/cihazlar/{seri_id}/bakim-formu", response_model=None)
async def bakim_formu_kaydet(
    so_id: int,
    seri_id: int,
    payload: BakimFormuIn,
    db: DbDep,
    clock: ClockDep,
    user: SahaYazici,
) -> dict[str, Any]:
    """Cihazın Servis Bakım Formu (Güvenlik, 2026-12-03). İstenirse seri de
    girilir; `ayni_modele` aynı marka/modeldeki diğer cihazlara da yazar.
    Kapalı/iptal işte 409."""
    so = await _kapsamli_is(db, so_id, user)
    satir = await db.get(ServiceOrderSerial, seri_id)
    if satir is None or satir.service_order_id != so.id or not satir.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cihaz bu işte yok")
    if so.status in ("KAPATILDI", "IPTAL"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Kapalı işte bakım formu değişmez")
    try:
        if payload.seri_no and payload.seri_no.strip():
            await cihaz_notlari.seri_gir(db, so, satir, payload.seri_no, user=user, clock=clock)
        idler = await servis_bakim_formu.kaydet(
            db,
            so,
            satir,
            sablon=payload.sablon,
            maddeler=payload.maddeler,
            not_=payload.not_,
            ayni_modele=payload.ayni_modele,
            user=user,
            clock=clock,
        )
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await db.commit()
    return {"yazilan": idler, "tamam": servis_bakim_formu.tamam_mi(satir.bakim_formu)}


@router.get("/isler/{so_id}/ekip", response_model=None)
async def ekip(so_id: int, db: DbDep, user: Okuyucu) -> list[dict[str, Any]]:
    so = await _kapsamli_is(db, so_id, user)
    return await _ekip_cikti(db, so)


@router.put("/isler/{so_id}/atama", response_model=None)
async def ata(
    so_id: int,
    payload: AtamaIn,
    request: Request,
    response: Response,
    db: DbDep,
    clock: ClockDep,
    user: Planlayici,
) -> list[dict[str, Any]]:
    """Ekibi verilen listeye eşitler. Ayrılmış kişi 400; başka birimin kişisi 409;
    ikinci sorumlu 409; kapalı iş 409; açık sayaçlı kişiyi çıkarmak 409."""
    so = await _kapsamli_is(db, so_id, user)
    onceki = [(a.user_id, a.rol, a.is_lead) for a in await atama.aktif_ekip(db, so)]
    try:
        with atama.uyari_toplayici() as uyarilar:
            await atama.ata(
                db,
                so,
                [atama.AtamaSatiri(a.user_id, a.rol, a.is_lead) for a in payload.atamalar],
                user=user,
                clock=clock,
            )
        # Yanıt gövdesi canlı sözleşmede liste (ekip); yetkinlik uyarıları (TS-198,
        # atamayı engellemez) başlıkta yüzde kodlu JSON olarak taşınır.
        if uyarilar:
            response.headers["X-Atama-Uyarilari"] = quote(json.dumps(uyarilar, ensure_ascii=False))
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_orders",
        "atama",
        entity_id=so.id,
        old_value={"ekip": [list(x) for x in onceki]},
        new_value={"ekip": [a.model_dump() for a in payload.atamalar]},
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    return await _ekip_cikti(db, so)


# --- Müşteri onayı ve servis formu (TS-036; iş kuralı D1-C `s/onay.py`) -----------------------


@router.get("/isler/{so_id}/onaylar", response_model=None)
async def onaylar(so_id: int, db: DbDep, user: Okuyucu) -> list[dict[str, Any]]:
    so = await _kapsamli_is(db, so_id, user)
    liste = (
        await db.scalars(
            select(ServiceApproval)
            .where(ServiceApproval.service_order_id == so.id)
            .order_by(ServiceApproval.approved_at, ServiceApproval.id)
        )
    ).all()
    return [_onay_cikti(o, user) for o in liste]


@router.post("/isler/{so_id}/onay", status_code=status.HTTP_201_CREATED, response_model=None)
async def onay_al(
    so_id: int, payload: OnayIn, request: Request, db: DbDep, clock: ClockDep, user: SahaYazici
) -> dict[str, Any]:
    from app.services.teknik_servis import onay

    so = await _kapsamli_is(db, so_id, user)
    try:
        kayit = await onay.onay_al(db, so, _onay_girdisi(payload), user=user, clock=clock)
    except NotImplementedError as exc:
        raise _hazir_degil(exc) from exc
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_approvals",
        "onay",
        entity_id=so.id,
        new_value={"tur": payload.tur},
        user_id=user.id,
        ip=client_ip(request),
        is_personal_data=bool(payload.imzalayan_ad),
    )
    await db.commit()
    return _onay_cikti(kayit, user)


@router.get("/isler/{so_id}/servis-formu.pdf")
async def servis_formu(so_id: int, db: DbDep, clock: ClockDep, user: Okuyucu) -> Response:
    """Fiyatsız Türkçe servis formu (bağlam `s/onay.servis_formu_baglami`)."""
    from app.services.teknik_servis import onay

    so = await _kapsamli_is(db, so_id, user)
    try:
        icerik = await onay.servis_formu_pdf(db, so, clock=clock)
    except PdfUretilemedi as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except NotImplementedError as exc:
        raise _hazir_degil(exc) from exc
    except _HATALAR as exc:
        raise _hata(exc) from exc
    return Response(
        content=icerik,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{so.so_no}.pdf"'},
    )


async def _servis_fisi(so_id: int, tur: str, db, clock, user: User, fiyatli: bool) -> Response:
    """Bakım/onarım fişi (KARARLAR 2026-11-09 S6; `s/servis_fisleri`). Fiyat
    yalnız `fiyatli=true` VE tutar görme yetkisiyle; yoksa fiyatsız basılır."""
    from app.services.teknik_servis import servis_fisleri

    so = await _kapsamli_is(db, so_id, user)
    try:
        icerik = await servis_fisleri.pdf(
            db, so, tur, fiyatli=fiyatli and servis_fisleri.tutar_hakki(user), clock=clock
        )
    except PdfUretilemedi as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except _HATALAR as exc:
        raise _hata(exc) from exc
    return Response(
        content=icerik,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{so.so_no}-{tur}-fisi.pdf"'},
    )


# --- Güvenlik formları (2026-12-03): Teknik Servis Formu / Servis Bakım Formu ---------


class TeknikServisFormuIn(BaseModel):
    servis_turleri: list[str] = Field(default_factory=list, max_length=11)
    baslangic_saati: str | None = Field(default=None, max_length=5)
    bitis_saati: str | None = Field(default=None, max_length=5)
    yapilan_islem: str | None = Field(default=None, max_length=4000)
    sonuc: str | None = Field(default=None, max_length=20)
    not_: str | None = Field(default=None, max_length=2000, alias="not")

    model_config = {"populate_by_name": True}


@router.get("/isler/{so_id}/teknik-servis-formu", response_model=None)
async def teknik_servis_formu(so_id: int, db: DbDep, user: Okuyucu) -> dict[str, Any]:
    """Güvenlik işinin Teknik Servis Formu alanları (boşlar işten önerilir)."""
    so = await _kapsamli_is(db, so_id, user)
    return await guvenlik_formlari.teknik_form(db, so)


@router.put("/isler/{so_id}/teknik-servis-formu", response_model=None)
async def teknik_servis_formu_kaydet(
    so_id: int, payload: TeknikServisFormuIn, db: DbDep, clock: ClockDep, user: SahaYazici
) -> dict[str, Any]:
    """Teknik Servis Formu alanlarını yazar (Güvenlik; kapatılmış işte 409)."""
    so = await _kapsamli_is(db, so_id, user)
    try:
        sonuc = await guvenlik_formlari.teknik_form_kaydet(
            db, so, payload.model_dump(by_alias=True), user=user, clock=clock
        )
    except _HATALAR as exc:
        await db.rollback()
        raise _hata(exc) from exc
    await db.commit()
    return sonuc


@router.get("/isler/{so_id}/guvenlik-formu.pdf")
async def guvenlik_formu(so_id: int, db: DbDep, clock: ClockDep, user: Okuyucu) -> Response:
    """Güvenlik işinin kâğıt düzenindeki formu: Bakım işinde Servis Bakım Formu,
    diğer işlerde Teknik Servis Formu (numara: iş emri no). FİYATSIZ."""
    so = await _kapsamli_is(db, so_id, user)
    tur = "bakim" if guvenlik_formlari.bakim_mi(so) else "teknik"
    try:
        icerik = await guvenlik_formlari.pdf(db, so, tur, clock)
    except PdfUretilemedi as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except _HATALAR as exc:
        raise _hata(exc) from exc
    ad = "servis-bakim-formu" if tur == "bakim" else "teknik-servis-formu"
    return Response(
        content=icerik,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{so.so_no}-{ad}.pdf"'},
    )


@router.get("/isler/{so_id}/bakim-fisi.pdf")
async def bakim_fisi(
    so_id: int, db: DbDep, clock: ClockDep, user: Okuyucu, fiyatli: bool = False
) -> Response:
    """Bakım fişi (PB / plansız bakım işi; diğer türde 409)."""
    return await _servis_fisi(so_id, "bakim", db, clock, user, fiyatli)


@router.get("/isler/{so_id}/onarim-fisi.pdf")
async def onarim_fisi(
    so_id: int, db: DbDep, clock: ClockDep, user: Okuyucu, fiyatli: bool = False
) -> Response:
    """Onarım fişi (arıza / atölye işi; diğer türde 409)."""
    return await _servis_fisi(so_id, "onarim", db, clock, user, fiyatli)


# --- Panel (TS-035; iş kuralı D1-C `s/panel.py`) ---------------------------------------------


@router.get("/panel", response_model=None)
async def panel(
    db: DbDep,
    clock: ClockDep,
    user: TakipOkuyucu,
    donem: str | None = Query(default=None, max_length=20),
    birim: str | None = Query(default=None, max_length=20),
) -> dict[str, Any]:
    """KPI kutuları; her kutu sayısı = `/isler?kpi=<kod>` `X-Toplam-Kayit`.
    Bilinmeyen dönem/birim 400; kapsam dışı birim 403 (`s/panel.py`)."""
    from app.services.teknik_servis import panel as panel_svc

    try:
        return await panel_svc.panel_ozeti(db, user, clock, donem=donem, birim=birim)
    except NotImplementedError as exc:
        raise _hazir_degil(exc) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except _HATALAR as exc:
        raise _hata(exc) from exc
    except (ValueError, KeyError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# --- Genel arama (TS-037; plan §1.11 kayıt noktası) ------------------------------------------


@arayici_kaydet("servis.gor")
async def _servis_ara(db, user: User, terim: str, limit: int) -> list[AramaSonucu]:
    """İş no / seri ile servis işi araması — kapsamlı (`s/panel.servis_ara`)."""
    from app.services.teknik_servis import panel as panel_svc

    if not user.has("servis.gor"):
        return []
    return [AramaSonucu(**s) for s in await panel_svc.servis_ara(db, user, terim, limit)]


# --- Tanımlar: arıza nedeni (servis.tanim) ve bekleme nedeni (operasyon.yonet) -----------------


def _ariza_cikti(n: ServiceFaultReason) -> dict[str, Any]:
    return {
        "id": n.id,
        "birim": n.birim,
        "ad": n.ad,
        "sira": n.sira,
        "is_active": n.is_active,
        "version": n.version,
    }


@router.get("/tanimlar/ariza-nedenleri", response_model=None)
async def ariza_nedenleri(
    db: DbDep, user: Okuyucu, birim: str | None = None, tumu: bool = False
) -> list[dict[str, Any]]:
    """Birim bazlı arıza nedenleri. Birim kapsamlı kullanıcıya yalnız kendi
    birimleri; `tumu=true` pasifleri de getirir."""
    try:
        liste = await sonuc.ariza_nedenleri(db, birim, yalniz_aktif=not tumu)
    except _HATALAR as exc:
        raise _hata(exc) from exc
    # Aynı kural tek kayıtta da: birim kapsamı + etkin şirket (TUMU dahil).
    liste = [n for n in liste if not kapsam.birim_disinda_mi(user, n.birim)]
    return [_ariza_cikti(n) for n in liste]


@router.put("/tanimlar/ariza-nedenleri", response_model=None)
async def ariza_nedeni_kaydet(
    payload: ArizaNedeniIn, request: Request, db: DbDep, user: Tanimci
) -> dict[str, Any]:
    """Ekle (`id` yok) / düzenle (`id` + `version`). Başka birimin kataloğu 403."""
    if kapsam.katalog_birim_yasak_mi(user, payload.birim):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bu birimin kataloğunu düzenleyemezsiniz")
    try:
        satir, eski, yeni = await sonuc.ariza_nedeni_kaydet(
            db,
            id=payload.id,
            birim=payload.birim,
            ad=payload.ad,
            sira=payload.sira,
            is_active=payload.is_active,
            version=payload.version,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_fault_reasons",
        "tanim.ekle" if not eski else "tanim.duzelt",
        entity_id=satir.id,
        old_value=eski or None,
        new_value=yeni,
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    await db.refresh(satir)
    return _ariza_cikti(satir)


def _neden_cikti(n: ServiceHoldReason) -> dict[str, Any]:
    return {
        "kod": n.kod,
        "ad": n.ad,
        "sla_durdurur": n.sla_durdurur,
        "aciklama_zorunlu": n.aciklama_zorunlu,
        "sadece_sistem": n.sadece_sistem,
        "sira": n.sira,
        "is_active": n.is_active,
        "version": n.version,
    }


@router.get("/tanimlar/bekleme-nedenleri", response_model=None)
async def bekleme_nedenleri(db: DbDep, user: Okuyucu, tumu: bool = False) -> list[dict[str, Any]]:
    """Seçilebilir bekleme nedenleri; `tumu=true` sistem ve pasif nedenleri de getirir."""
    return [_neden_cikti(n) for n in await bekletme.neden_katalogu(db, yalniz_secilebilir=not tumu)]


@router.put("/tanimlar/bekleme-nedenleri", response_model=None)
async def bekleme_nedeni_kaydet(
    payload: BeklemeNedeniIn, request: Request, db: DbDep, user: BeklemeTanimci
) -> dict[str, Any]:
    """Ekle / düzenle (kod anahtar). `sadece_sistem` ekrandan değişmez."""
    try:
        satir, eski, yeni = await bekletme.neden_kaydet(
            db,
            kod=payload.kod,
            ad=payload.ad,
            sla_durdurur=payload.sla_durdurur,
            aciklama_zorunlu=payload.aciklama_zorunlu,
            sira=payload.sira,
            is_active=payload.is_active,
            version=payload.version,
        )
    except _HATALAR as exc:
        raise _hata(exc) from exc
    await audit.log(
        db,
        "service_hold_reasons",
        "tanim.ekle" if not eski else "tanim.duzelt",
        entity_id=satir.kod,
        old_value=eski or None,
        new_value=yeni,
        user_id=user.id,
        ip=client_ip(request),
    )
    await db.commit()
    await db.refresh(satir)
    return _neden_cikti(satir)


# --- Seri → mobilite cihaz kütüğü bağı (TS-193, E01-10; D3-C — yalnız okuma) ---------
#
# Cihaz kartının "Servis İşleri" sekmesi ve servis işinin cihaz eşleşmesi.
# `devices`'a ve `service_order_serials.device_id`'ye YAZILMAZ; eşleşme okuma
# anında kurulur (`is_emirleri.cihaz_servis_isleri_sorgusu`). Cihaz kapsamı
# canlı cihaz kartı kuralıdır (mevcut davranış); iş listesi `kapsam_isler` ile.

CihazOkuyucu = Annotated[User, Depends(require_permission("servis.gor", "cihaz.gor"))]


@router.get("/cihaz-servis-isleri", response_model=None)
async def cihaz_servis_isleri(
    db: DbDep,
    user: CihazOkuyucu,
    response: Response,
    cihaz_id: int,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> list[dict[str, Any]]:
    """Mobilite cihazının (IMEI/seri) MOBILITE/ARAC_TAKIP servis işleri; sayfalı."""
    from app.models import Device

    cihaz = await db.get(Device, cihaz_id)
    if cihaz is None or cihaz.is_deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Cihaz bulunamadı")
    stmt = is_emirleri.cihaz_servis_isleri_sorgusu(user, cihaz.imei, cihaz.serial_no)
    satirlar = await sayfala(db, response, stmt, limit=limit, offset=offset)
    return await _satirlar(db, [s for (s,) in satirlar], user)


@router.get("/isler/{so_id}/cihaz-eslesmeleri", response_model=None)
async def cihaz_eslesmeleri(so_id: int, db: DbDep, user: CihazOkuyucu) -> list[dict[str, Any]]:
    """İşin serilerinin cihaz kütüğü karşılığı (TEK / BELIRSIZ / KUTUKTE_YOK)."""
    so = await _kapsamli_is(db, so_id, user)
    return await is_emirleri.seri_cihaz_eslesmeleri(db, so)
