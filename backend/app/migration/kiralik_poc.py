"""Kiralık P.O.C. cihaz listesini (12.12.2026 Excel'i) kiralık envantere işler.

Dağıtımda KENDİLİĞİNDEN çalışır: alembic `fdk000000001` bu modülün `isle`
fonksiyonunu göç bağlantısında çağırır (kullanıcı kararı 2026-12-15: sunucuda
elle komut yok). O adım sonraki göçlerle birlikte koşunca hata verip atlandığı
için `fdt000000001` listeyi, daha önce hiç işlenmediyse, yeniden işler.
Elle önizleme/yeniden koşu için:

    uv run python -m app.migration.kiralik_poc            # ÖNİZLEME
    uv run python -m app.migration.kiralik_poc --uygula   # yazar

Neden: Excel'deki 527 cihazın hepsi KRL-HAB Haberleşme Kiralama Deposu'na
"Hazır" ya da "Hazır değil" olarak girildi; müşterideki, satılmış, arızalı ya
da kayıp olanlar ERP'de depoda görünüyordu. Kullanıcı 2026-12-15'te taslaktaki
önerilen işlemleri onayladı (.yerel_notlar/veri_aktarim/13_kiralik_poc_taslak.xlsx).

İşlemler — hepsi uygulamanın kendi servisleriyle (ekrandaki işlemle aynı yol):

* KIRALAMA: müşteri başına bir kiralama açılır, planlanır, cihazlar tahsis
  edilip başlangıç gününde sevk edilir (cihaz KİRADA, kiralama "Sevk edildi").
  Başlangıç Excel'de yalnız Tepe Savunma için var (25.01.2024); ötekiler liste
  tarihi 12.12.2026. Bitiş 31.12.2027 (uzun süreli; ekrandan düzeltilebilir).
* SATIS / YEDEK_PARCA: envanterden nedenli çıkış (cihaz satışı / yedek parça).
* KAYIP: cihaz kayıp olarak işaretlenir; not Excel'deki müşteri ve tarih.
* ARIZALI: dönüş kontrolü "Arızalı" kaydedilir (cihaz hazır değil kalır).
  Atölye kaydı kiralanmamış cihazda açılamadığı için atölye olağan kabulle alır.
* NOT: durum değişmez; Excel'deki açıklama cihaz notuna yazılır.

Tekrar çalıştırmak güvenli: beklenen durumda olmayan cihaz (zaten işlenmiş)
atlanır, aynı not ile açılmış kiralama yeniden açılmaz. Tek transaction;
hata olursa hiçbir şey yazılmaz.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections import defaultdict
from datetime import UTC, date, datetime

from sqlalchemy import select, text

from app.clock import RealClock
from app.db import get_session_factory
from app.models import Account, Rental, RentalAsset, RentalCheck, User
from app.services import sirketler
from app.services.normalize import normalize_seri
from app.services.teknik_servis import kiralama as kiralama_svc
from app.services.teknik_servis import kiralama_tahsis as tahsis_svc
from app.services.teknik_servis import kiralik_envanter as env

KAYNAK = "P.O.C. listesi 12.12.2026"
BIRIM = "HABERLESME"
SIRKET = "TELEKOM"
BITIS = date(2027, 12, 31)
DEPO_DURUMLARI = ("HAZIR", "HAZIR_DEGIL")

GRUPLAR: list[dict] = [
    {
        "ad": "CCN – Ankara Şehir Hastanesi",
        "islem": "KIRALAMA",
        "cari": "CCN Özel Güvenlik Hizmetleri A.Ş.",
        "proje": "Ankara Şehir Hastanesi",
        "baslangic": "2026-12-12",
        "cihazlar": [
            ("R21D043971", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R223261582", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R223261602", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R223261779", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090224", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090225", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090230", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090231", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090241", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090511", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090518", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090521", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090935", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R226090940", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200025", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200034", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200372", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200483", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200587", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200591", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200624", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200735", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200801", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200810", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200944", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O200948", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O201301", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            ("R22O201308", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
            (
                "R22O201753",
                "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ · UZUN SÜRELİ KİRALAMA 23.05.2024",
            ),
            ("R22O201970", "CCN GÜVENLİK - ANKARA ŞEHİR HASTANESİ"),
        ],
    },
    {
        "ad": "Teleski Turizm",
        "islem": "KIRALAMA",
        "cari": "TELESKİ TURİZM TEKSTİL VE TİCARET LİMİTED ŞİRKETİ",
        "proje": None,
        "baslangic": "2026-12-12",
        "cihazlar": [
            ("24606A0644", "TELESKİ TURİZM"),
            ("24606A0649", "TELESKİ TURİZM"),
            ("24606A0651", "TELESKİ TURİZM"),
            ("24606A0656", "TELESKİ TURİZM"),
            ("24606A0964", "TELESKİ TURİZM · UZUN SÜRELİ KİRALAMA"),
            ("24606A1237", "TELESKİ TURİZM"),
            ("24606A1377", "TELESKİ TURİZM"),
            ("24606A1389", "TELESKİ TURİZM"),
            ("24606A1970", "TELESKİ TURİZM"),
            ("24606A1972", "TELESKİ TURİZM"),
            ("24606A1973", "TELESKİ TURİZM"),
            ("24606A1974", "TELESKİ TURİZM"),
            ("24606A1975", "TELESKİ TURİZM"),
            ("24606A1976", "TELESKİ TURİZM"),
            ("24606A1978", "TELESKİ TURİZM"),
            ("24606A1982", "TELESKİ TURİZM"),
            ("24606A1983", "TELESKİ TURİZM"),
            ("24606A1984", "TELESKİ TURİZM"),
            ("24606A2389", "TELESKİ TURİZM"),
            ("24606A2392", "TELESKİ TURİZM"),
            ("24606A2396", "TELESKİ TURİZM"),
            ("24606A2399", "TELESKİ TURİZM"),
        ],
    },
    {
        "ad": "Tepe Savunma",
        "islem": "KIRALAMA",
        "cari": "TEPE SAVUNMA VE GÜVENLİK SİSTEMLERİ SANAYİ ANONİM ŞİRKETİ",
        "proje": None,
        "baslangic": "2024-01-25",
        "cihazlar": [
            ("R226090593", "TEPE SAVUNMA"),
            ("R226090595", "TEPE SAVUNMA"),
            ("R226090596", "TEPE SAVUNMA"),
            ("R226090597", "TEPE SAVUNMA"),
            ("R226090931", "TEPE SAVUNMA"),
            ("R226090938", "TEPE SAVUNMA"),
            ("R226090939", "TEPE SAVUNMA"),
            ("R226090953", "TEPE SAVUNMA"),
            ("R226090957", "TEPE SAVUNMA"),
            ("R22O200022", "TEPE SAVUNMA"),
            ("R22O200024", "TEPE SAVUNMA"),
            ("R22O200030", "TEPE SAVUNMA"),
            ("R22O200031", "TEPE SAVUNMA"),
            ("R22O200371", "TEPE SAVUNMA"),
            ("R22O200377", "TEPE SAVUNMA"),
            ("R22O200380", "TEPE SAVUNMA"),
            ("R22O200482", "TEPE SAVUNMA"),
            ("R22O200490", "TEPE SAVUNMA"),
            ("R22O200492", "TEPE SAVUNMA"),
            ("R22O200493", "TEPE SAVUNMA"),
            ("R22O200494", "TEPE SAVUNMA"),
            ("R22O200495", "TEPE SAVUNMA · UZUN SÜRELİ KİRALAMA 25.01.2024"),
            ("R22O200496", "TEPE SAVUNMA"),
            ("R22O200584", "TEPE SAVUNMA"),
            ("R22O200593", "TEPE SAVUNMA"),
            ("R22O200595", "TEPE SAVUNMA"),
            ("R22O200625", "TEPE SAVUNMA"),
            ("R22O200630", "TEPE SAVUNMA"),
            ("R22O200808", "TEPE SAVUNMA"),
            ("R22O200811", "TEPE SAVUNMA"),
            ("R22O200814", "TEPE SAVUNMA"),
            ("R22O200942", "TEPE SAVUNMA"),
            ("R22O200943", "TEPE SAVUNMA"),
            ("R22O200945", "TEPE SAVUNMA"),
            ("R22O200953", "TEPE SAVUNMA"),
            ("R22O200956", "TEPE SAVUNMA"),
            ("R22O200958", "TEPE SAVUNMA"),
            ("R22O200960", "TEPE SAVUNMA"),
            ("R22O201303", "TEPE SAVUNMA"),
            ("R22O201306", "TEPE SAVUNMA"),
            ("R22O201307", "TEPE SAVUNMA"),
            ("R22O201309", "TEPE SAVUNMA"),
            ("R22O201311", "TEPE SAVUNMA"),
            ("R22O201315", "TEPE SAVUNMA"),
            ("R22O201316", "TEPE SAVUNMA"),
            ("R22O201319", "TEPE SAVUNMA"),
            ("R22O201320", "TEPE SAVUNMA"),
            ("R22O201964", "TEPE SAVUNMA"),
            ("R22O201965", "TEPE SAVUNMA"),
            ("R22O201969", "TEPE SAVUNMA"),
            ("R22O201977", "TEPE SAVUNMA"),
        ],
    },
    {
        "ad": "Tepe Savunma – Adana projesi",
        "islem": "KIRALAMA",
        "cari": "TEPE SAVUNMA VE GÜVENLİK SİSTEMLERİ SANAYİ ANONİM ŞİRKETİ",
        "proje": "Adana Projesi",
        "baslangic": "2026-12-12",
        "cihazlar": [
            ("24918A1363", "TEPE SAVUNMA VE GÜV. SİS. - ADANA PROJESİ"),
            ("24918A1364", "TEPE SAVUNMA VE GÜV. SİS. - ADANA PROJESİ"),
            ("24918A1365", "TEPE SAVUNMA VE GÜV. SİS. - ADANA PROJESİ"),
            ("24918A1366", "TEPE SAVUNMA VE GÜV. SİS. - ADANA PROJESİ"),
            ("24918A1367", "TEPE SAVUNMA VE GÜV. SİS. - ADANA PROJESİ · UZUN SÜRELİ KİRALAMA"),
        ],
    },
    {
        "ad": "İstanbul İleri Teknoloji",
        "islem": "KIRALAMA",
        "cari": "İSTANBUL İLERİ TEKNOLOJİ ÜR.VE ORG.SAN.VE TİC.LTD.ŞTİ.",
        "proje": None,
        "baslangic": "2026-12-12",
        "cihazlar": [
            ("24606A0893", "İSTANBUL İLERİ TTEKNOLOJİ · EKSİK  İADE"),
            ("24606A0894", "İSTANBUL İLERİ TTEKNOLOJİ"),
            ("24606A1673", "İSTANBUL İLERİ TTEKNOLOJİ"),
            ("24606A1677", "İSTANBUL İLERİ TTEKNOLOJİ"),
        ],
    },
    {
        "ad": "Esas Güvenlik – satıldı",
        "islem": "SATIS",
        "cari": "ESAS GÜVENLİK ANONİM ŞİRKETİ",
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("R223261835", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R223261844", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R226090223", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R226090512", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R226090633", "ESAS GÜVENLİK  SİM KARTLI - SATILDI · SİM KARTLI"),
            ("R226090636", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R226090638", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R22O200484", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R22O200499", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
            ("R22O200819", "ESAS GÜVENLİK  SİM KARTLI - SATILDI"),
        ],
    },
    {
        "ad": "OEC Elektronik – satıldı",
        "islem": "SATIS",
        "cari": "OEC ELEKTRONİK HABERLEŞME SİSTEMLERİ LTD. ŞTİ.",
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("R21D021046", "OEC ELEKTRONİK - SATILDI"),
            ("R223261451", "OEC ELEKTRONİK - SATILDI"),
            ("R223261470", "OEC ELEKTRONİK - SATILDI"),
            ("R223261588", "OEC ELEKTRONİK - SATILDI"),
            ("R223261847", "OEC ELEKTRONİK - SATILDI"),
            ("R223261883", "OEC ELEKTRONİK - SATILDI"),
            ("R223262128", "OEC ELEKTRONİK - SATILDI"),
            ("R226090226", "OEC ELEKTRONİK - SATILDI"),
            ("R226090227", "OEC ELEKTRONİK - SATILDI"),
            ("R226090228", "OEC ELEKTRONİK - SATILDI"),
            ("R226090229", "OEC ELEKTRONİK - SATILDI"),
            ("R226090232", "OEC ELEKTRONİK - SATILDI"),
            ("R226090233", "OEC ELEKTRONİK - SATILDI"),
            ("R226090234", "OEC ELEKTRONİK - SATILDI"),
            ("R226090235", "OEC ELEKTRONİK - SATILDI"),
            ("R226090236", "OEC ELEKTRONİK - SATILDI"),
            ("R226090237", "OEC ELEKTRONİK - SATILDI"),
            ("R226090238", "OEC ELEKTRONİK - SATILDI"),
            ("R226090239", "OEC ELEKTRONİK - SATILDI"),
            ("R226090240", "OEC ELEKTRONİK - SATILDI"),
            ("R226090242", "OEC ELEKTRONİK - SATILDI"),
            ("R226090503", "OEC ELEKTRONİK - SATILDI"),
            ("R226090506", "OEC ELEKTRONİK - SATILDI"),
            ("R226090509", "OEC ELEKTRONİK - SATILDI"),
            ("R226090513", "OEC ELEKTRONİK - SATILDI"),
            ("R226090514", "OEC ELEKTRONİK - SATILDI"),
            ("R226090515", "OEC ELEKTRONİK - SATILDI"),
            ("R226090516", "OEC ELEKTRONİK - SATILDI"),
            ("R226090517", "OEC ELEKTRONİK - SATILDI"),
            ("R226090519", "OEC ELEKTRONİK - SATILDI"),
            ("R226090520", "OEC ELEKTRONİK - SATILDI"),
            ("R226090522", "OEC ELEKTRONİK - SATILDI"),
            ("R226090556", "OEC ELEKTRONİK - SATILDI · SİM KARTSIZ"),
            ("R226090632", "OEC ELEKTRONİK - SATILDI"),
            ("R226090634", "OEC ELEKTRONİK - SATILDI"),
            ("R226090637", "OEC ELEKTRONİK - SATILDI"),
            ("R226090639", "OEC ELEKTRONİK - SATILDI"),
            ("R226090640", "OEC ELEKTRONİK - SATILDI"),
            ("R226090641", "OEC ELEKTRONİK - SATILDI"),
            ("R226090642", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200063", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200373", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200481", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200581", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200596", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200597", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200599", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200736", "OEC ELEKTRONİK - SATILDI"),
            ("R22O200954", "OEC ELEKTRONİK - SATILDI"),
            ("R22O201084", "OEC ELEKTRONİK - SATILDI"),
        ],
    },
    {
        "ad": "Peak Haberleşme – satıldı",
        "islem": "SATIS",
        "cari": "PEAK HABERLEŞME VE GÜVENLİK SİSTEMLERİ SANAYİ TİCARET LTD.ŞTİ.",
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("24123A1515", "PEAK HABERLEŞME - SATILDI · 2025-10-09 00:00:00"),
            ("R22O200947", "PEAK HABERLEŞME - SATILDI · 2026-03-25 00:00:00"),
        ],
    },
    {
        "ad": "Technorf – satış",
        "islem": "SATIS",
        "cari": "TECHNORF TELEKOMÜNİKASYON ANONİM ŞİRKETİ",
        "proje": None,
        "baslangic": None,
        "cihazlar": [("24123A1388", "TECHNORF - SATIŞ · 2025-08-05 00:00:00")],
    },
    {
        "ad": "Teknik servis anakartını aldı",
        "islem": "YEDEK_PARCA",
        "cari": None,
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("24123A1374", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1378", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1380", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1381", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1382", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1386", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1387", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1519", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24123A1531", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("24D13A0116", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("R21D021053", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("R21D021059", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("R22O200732", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("R22O200949", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("R22O201318", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
            ("R22O201962", "TEKNİK SERVİS ANAKARTINI ALDI - SATIŞ"),
        ],
    },
    {
        "ad": "Doruk Kayak – Uludağ projesi (gelmeyen)",
        "islem": "KAYIP",
        "cari": None,
        "proje": "Uludağ Projesi",
        "baslangic": None,
        "cihazlar": [
            ("24606A0882", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
            ("24606A0886", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
            ("24606A0891", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
            ("24606A1227", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
            ("24606A1671", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
            ("24606A1679", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
            ("24606A1746", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
            ("24606A1747", "DORUK KAYAK EĞİTİM ULUDAĞ PROJESİ  GELMEYEN"),
        ],
    },
    {
        "ad": "Eksik iade (müşteriden dönmeyen)",
        "islem": "KAYIP",
        "cari": None,
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("21611A1485", "5GB"),
            ("24606A1759", "COP31 ANTALYA EKSİK İADE GELDİ"),
            ("24606A2405", "EKSİK İADE EDİLDİ · 2026-10-15 00:00:00 · BLUECHİP"),
            (
                "24606A2410",
                "EKSİK İADE EDİLDİ · 2026-06-18 00:00:00 · BLUECHİP - İSTANBUL PARK İŞİ",
            ),
            ("24905A0555", "EKSİK İADE EDİLDİ · 2026-09-02 00:00:00 · WİLUSA TURİZM"),
            ("24905A0560", "COP31 ANTALYA EKSİK İADE GELDİ"),
            ("24905A0694", "COP31 ANTALYA EKSİK İADE GELDİ"),
            ("25611A0114", "EKSİK İADE EDİLDİ · 2026-10-08 00:00:00 · CLEANBOX"),
            ("R21D021285", "EKSİK İADE EDİLDİ · 2026-10-12 00:00:00 · ZEUS MEDYA"),
        ],
    },
    {
        "ad": "Arızalı",
        "islem": "ARIZALI",
        "cari": None,
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("20D12A2738", "ARIZALI"),
            ("20D12A2746", "ARIZALI"),
            ("21611A1101", "ARIZALI"),
            ("21611A1104", "ARIZALI"),
            ("21611A1479", "ARIZALI"),
            ("21708A0057", "ARIZALI"),
            ("21708A0241", "ARIZALI"),
            ("21904A2224", "ARIZALI"),
            ("21923A1946", "ARIZALI"),
            ("21923A2435", "ARIZALI"),
            ("21O26A1131", "ARIZALI"),
            ("R226091085", "TEKNİK SERVİS'DE SORUNU ÇÖZÜLMEYE ÇALIŞIYOR"),
            ("R22O200583", "ARIZALI - ANAKART DEĞİŞMESİ GEREKLİ"),
            ("R22O200626", "ARIZALI - ANAKART DEĞİŞMESİ GEREKLİ"),
            ("R22O200627", "ARIZALI - ANAKART DEĞİŞMESİ GEREKLİ"),
            ("R22O200818", "ARIZALI - ANAKART DEĞİŞMESİ GEREKLİ"),
        ],
    },
    {
        "ad": "Bataryası yok",
        "islem": "NOT",
        "cari": None,
        "proje": None,
        "baslangic": None,
        "cihazlar": [("21611A0721", "BATARYALARI YOK"), ("21904A2139", "BATARYALARI YOK")],
    },
    {
        "ad": "Demo",
        "islem": "NOT",
        "cari": None,
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("24123A0854", "DEMO CİHAZ OLARAK KULLANILIYOR"),
            ("R21D021050", "HYTERA DEMO"),
            ("R223261838", "DENGE GLOBAL MOBİL 3. KAT · DEMO"),
            ("R223261993", "HYTERA DEMO · DEMO"),
            ("R226090936", "MUSTAFA YÜKSEL"),
            ("R22O200036", "ÇAĞATAY KORUÇ DEMO · DEMO"),
            ("R22O200586", "ÇAĞATAY KORUÇ DEMO"),
            ("R22O201312", "MUSTAFA YÜKSEL · DEMO"),
        ],
    },
    {
        "ad": "Şirket içi kullanım (3. kat)",
        "islem": "NOT",
        "cari": None,
        "proje": None,
        "baslangic": None,
        "cihazlar": [
            ("R223261456", "DENGE GLOBAL MOBİL 3.KAT"),
            ("R22O200589", "DENGE GLOBAL MOBİL 3.KAT"),
        ],
    },
]


async def _hesap(db, unvan: str) -> Account:
    hesaplar = (
        await db.scalars(
            select(Account).where(Account.title == unvan, Account.is_deleted.is_(False))
        )
    ).all()
    if len(hesaplar) != 1:
        raise ValueError(f"Cari bulunamadı ya da birden çok: {unvan} ({len(hesaplar)})")
    return hesaplar[0]


async def _cihazlar(db, grup: dict) -> tuple[list[tuple[RentalAsset, str]], list[str]]:
    bulunan, yok = [], []
    for seri, notu in grup["cihazlar"]:
        cihaz = await db.scalar(
            select(RentalAsset).where(
                RentalAsset.serial_key == normalize_seri(seri), RentalAsset.is_deleted.is_(False)
            )
        )
        if cihaz is None:
            yok.append(seri)
        else:
            bulunan.append((cihaz, notu))
    return bulunan, yok


async def _kiralama(db, grup, cihazlar, user, clock, rapor) -> None:
    hesap = await _hesap(db, grup["cari"])
    isaret = f"{KAYNAK}: {grup['ad']}"
    if await db.scalar(
        select(Rental.id).where(Rental.customer_id == hesap.id, Rental.notes == isaret)
    ):
        rapor.append(f"  atlandı: kiralama zaten açılmış ({isaret})")
        return
    islenecek = [(c, n) for c, n in cihazlar if c.durum in DEPO_DURUMLARI]
    if len(islenecek) != len(cihazlar):
        rapor.append(f"  {len(cihazlar) - len(islenecek)} cihaz depoda değil, kiralamaya girmez")
    if not islenecek:
        return
    hazir_degil = [c for c, _ in islenecek if c.durum == "HAZIR_DEGIL"]
    if hazir_degil:
        await env.kontrol(
            db,
            user,
            clock,
            [env.KontrolSatiri(sonuc="UYGUN", kiralik_id=c.id) for c in hazir_degil],
        )
    urunler: dict[int, list[RentalAsset]] = defaultdict(list)
    for c, _ in islenecek:
        urunler[c.product_id].append(c)
    baslangic = date.fromisoformat(grup["baslangic"])
    kiralama = await kiralama_svc.olustur(
        db,
        kiralama_svc.KiralamaGirdisi(
            birim=BIRIM,
            customer_id=hesap.id,
            baslangic=baslangic,
            bitis=BITIS,
            proje_adi=grup["proje"],
            notes=isaret,
            kalemler=[
                kiralama_svc.KalemGirdisi(product_id=pid, qty=len(cs))
                for pid, cs in urunler.items()
            ],
        ),
        user=user,
        clock=clock,
    )
    await kiralama_svc.planla(db, kiralama, user=user, clock=clock)
    kalemler = {k.product_id: k.id for k in await tahsis_svc.kalemler(db, kiralama.id)}
    await tahsis_svc.tahsis_et(
        db,
        kiralama,
        [
            tahsis_svc.TahsisSatiri(kalem_id=kalemler[pid], kiralik_idler=[c.id for c in cs])
            for pid, cs in urunler.items()
        ],
        user=user,
        clock=clock,
    )
    await tahsis_svc.sevk_et(
        db,
        kiralama,
        None,
        at=datetime(baslangic.year, baslangic.month, baslangic.day, 9, tzinfo=UTC),
        user=user,
        clock=clock,
        note=KAYNAK,
    )
    rapor.append(f"  {kiralama.rental_no}: {len(islenecek)} cihaz kirada ({hesap.title})")


async def _cikis(db, grup, cihazlar, user, clock, rapor) -> None:
    islenecek = [c for c, _ in cihazlar if c.durum in DEPO_DURUMLARI]
    if not islenecek:
        rapor.append("  atlandı: hepsi zaten işlenmiş")
        return
    neden = "CIHAZ_SATISI" if grup["islem"] == "SATIS" else "YEDEK_PARCA"
    aciklama = f"{grup['cari']} — {KAYNAK}" if grup["cari"] else KAYNAK
    for i in range(0, len(islenecek), 50):
        await env.cikis(
            db,
            user,
            clock,
            neden=neden,
            aciklama=aciklama,
            kiralik_idler=[c.id for c in islenecek[i : i + 50]],
        )
    rapor.append(f"  {len(islenecek)} cihaz envanterden çıktı ({neden})")


async def _kayip(db, grup, cihazlar, user, clock, rapor) -> None:
    sayi = 0
    for c, notu in cihazlar:
        if c.durum not in DEPO_DURUMLARI:
            continue
        await env.hareket_yaz(
            db,
            tur="KAYIP",
            product_id=c.product_id,
            qty=1,
            clock=clock,
            user=user,
            asset=c,
            from_warehouse_id=c.warehouse_id,
            from_durum=c.durum,
            to_durum="KAYIP",
            note=f"{KAYNAK}: {notu or grup['ad']}",
        )
        sayi += 1
    rapor.append(f"  {sayi} cihaz kayıp")


async def _arizali(db, grup, cihazlar, user, clock, rapor) -> None:
    islenmis = set(
        await db.scalars(
            select(RentalCheck.asset_id).where(
                RentalCheck.asset_id.in_([c.id for c, _ in cihazlar]),
                RentalCheck.sonuc == "ARIZALI",
                RentalCheck.aciklama.startswith(KAYNAK),
            )
        )
    )
    islenecek = [(c, n) for c, n in cihazlar if c.durum in DEPO_DURUMLARI and c.id not in islenmis]
    if not islenecek:
        rapor.append("  atlandı: hepsi zaten işlenmiş")
        return
    await env.kontrol(
        db,
        user,
        clock,
        [
            env.KontrolSatiri(
                sonuc="ARIZALI", kiralik_id=c.id, aciklama=f"{KAYNAK}: {n or 'Arızalı'}"
            )
            for c, n in islenecek
        ],
    )
    rapor.append(f"  {len(islenecek)} cihaz arızalı kontrolüyle hazır değil")


async def _not(db, grup, cihazlar, user, clock, rapor) -> None:
    sayi = 0
    for c, notu in cihazlar:
        metin = f"{KAYNAK}: {notu}"
        if c.notes and metin in c.notes:
            continue
        yeni = f"{c.notes}\n{metin}" if c.notes else metin
        await env.cihaz_guncelle(db, user, clock, c, {"notes": yeni})
        sayi += 1
    rapor.append(f"  {sayi} cihaza not yazıldı")


ISLEMLER = {
    "KIRALAMA": _kiralama,
    "SATIS": _cikis,
    "YEDEK_PARCA": _cikis,
    "KAYIP": _kayip,
    "ARIZALI": _arizali,
    "NOT": _not,
}


async def yonetici_bul(db, kullanici: str | None = None) -> User | None:
    """İşlemi yapan kullanıcı: verilen ad ya da ilk etkin yönetici (ADMIN)."""
    from app.models import Role

    stmt = select(User)
    if kullanici:
        stmt = stmt.where(User.username == kullanici)
    else:
        stmt = stmt.join(Role, Role.id == User.role_id).where(
            Role.code == "ADMIN", User.is_active.is_(True)
        )
    return await db.scalar(stmt.order_by(User.id).limit(1))


async def daha_once_islendi(db) -> bool:
    """Listenin izi (KAYNAK) kiralama, hareket, kontrol ya da cihaz notunda var mı?

    Düz SQL: göç bağlantısında oturum şirkete bağlı değildir, ORM'in şirket
    süzgeci kaydı gizleyip "işlenmemiş" dedirtebilir.
    """
    return bool(
        await db.scalar(
            text(
                "SELECT EXISTS (SELECT 1 FROM rentals WHERE strpos(notes, :k) > 0)"
                " OR EXISTS (SELECT 1 FROM rental_inventory_movements WHERE strpos(note, :k) > 0)"
                " OR EXISTS (SELECT 1 FROM rental_checks WHERE strpos(aciklama, :k) > 0)"
                " OR EXISTS (SELECT 1 FROM rental_assets WHERE strpos(notes, :k) > 0)"
            ),
            {"k": KAYNAK},
        )
    )


async def isle(db, user: User) -> list[str]:
    """Bütün grupları işler; COMMIT ETMEZ. Her grup kendi savepoint'inde:
    bir grup hata verirse yalnız o atlanır, rapora yazılır."""
    clock = RealClock()
    rapor: list[str] = []
    # Haberleşme kiralama deposu DENGE TELEKOM şirketinde; ekrandaki gibi
    # kullanıcı o şirkete bağlanır (üyesi değilse şirket süzgeci boş kalır).
    if await sirketler.oturuma_bagla(db, user, SIRKET) != SIRKET:
        return [f"{user.username} {SIRKET} şirketinde işlem yapamıyor; hiçbir şey yazılmadı"]
    for grup in GRUPLAR:
        satirlar = [f"{grup['ad']} [{grup['islem']}]"]
        try:
            async with db.begin_nested():
                cihazlar, yok = await _cihazlar(db, grup)
                satirlar[0] += f" — {len(cihazlar)} cihaz"
                if yok:
                    satirlar.append(f"  ERP'de yok: {', '.join(yok)}")
                if cihazlar:
                    await ISLEMLER[grup["islem"]](db, grup, cihazlar, user, clock, satirlar)
        except Exception as exc:  # noqa: BLE001 — grup atlanır, öteki gruplar sürer
            satirlar.append(f"  HATA, grup atlandı: {exc}")
        rapor.extend(satirlar)
    return rapor


async def calistir(kullanici: str | None, uygula: bool) -> int:
    async with get_session_factory()() as db:
        user = await yonetici_bul(db, kullanici)
        if user is None:
            print(f"Kullanıcı yok: {kullanici or 'ADMIN'}", file=sys.stderr)
            return 2
        print("\n".join(await isle(db, user)))
        if uygula:
            await db.commit()
            print("YAZILDI.")
        else:
            await db.rollback()
            print("ÖNİZLEME — hiçbir şey yazılmadı (--uygula ile yazar).")
    return 0


def main() -> None:
    ayr = argparse.ArgumentParser(description="Kiralık P.O.C. listesini envantere işler.")
    ayr.add_argument("--kullanici", help="İşlemi yapan kullanıcı adı; boşsa ilk yönetici.")
    ayr.add_argument("--uygula", action="store_true", help="Yazar; verilmezse önizler.")
    a = ayr.parse_args()
    sys.exit(asyncio.run(calistir(a.kullanici, a.uygula)))


if __name__ == "__main__":
    main()
