"""PDKS aşama 1 (kararlar PDKS_KARARLAR_2026-12-16.md, K1–K8).

Kilitlenenler:
- İlk basıştan önce aydınlatma metni okunur (409 AYDINLATMA_GEREKLI).
- Düğme ile giriş/çıkış; aynı yönde 2 dk içinde ikinci basış 409.
- QR: tanıtılmamış kod 400; tanıtılmış kapıyla kaynak QR ve kapı adı.
- Kapı tanıtmak `pdks.yonet` ister; aynı QR iki kez tanıtılamaz.
- ERP'nin ürettiği kapı QR'ı (19 Ara): kod sunucuda üretilir; telefon kamerası
  sayfası kodu, ERP içi okuyucu tam adresi gönderir, ikisi de aynı kapıya düşer;
  günün ilk okutması giriş, sonraki çıkış. Kaldırılan kapının QR'ı reddedilir.
- Gün özeti: tolerans sınırı (08:55 geç değil, 08:56 geç), dünkü çıkışsız gün
  CIKIS_YOK, hafta sonu kaydı MESAI_DISI.
- Şirket içi/dışı konumdan (30 Ara): kapıya uzaklık; QR'da konum zorunlu ve
  yeterince kesin olmalı; ağ (IP) sonucu etkilemez. Düğmede konum isteğe bağlı.
- Görünürlük: kişi kendini, yönetici bağlısını, İK herkesi; başkası 404.
"""

from datetime import UTC, date, datetime

import pytest

from app.models import IzinTalebi
from app.services import settings as ayar_svc
from tests.integration.test_personel import _giris

pytestmark = pytest.mark.integration

# 2026-12-14 Pazartesi; Türkiye UTC+3 → 08:30 yerel = 05:30 UTC.
PAZARTESI = datetime(2026, 12, 14, 5, 30, tzinfo=UTC)


def _an(gun: int, saat: int, dakika: int) -> datetime:
    """Aralık 2026'nın `gun`ündeki yerel saat (UTC+3)."""
    return datetime(2026, 12, gun, saat - 3, dakika, tzinfo=UTC)


@pytest.fixture
async def ortam(db, kullanici_ac):
    ik = await kullanici_ac("ik_uzmani", "IK")
    mudur = await kullanici_ac("mudur", "SATIS")
    calisan = await kullanici_ac("calisan", "SATIS")
    yabanci = await kullanici_ac("yabanci", "SATIS")
    calisan.yonetici_id = mudur.id
    await db.commit()
    return {"ik": ik, "mudur": mudur, "calisan": calisan, "yabanci": yabanci}


async def _hazir(client, kim: str):
    await _giris(client, kim)
    assert (await client.post("/api/pdks/aydinlatma/okudum")).status_code == 200


async def _saat(client, an: datetime, kim: str = "calisan"):
    """Saati atlat ve yeniden gir (uzun atlama oturumu düşürür)."""
    client.clock.set(an)
    await _giris(client, kim)


# Örnek kapı; 0,001 derece enlem yaklaşık 111 m.
KAPI = {"enlem": 39.92, "boylam": 32.85}


def _konum(kuzey_m: float = 0, dogruluk_m: float | None = 15) -> dict:
    return {**KAPI, "enlem": KAPI["enlem"] + kuzey_m / 111_195, "dogruluk_m": dogruluk_m}


async def _bas(client, yon: str, **kw):
    return await client.post("/api/pdks/basis", json={"yon": yon, **kw})


async def test_aydinlatma_okunmadan_basilmaz(client, ortam):
    client.clock.set(PAZARTESI)
    await _giris(client, "calisan")
    cevap = await _bas(client, "GIRIS")
    assert cevap.status_code == 409
    assert cevap.json()["detail"]["neden"] == "AYDINLATMA_GEREKLI"
    assert (await client.post("/api/pdks/aydinlatma/okudum")).status_code == 200
    assert (await _bas(client, "GIRIS")).status_code == 201


async def test_dugme_giris_cikis_ve_mukerrer(client, ortam):
    client.clock.set(_an(14, 8, 35))
    await _hazir(client, "calisan")
    bugun = (await client.get("/api/pdks/bugun")).json()
    assert bugun["takip_edilir"] and bugun["sonraki_yon"] == "GIRIS"

    cevap = await _bas(client, "GIRIS", konum={"enlem": 41.0, "boylam": 29.0, "dogruluk_m": 12})
    assert cevap.status_code == 201, cevap.text
    assert cevap.json()["kaynak"] == "DUGME" and cevap.json()["saat"] == "08:35"
    client.clock.advance(seconds=60)
    assert (await _bas(client, "GIRIS")).status_code == 409

    await _saat(client, _an(14, 18, 5))
    assert (await _bas(client, "CIKIS")).status_code == 201
    bugun = (await client.get("/api/pdks/bugun")).json()
    assert bugun["sonraki_yon"] == "GIRIS"
    assert bugun["ozet"]["durum"] == "TAM"
    assert bugun["ozet"]["calisilan_dk"] == 9 * 60 + 30


async def test_kapi_qr_tanit_ve_okut(client, db, ortam):
    client.clock.set(PAZARTESI)
    await _giris(client, "calisan")
    assert (
        await client.post("/api/pdks/kapilar", json={"ad": "Kapı", "qr_metni": "x"})
    ).status_code == 403
    await client.post("/api/auth/logout")

    await _giris(client, "ik_uzmani")
    cevap = await client.post(
        "/api/pdks/kapilar", json={"ad": "Merkez giriş", "qr_metni": "DENGE-KAPI-1"}
    )
    assert cevap.status_code == 201, cevap.text
    tekrar = await client.post(
        "/api/pdks/kapilar", json={"ad": "Başka", "qr_metni": " DENGE-KAPI-1 "}
    )
    assert tekrar.status_code == 409
    await ayar_svc.set_many(db, {"ofis_ag_listesi": ["10.10.0.0/16"]}, None)
    await db.commit()
    await client.post("/api/auth/logout")

    await _hazir(client, "calisan")
    assert (await _bas(client, "GIRIS", qr_metni="SAHTE")).status_code == 400
    cevap = await _bas(client, "GIRIS", qr_metni="DENGE-KAPI-1", konum=_konum())
    assert cevap.status_code == 201, cevap.text
    k = cevap.json()
    assert k["kaynak"] == "QR" and k["kapi"] == "Merkez giriş"
    # Konumu girilmemiş kapı: ofis ağı listesi dolu olsa da "dışarıda" denmez.
    assert k["yer_etiketi"] == "BILINMIYOR" and k["uzaklik_m"] is None

    ay = (await client.get("/api/pdks/ay?yil=2026&ay=12")).json()
    gun = next(g for g in ay["gunler"] if g["gun"] == "2026-12-14")
    assert gun["sirket_disi_qr"] is False


async def test_erp_kapi_qr_kamera_ile_giris_cikis(client, ortam):
    client.clock.set(PAZARTESI)
    await _giris(client, "calisan")
    assert (await client.post("/api/pdks/kapilar/yeni-qr", json={"ad": "Kapı"})).status_code == 403
    await client.post("/api/auth/logout")

    await _giris(client, "ik_uzmani")
    cevap = await client.post("/api/pdks/kapilar/yeni-qr", json={"ad": "Merkez giriş"})
    assert cevap.status_code == 201, cevap.text
    kapi = cevap.json()
    kod = kapi["qr_kodu"]
    assert kod and len(kod) >= 16
    liste = (await client.get("/api/pdks/kapilar")).json()
    assert [k["qr_kodu"] for k in liste] == [kod]
    await client.post("/api/auth/logout")

    # Telefon kamerası: /pdks/okut?k=KOD sayfası kodu gönderir → giriş.
    await _hazir(client, "calisan")
    bugun = (await client.get("/api/pdks/bugun")).json()
    assert bugun["sonraki_yon"] == "GIRIS"
    giris = await _bas(client, "GIRIS", qr_metni=kod, konum=_konum())
    assert giris.status_code == 201, giris.text
    assert giris.json()["kaynak"] == "QR" and giris.json()["kapi"] == "Merkez giriş"

    # Akşam ERP içi okuyucu tam adresi okur → çıkış, aynı kapı.
    await _saat(client, _an(14, 18, 5))
    assert (await client.get("/api/pdks/bugun")).json()["sonraki_yon"] == "CIKIS"
    adres = f"https://erp.ornek.test/pdks/okut?k={kod}"
    cikis = await _bas(client, "CIKIS", qr_metni=adres, konum=_konum())
    assert cikis.status_code == 201, cikis.text
    assert cikis.json()["yon"] == "CIKIS" and cikis.json()["kapi"] == "Merkez giriş"

    # Kaldırılan kapının QR'ı artık tanınmaz.
    await client.post("/api/auth/logout")
    await _giris(client, "ik_uzmani")
    assert (await client.delete(f"/api/pdks/kapilar/{kapi['id']}")).status_code == 204
    await client.post("/api/auth/logout")
    await _giris(client, "calisan")
    await _saat(client, _an(15, 8, 20))
    assert (await _bas(client, "GIRIS", qr_metni=kod)).status_code == 400


async def _konumlu_kapi(client, yaricap_m: int = 150) -> tuple[int, str]:
    await _giris(client, "ik_uzmani")
    kapi = (await client.post("/api/pdks/kapilar/yeni-qr", json={"ad": "Merkez"})).json()
    cevap = await client.put(
        f"/api/pdks/kapilar/{kapi['id']}/konum", json={**KAPI, "yaricap_m": yaricap_m}
    )
    assert cevap.status_code == 200, cevap.text
    await client.post("/api/auth/logout")
    return kapi["id"], kapi["qr_kodu"]


@pytest.mark.parametrize(
    ("kuzey_m", "dogruluk_m", "yer"),
    [
        (0, 10, "SIRKET"),
        (140, 0, "SIRKET"),
        (170, 0, "DIS"),
        (220, 80, "SIRKET"),  # bina içi sapma payı kişinin lehine
        (300, 400, "DIS"),  # pay en çok 100 m
        (5000, 10, "DIS"),
    ],
)
async def test_qr_yeri_konumdan(client, db, ortam, kuzey_m, dogruluk_m, yer):
    client.clock.set(PAZARTESI)
    # İstemci ofis ağında değil (mobil veri): sonuca etkisi yok.
    await ayar_svc.set_many(db, {"ofis_ag_listesi": ["10.10.0.0/16"]}, None)
    await db.commit()
    _, kod = await _konumlu_kapi(client)
    await _hazir(client, "calisan")
    cevap = await _bas(client, "GIRIS", qr_metni=kod, konum=_konum(kuzey_m, dogruluk_m))
    assert cevap.status_code == 201, cevap.text  # dışarıdaki de kaydedilir
    assert cevap.json()["yer_etiketi"] == yer
    assert abs(cevap.json()["uzaklik_m"] - kuzey_m) <= 2
    ay = (await client.get("/api/pdks/ay?yil=2026&ay=12")).json()
    gun = next(g for g in ay["gunler"] if g["gun"] == "2026-12-14")
    assert gun["sirket_disi_qr"] is (yer == "DIS")


@pytest.mark.parametrize(
    ("konum", "neden"),
    [
        (None, "KONUM_GEREKLI"),
        ({}, "KONUM_GEREKLI"),
        ({"enlem": 95, "boylam": 32}, "KONUM_GEREKLI"),
        (_konum(0, 501), "KONUM_KABA"),
        (_konum(0, None), "KONUM_KABA"),
        (_konum(0, -1), "KONUM_KABA"),
    ],
)
async def test_qr_konumsuz_ya_da_kaba_kaydedilmez(client, ortam, konum, neden):
    client.clock.set(PAZARTESI)
    _, kod = await _konumlu_kapi(client)
    await _hazir(client, "calisan")
    cevap = await _bas(client, "GIRIS", qr_metni=kod, konum=konum)
    assert cevap.status_code == 422, cevap.text
    assert cevap.json()["detail"]["neden"] == neden
    assert (await client.get("/api/pdks/bugun")).json()["kayitlar"] == []
    # Düğme (saha) konumsuz da çalışır; yer etiketi taşımaz.
    dugme = await _bas(client, "GIRIS", konum=konum)
    assert dugme.status_code == 201 and dugme.json()["yer_etiketi"] is None


async def test_kapi_konumu_yetki_ve_sinirlar(client, ortam):
    client.clock.set(PAZARTESI)
    kapi_id, _ = await _konumlu_kapi(client, 200)
    yol = f"/api/pdks/kapilar/{kapi_id}/konum"
    await _giris(client, "mudur")
    assert (await client.put(yol, json=KAPI)).status_code == 403
    await client.post("/api/auth/logout")
    await _giris(client, "ik_uzmani")
    kapi = (await client.get("/api/pdks/kapilar")).json()[0]
    assert (kapi["enlem"], kapi["boylam"], kapi["yaricap_m"]) == (39.92, 32.85, 200)
    assert (await client.put(yol, json={**KAPI, "yaricap_m": 10})).status_code == 422
    assert (await client.put(yol, json={"enlem": 91, "boylam": 0})).status_code == 422
    assert (await client.put("/api/pdks/kapilar/999999/konum", json=KAPI)).status_code == 404


def test_qr_cozumle():
    from app.services.pdks import qr_cozumle

    assert qr_cozumle(" https://erp.x/pdks/okut?k=ABC123 ") == "ABC123"
    assert qr_cozumle("https://erp.x/pdks/okut?k=ABC&z=1") == "ABC"
    assert qr_cozumle("1744357433951x883469653453832200") == "1744357433951x883469653453832200"
    assert qr_cozumle("https://baska.site/giris?k=ABC") == "https://baska.site/giris?k=ABC"
    assert qr_cozumle("https://erp.x/pdks/okut") == "https://erp.x/pdks/okut"


@pytest.mark.parametrize("dakika,durum,gec", [(55, "TAM", 0), (56, "GEC", 11)])
async def test_tolerans_siniri(client, ortam, dakika, durum, gec):
    client.clock.set(_an(14, 8, dakika))
    await _hazir(client, "calisan")
    await _bas(client, "GIRIS")
    ozet = (await client.get("/api/pdks/bugun")).json()["ozet"]
    assert ozet["durum"] == durum and ozet["gec_dk"] == gec


async def test_ay_ozeti_cikis_yok_ve_hafta_sonu(client, ortam):
    await _saat(client, _an(12, 10, 0))  # Cumartesi
    await client.post("/api/pdks/aydinlatma/okudum")
    await _bas(client, "GIRIS")
    await _saat(client, _an(14, 8, 20))  # Pazartesi, çıkış yok
    await _bas(client, "GIRIS")
    await _saat(client, _an(15, 9, 0))  # Salı (bugün)
    ay = (await client.get("/api/pdks/ay?yil=2026&ay=12")).json()
    gunler = {g["gun"]: g["durum"] for g in ay["gunler"]}
    assert gunler["2026-12-12"] == "MESAI_DISI"
    assert gunler["2026-12-13"] == "HAFTA_SONU"
    assert gunler["2026-12-14"] == "CIKIS_YOK"
    assert gunler["2026-12-15"] == "KAYIT_YOK"
    assert "2026-12-16" not in gunler  # gelecek gün yok
    assert ay["gunler"][0]["gun"] == "2026-12-15"  # en yeni üstte


async def test_gorunurluk(client, ortam):
    client.clock.set(PAZARTESI)
    kisi = ortam["calisan"].id
    await _giris(client, "mudur")
    assert (await client.get(f"/api/pdks/ay?kisi_id={kisi}")).status_code == 200
    assert {k["id"] for k in (await client.get("/api/pdks/kisiler")).json()} == {
        ortam["mudur"].id,
        kisi,
    }
    await client.post("/api/auth/logout")

    await _giris(client, "yabanci")
    assert (await client.get(f"/api/pdks/ay?kisi_id={kisi}")).status_code == 404
    await client.post("/api/auth/logout")

    await _giris(client, "ik_uzmani")
    assert (await client.get(f"/api/pdks/ay?kisi_id={kisi}")).status_code == 200
    assert len((await client.get("/api/pdks/kisiler")).json()) >= 4


# ---------------------------------------------------------------- tüm personel


async def test_gunluk_tum_personel(client, db, ortam):
    """Günlük takip: herkes tek listede; gelmeyen de satır alır, izinli ayrı görünür."""
    db.add(
        IzinTalebi(
            personel_id=ortam["yabanci"].id,
            tur="YILLIK",
            baslangic=date(2026, 12, 14),
            bitis=date(2026, 12, 15),
            gun_sayisi=2,
            vekil_id=ortam["mudur"].id,
            izin_ili="İstanbul",
            iletisim_tel="0500",
            durum="ONAYLANDI",
        )
    )
    await db.commit()
    client.clock.set(_an(14, 9, 10))
    await _hazir(client, "calisan")
    await _bas(client, "GIRIS")
    # Ekibi olmayan yalnız kendini görür.
    kendi = (await client.get("/api/pdks/gun")).json()["satirlar"]
    assert [s["kisi"]["id"] for s in kendi] == [ortam["calisan"].id]
    await client.post("/api/auth/logout")

    await _giris(client, "mudur")
    ekip = (await client.get("/api/pdks/gun?gun=2026-12-14")).json()["satirlar"]
    assert {s["kisi"]["id"] for s in ekip} == {ortam["mudur"].id, ortam["calisan"].id}
    await client.post("/api/auth/logout")

    await _giris(client, "ik_uzmani")
    gun = (await client.get("/api/pdks/gun?gun=2026-12-14")).json()
    satir = {s["kisi"]["id"]: s for s in gun["satirlar"]}
    assert satir[ortam["calisan"].id]["durum"] == "GEC"
    assert satir[ortam["calisan"].id]["ilk_giris"] == "09:10"
    assert len(satir[ortam["calisan"].id]["kayitlar"]) == 1
    assert satir[ortam["mudur"].id]["durum"] == "KAYIT_YOK"
    assert satir[ortam["yabanci"].id]["durum"] == "IZINLI"
    assert sum(gun["sayac"].values()) == len(gun["satirlar"])
    assert (await client.get("/api/pdks/gun?gun=2026-12-15")).status_code == 400  # gelecek


async def test_aylik_tum_personel_kisi_ayiyla_ayni(client, db, ortam):
    """Toplu ay satırı, kişinin kendi ay sayfasındaki sayılarla aynıdır."""
    ortam["yabanci"].ise_giris_tarihi = date(2026, 12, 11)
    await db.commit()
    await _saat(client, _an(14, 9, 10))
    await client.post("/api/pdks/aydinlatma/okudum")
    await _bas(client, "GIRIS")
    await _saat(client, _an(14, 18, 10))
    await _bas(client, "CIKIS")
    await client.post("/api/auth/logout")
    await _saat(client, _an(15, 9, 0), "ik_uzmani")
    toplu = (await client.get("/api/pdks/ay-toplu?yil=2026&ay=12")).json()
    satir = {s["kisi"]["id"]: s for s in toplu["satirlar"]}
    c = satir[ortam["calisan"].id]
    assert (c["gelinen_gun"], c["gec_dk"], c["calisilan_dk"]) == (1, c["gec_dk"], 540)
    assert c["gec_dk"] > 0 and c["sayac"]["GEC"] == 1
    for ad in ("calisan", "yabanci"):
        kisi = ortam[ad].id
        tek = (await client.get(f"/api/pdks/ay?yil=2026&ay=12&kisi_id={kisi}")).json()
        assert tek["sayac"] == satir[kisi]["sayac"]
    assert sum(satir[ortam["yabanci"].id]["sayac"].values()) == 5  # işe girişten sonrası
    bos = await client.get("/api/pdks/ay-toplu?yil=2027&ay=1")
    assert bos.status_code == 200 and bos.json()["satirlar"] == []


async def test_haftalik_tum_personel(client, db, ortam):
    """Hafta pazartesi başlar, bugüne kadar gelir; hücre günlük görünümle aynıdır."""
    ortam["yabanci"].ise_giris_tarihi = date(2026, 12, 15)
    await db.commit()
    await _saat(client, _an(14, 9, 10))
    await client.post("/api/pdks/aydinlatma/okudum")
    await _bas(client, "GIRIS")
    await _saat(client, _an(14, 18, 10))
    await _bas(client, "CIKIS")
    # Ekibi olmayan yalnız kendini görür.
    kendi = (await client.get("/api/pdks/hafta")).json()["satirlar"]
    assert [s["kisi"]["id"] for s in kendi] == [ortam["calisan"].id]
    await client.post("/api/auth/logout")

    await _saat(client, _an(16, 9, 0), "ik_uzmani")
    hafta = (await client.get("/api/pdks/hafta?gun=2026-12-16")).json()
    assert hafta["ilk_gun"] == "2026-12-14"
    satir = {s["kisi"]["id"]: s for s in hafta["satirlar"]}
    c = satir[ortam["calisan"].id]
    assert [g["gun"] for g in c["gunler"]] == ["2026-12-14", "2026-12-15", "2026-12-16"]
    assert (c["gelinen_gun"], c["calisilan_dk"]) == (1, 540)
    gun = (await client.get("/api/pdks/gun?gun=2026-12-14")).json()["satirlar"]
    gunluk = next(s for s in gun if s["kisi"]["id"] == ortam["calisan"].id)
    assert c["gunler"][0] == {k: v for k, v in gunluk.items() if k not in ("kisi", "kayitlar")}
    # İşe girişten önceki gün satırda yok
    assert satir[ortam["yabanci"].id]["gunler"][0]["gun"] == "2026-12-15"
    # Aynı haftanın ileriki günü geçerli, sonraki hafta değil
    assert (await client.get("/api/pdks/hafta?gun=2026-12-20")).json() == hafta
    assert (await client.get("/api/pdks/hafta?gun=2026-12-21")).status_code == 400


async def test_resmi_tatil_kayit_yok_sayilmaz(client, ortam):
    await _saat(client, datetime(2026, 10, 30, 9, 0, tzinfo=UTC))
    ay = (await client.get("/api/pdks/ay?yil=2026&ay=10")).json()
    gunler = {g["gun"]: g["durum"] for g in ay["gunler"]}
    assert gunler["2026-10-29"] == "TATIL" and gunler["2026-10-28"] == "KAYIT_YOK"
