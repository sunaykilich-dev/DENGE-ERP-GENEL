"""PDKS aşama 1 (kararlar PDKS_KARARLAR_2026-12-16.md, K1–K8).

Kilitlenenler:
- İlk basıştan önce aydınlatma metni okunur (409 AYDINLATMA_GEREKLI).
- Düğme ile giriş/çıkış; aynı yönde 2 dk içinde ikinci basış 409.
- QR: tanıtılmamış kod 400; tanıtılmış kapıyla kaynak QR ve kapı adı.
  Ofis ağı listesi doluyken dışarıdan okutulan QR "DIS" işaretlenir (engellenmez).
- Kapı tanıtmak `pdks.yonet` ister; aynı QR iki kez tanıtılamaz.
- ERP'nin ürettiği kapı QR'ı (19 Ara): kod sunucuda üretilir; telefon kamerası
  sayfası kodu, ERP içi okuyucu tam adresi gönderir, ikisi de aynı kapıya düşer;
  günün ilk okutması giriş, sonraki çıkış. Kaldırılan kapının QR'ı reddedilir.
- Gün özeti: tolerans sınırı (08:40 geç değil, 08:41 geç), dünkü çıkışsız gün
  CIKIS_YOK, hafta sonu kaydı MESAI_DISI.
- Görünürlük: kişi kendini, yönetici bağlısını, İK herkesi; başkası 404.
"""

from datetime import UTC, datetime

import pytest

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
    cevap = await _bas(client, "GIRIS", qr_metni="DENGE-KAPI-1")
    assert cevap.status_code == 201, cevap.text
    k = cevap.json()
    assert k["kaynak"] == "QR" and k["kapi"] == "Merkez giriş"
    assert k["ag_etiketi"] == "DIS"  # test istemcisi ofis ağında değil; engellenmez

    ay = (await client.get("/api/pdks/ay?yil=2026&ay=12")).json()
    gun = next(g for g in ay["gunler"] if g["gun"] == "2026-12-14")
    assert gun["ofis_disi_qr"] is True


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
    giris = await _bas(client, "GIRIS", qr_metni=kod)
    assert giris.status_code == 201, giris.text
    assert giris.json()["kaynak"] == "QR" and giris.json()["kapi"] == "Merkez giriş"

    # Akşam ERP içi okuyucu tam adresi okur → çıkış, aynı kapı.
    await _saat(client, _an(14, 18, 5))
    assert (await client.get("/api/pdks/bugun")).json()["sonraki_yon"] == "CIKIS"
    adres = f"https://erp.ornek.test/pdks/okut?k={kod}"
    cikis = await _bas(client, "CIKIS", qr_metni=adres)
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


def test_qr_cozumle():
    from app.services.pdks import qr_cozumle

    assert qr_cozumle(" https://erp.x/pdks/okut?k=ABC123 ") == "ABC123"
    assert qr_cozumle("https://erp.x/pdks/okut?k=ABC&z=1") == "ABC"
    assert qr_cozumle("1744357433951x883469653453832200") == "1744357433951x883469653453832200"
    assert qr_cozumle("https://baska.site/giris?k=ABC") == "https://baska.site/giris?k=ABC"
    assert qr_cozumle("https://erp.x/pdks/okut") == "https://erp.x/pdks/okut"


@pytest.mark.parametrize("dakika,durum,gec", [(40, "TAM", 0), (41, "GEC", 11)])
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
