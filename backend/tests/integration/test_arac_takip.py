"""Araç kullanım kuralları uçtan uca (uydurma plaka ve kişiler)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app import worker
from app.models import AracIhlali, AracKullanimKaydi, WhatsappBildirimi
from app.models.servis_planlama import ServiceVehicle
from app.models.vehicle import plaka_anahtari
from app.services import settings as ayar_svc
from tests.integration.test_personel import _giris

pytestmark = pytest.mark.integration

ANAHTAR = "deneme-arac-anahtari"


def _an(gun: int, saat: int, dakika: int = 0) -> datetime:
    """Ocak 2027, Türkiye saati. 11 Ocak pazartesi."""
    return datetime(2027, 1, gun, saat, dakika, tzinfo=UTC) - timedelta(hours=3)


@pytest.fixture
async def ortam(db, client, kullanici_ac):
    ik = await kullanici_ac("ik_uzmani", "IK")
    mudur = await kullanici_ac("mudur", "SATIS")
    sofor = await kullanici_ac("sofor", "SATIS")
    yabanci = await kullanici_ac("yabanci", "SATIS")
    for i, k in enumerate((ik, mudur, sofor, yabanci)):
        k.is_cep = f"0555000001{i}"
    sofor.yonetici_id = mudur.id
    arac = ServiceVehicle(
        plate="34 TST 001", plate_key=plaka_anahtari("34 TST 001"), assigned_user_id=sofor.id
    )
    db.add(arac)
    await ayar_svc.set_many(
        db,
        {
            "arac_bildirim_acik": True,
            "arac_takip_anahtari": ANAHTAR,
            "whatsapp_acik": True,
            "arac_izinli_iller": ["İstanbul"],
        },
        None,
    )
    await db.commit()
    return {"ik": ik, "mudur": mudur, "sofor": sofor, "yabanci": yabanci, "arac": arac}


async def _veri(client, *kayitlar, anahtar: str | None = ANAHTAR):
    return await client.post(
        "/api/arac-takip/veri",
        json={"kayitlar": [{"plaka": "34TST001", "kontak": True} | k for k in kayitlar]},
        headers={"X-Arac-Anahtari": anahtar} if anahtar else {},
    )


def _k(an: datetime, **ek):
    return {"zaman": an.isoformat()} | ek


async def _turler(db) -> list[str]:
    return sorted(await db.scalars(select(AracIhlali.tur)))


async def test_anahtar_ve_kapali_durum(client, db, ortam):
    client.clock.set(_an(11, 20))
    for anahtar in (None, "", "yanlis"):
        assert (await _veri(client, _k(_an(11, 20)), anahtar=anahtar)).status_code == 401
    await ayar_svc.set_many(db, {"arac_bildirim_acik": False}, None)
    await db.commit()
    assert (await _veri(client, _k(_an(11, 20)))).status_code == 409
    assert (await db.scalars(select(AracKullanimKaydi))).all() == []
    # Anahtar tanımlanmamışken boş anahtar da geçmez.
    await ayar_svc.set_many(db, {"arac_bildirim_acik": True, "arac_takip_anahtari": ""}, None)
    await db.commit()
    assert (await _veri(client, _k(_an(11, 20)), anahtar="")).status_code == 401


async def test_mesai_sonrasi_kullaniciya_ve_yoneticiye_tek_mesaj(client, db, ortam):
    client.clock.set(_an(11, 19, 10))
    ilk = await _veri(client, _k(_an(11, 18, 50)), _k(_an(11, 19, 5)))
    assert ilk.status_code == 202, ilk.text
    assert ilk.json()["alinan"] == 2 and ilk.json()["yeni_ihlal"] == 1
    tekrar = await _veri(client, _k(_an(11, 19, 5)), _k(_an(11, 19, 9)))
    assert tekrar.json()["tekrar"] == 1 and tekrar.json()["yeni_ihlal"] == 0
    mesajlar = (await db.scalars(select(WhatsappBildirimi).order_by(WhatsappBildirimi.id))).all()
    assert [m.user_id for m in mesajlar] == [ortam["sofor"].id, ortam["mudur"].id]
    assert "19:05" in mesajlar[0].metin and ortam["sofor"].full_name in mesajlar[1].metin


async def test_ek_yonetici_ve_ortak_arac(client, db, ortam):
    ortam["arac"].assigned_user_id = None
    await ayar_svc.set_many(db, {"arac_bildirim_yonetici_idleri": [ortam["ik"].id]}, None)
    await db.commit()
    client.clock.set(_an(17, 11))
    await _veri(client, _k(_an(17, 11)))
    assert await _turler(db) == ["HAFTA_SONU"]
    [m] = (await db.scalars(select(WhatsappBildirimi))).all()
    assert m.user_id == ortam["ik"].id and "ortak araç" in m.metin


async def test_eski_veri_ihlal_yazar_mesaj_atmaz(client, db, ortam):
    client.clock.set(_an(12, 9))
    await _veri(client, _k(_an(11, 23, 30)))
    assert await _turler(db) == ["GECE"]
    assert (await db.scalars(select(WhatsappBildirimi))).all() == []


async def test_kontak_kapali_ve_gecersiz_kayitlar(client, db, ortam):
    client.clock.set(_an(11, 20))
    cevap = await _veri(
        client,
        _k(_an(11, 19, 30), kontak=False),
        _k(_an(11, 21)),  # gelecekte
        _k(_an(11, 19, 40), plaka="99 YOK 99"),
    )
    assert cevap.json() == {
        "alinan": 1, "tekrar": 0, "zaman_disi": 1,
        "bilinmeyen_plakalar": ["99 YOK 99"], "yeni_ihlal": 0,
    }  # fmt: skip
    assert (await _veri(client, _k(_an(11, 19), enlem=41.0))).status_code == 422


async def test_sehir_disi_ve_km_onceden_bildirilirse_sayilmaz(client, db, ortam):
    client.clock.set(_an(11, 9))
    await _giris(client, "sofor")
    govde = {
        "arac_id": ortam["arac"].id, "baslangic": "2027-01-12", "bitis": "2027-01-12",
        "yer": "Bursa", "neden": "Müşteri ziyareti",
    }  # fmt: skip
    assert (await client.post("/api/arac-takip/cikislar", json=govde)).status_code == 201
    dun = govde | {"baslangic": "2027-01-08", "bitis": "2027-01-08"}
    assert (await client.post("/api/arac-takip/cikislar", json=dun)).status_code == 400
    [m] = (await db.scalars(select(WhatsappBildirimi))).all()
    assert m.user_id == ortam["mudur"].id and "Bursa" in m.metin

    for gun in (11, 12):  # 11'i habersiz, 12'si haberli
        client.clock.set(_an(gun, 15))
        await _veri(
            client,
            _k(_an(gun, 10), km_sayaci=1000 + gun * 100, il="İstanbul"),
            _k(_an(gun, 12), km_sayaci=1080 + gun * 100, il="Bursa"),
        )
    ihlaller = (await db.scalars(select(AracIhlali).order_by(AracIhlali.tur))).all()
    assert [(i.tur, i.gun.day) for i in ihlaller] == [("GUNLUK_KM", 11), ("SEHIR_DISI", 11)]
    assert "80 km" in ihlaller[0].ayrinti and "Bursa" in ihlaller[1].ayrinti
    # Haber verilmiş olsa da saat kuralı işler.
    client.clock.set(_an(12, 20))
    await _veri(client, _k(_an(12, 20), il="Bursa"))
    assert "MESAI_SONRASI" in await _turler(db)


async def test_gorunurluk(client, db, ortam):
    client.clock.set(_an(11, 20))
    await _veri(client, _k(_an(11, 20)))
    yol = "/api/arac-takip/ihlaller?ilk=2027-01-01&son=2027-01-31"
    for kim, adet in (("sofor", 1), ("mudur", 1), ("ik_uzmani", 1), ("yabanci", 0)):
        await client.post("/api/auth/logout")
        await _giris(client, kim)
        assert len((await client.get(yol)).json()) == adet, kim
        assert len((await client.get("/api/arac-takip/araclar")).json()) == adet, kim
        beklenen = 200 if kim == "ik_uzmani" else 403
        assert (await client.get("/api/arac-takip/ayarlar")).status_code == beklenen
        assert (await client.post("/api/arac-takip/anahtar")).status_code == beklenen
    baska = await client.post(
        "/api/arac-takip/cikislar",
        json={"arac_id": ortam["arac"].id, "baslangic": "2027-01-12", "bitis": "2027-01-12",
              "yer": "Bursa", "neden": "Deneme"},
    )  # fmt: skip
    assert baska.status_code == 404


async def test_anahtar_uretimi_gizli_kalir(client, db, ortam):
    await _giris(client, "ik_uzmani")
    yeni = (await client.post("/api/arac-takip/anahtar")).json()["anahtar"]
    client.clock.set(_an(11, 12))
    await _giris(client, "ik_uzmani")
    ayarlar = await client.get("/api/arac-takip/ayarlar")
    assert ayarlar.json()["anahtar_var"] and yeni not in ayarlar.text
    assert (await _veri(client, _k(_an(11, 12)))).status_code == 401
    assert (await _veri(client, _k(_an(11, 12)), anahtar=yeni)).status_code == 202


async def test_ham_veri_suresi_dolunca_silinir(client, db, ortam):
    client.clock.set(_an(11, 20))
    await _veri(client, _k(_an(11, 20)))
    client.clock.advance(days=31)
    await worker.bildirim_temizligi(db, client.clock)
    await db.commit()
    assert (await db.scalars(select(AracKullanimKaydi))).all() == []
    assert await _turler(db) == ["MESAI_SONRASI"]
