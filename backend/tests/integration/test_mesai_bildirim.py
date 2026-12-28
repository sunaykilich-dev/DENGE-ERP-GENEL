"""Mesaiye geç kalma bildirimi ve savunma süreci (2026-12-28 talimatı).

Bütün kişiler ve numaralar uydurmadır; hiçbir test dışarı mesaj yollamaz
(`whatsapp.istemci` sahte taşıyıcıyla değiştirilir).
"""

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app import worker
from app.models import (
    AuditLog,
    IzinTalebi,
    MesaiMuafiyeti,
    PdksKaydi,
    ResmiTatil,
    SavunmaSureci,
    User,
    UserPermission,
    WhatsappBildirimi,
)
from app.services import settings as ayar_svc
from app.services import whatsapp
from tests.integration.test_personel import _giris

pytestmark = pytest.mark.integration


def _an(gun: int, saat: int, dakika: int = 0) -> datetime:
    """Ocak 2027, Türkiye saati. 11 Ocak pazartesi."""
    return datetime(2027, 1, gun, saat, dakika, tzinfo=UTC) - timedelta(hours=3)


def _kayit(kisi: User, an: datetime, yon: str = "GIRIS") -> PdksKaydi:
    return PdksKaydi(user_id=kisi.id, yon=yon, an=an, kaynak="DUGME", ag_etiketi="BILINMIYOR")


@pytest.fixture
async def ortam(db, client, kullanici_ac):
    ik = await kullanici_ac("ik_uzmani", "IK")
    ayse = await kullanici_ac("ayse", "SATIS")
    baris = await kullanici_ac("baris", "SATIS")
    gm = await kullanici_ac("gm", "SATIS")
    for i, k in enumerate((ik, ayse, baris, gm)):
        k.is_cep = f"0555000000{i}"
    db.add(UserPermission(user_id=gm.id, permission_code="savunma.fesih_onay", allow=True))
    # PDKS'yi kullanmış sayılsınlar; bugünün girişi herkes için ayrıca eklenir.
    db.add_all([_kayit(ayse, _an(4, 8, 30)), _kayit(baris, _an(4, 8, 30))])
    await ayar_svc.set_many(
        db, {"mesai_bildirim_acik": True, "mesai_savunma_acik": True, "whatsapp_acik": True}, None
    )
    await db.commit()
    client.clock.set(_an(5, 7, 0))
    await _tur(db, client)  # takip başlangıcını damgalar
    return {"ik": ik, "ayse": ayse, "baris": baris, "gm": gm}


async def _tur(db, client) -> str:
    not_ = await worker.mesai_bildirimleri(db, client.clock)
    await db.commit()
    return not_


async def _mesajlar(db, kisi: User) -> list[str]:
    return list(
        await db.scalars(
            select(WhatsappBildirimi.sablon)
            .where(WhatsappBildirimi.user_id == kisi.id)
            .order_by(WhatsappBildirimi.id)
        )
    )


async def test_iki_bildirim_ve_tekrar_kosmada_yenilenmez(client, db, ortam):
    db.add(_kayit(ortam["baris"], _an(11, 8, 50)))
    await db.commit()
    client.clock.set(_an(11, 8, 59))
    await _tur(db, client)
    assert await _mesajlar(db, ortam["ayse"]) == []

    client.clock.set(_an(11, 9, 0))
    await _tur(db, client)
    await _tur(db, client)
    assert await _mesajlar(db, ortam["ayse"]) == ["denge_mesai_giris_yok"]
    client.clock.set(_an(11, 9, 31))
    await _tur(db, client)
    await _tur(db, client)
    assert await _mesajlar(db, ortam["ayse"]) == ["denge_mesai_giris_yok"] * 2
    # Tolerans içinde gelen kişiye mesaj yok; sistemi hiç kullanmamış İK'ya da.
    assert await _mesajlar(db, ortam["baris"]) == []
    assert await _mesajlar(db, ortam["ik"]) == []


async def test_gec_giren_tek_mesaj_alir(client, db, ortam):
    db.add(_kayit(ortam["ayse"], _an(11, 8, 58)))
    await db.commit()
    for dakika in (0, 35):
        client.clock.set(_an(11, 9, dakika))
        await _tur(db, client)
    assert await _mesajlar(db, ortam["ayse"]) == ["denge_mesai_gec_giris"]
    satir = await db.scalar(
        select(WhatsappBildirimi).where(WhatsappBildirimi.user_id == ortam["ayse"].id)
    )
    assert "08:58" in satir.metin and "08:45" in satir.metin


async def test_gec_penceresi_kacarsa_mesaj_gitmez(client, db, ortam):
    db.add(_kayit(ortam["baris"], _an(11, 8, 40)))
    await db.commit()
    client.clock.set(_an(11, 14, 0))
    await _tur(db, client)
    assert await _mesajlar(db, ortam["ayse"]) == []


@pytest.mark.parametrize("neden", ["izin", "muaf", "tatil", "hafta_sonu", "kimse_yok"])
async def test_uyari_gitmeyen_durumlar(client, db, ortam, neden):
    gun = 16 if neden == "hafta_sonu" else 11
    if neden != "kimse_yok":
        db.add(_kayit(ortam["baris"], _an(gun, 8, 40)))
    if neden == "izin":
        db.add(
            IzinTalebi(
                personel_id=ortam["ayse"].id, tur="YILLIK", baslangic=date(2027, 1, 11),
                bitis=date(2027, 1, 12), durum="ONAYLANDI", gun_sayisi=2,
                vekil_id=ortam["baris"].id, izin_ili="Ankara", iletisim_tel="05550000009",
            )
        )  # fmt: skip
    elif neden == "muaf":
        db.add(MesaiMuafiyeti(user_id=ortam["ayse"].id, neden="Vardiyalı"))
    elif neden == "tatil":
        db.add(ResmiTatil(gun=date(2027, 1, 11), ad="Deneme tatili"))
    await db.commit()
    client.clock.set(_an(gun, 9, 5))
    await _tur(db, client)
    assert await _mesajlar(db, ortam["ayse"]) == []


async def test_kapaliyken_hicbir_sey_yazilmaz(client, db, ortam):
    await ayar_svc.set_many(db, {"mesai_bildirim_acik": False}, None)
    db.add(_kayit(ortam["baris"], _an(11, 8, 40)))
    await db.commit()
    client.clock.set(_an(11, 9, 5))
    assert "kapalı" in await _tur(db, client)
    assert (await db.scalars(select(WhatsappBildirimi))).all() == []


# ---------------------------------------------------------------- savunma


async def _uc_gec(client, db, ortam) -> SavunmaSureci:
    db.add_all([_kayit(ortam["ayse"], _an(g, 9, 10)) for g in (11, 12, 13)])
    await db.commit()
    client.clock.set(_an(13, 9, 15))
    await _tur(db, client)
    return (await db.scalars(select(SavunmaSureci))).one()


async def _gir(client, kim: str) -> None:
    await client.post("/api/auth/logout")
    await _giris(client, kim)


def _yol(s: SavunmaSureci, islem: str) -> str:
    return f"/api/mesai-bildirim/savunma/{s.id}/{islem}"


async def _bildirimi_ulastir(db) -> None:
    b = await db.scalar(
        select(WhatsappBildirimi).where(WhatsappBildirimi.sablon == "denge_savunma_talebi")
    )
    b.durum = "GONDERILDI"
    await db.commit()


async def test_esik_dolunca_tek_savunma_istenir(client, db, ortam):
    s = await _uc_gec(client, db, ortam)
    assert s.user_id == ortam["ayse"].id and s.donem == "2027-01" and len(s.gec_gunler) == 3
    assert s.son_tarih == date(2027, 1, 15)  # 2 çalışma günü
    assert ortam["ayse"].full_name in s.talep_metni and "15.01.2027" in s.talep_metni
    assert "{" not in s.talep_metni
    db.add(_kayit(ortam["ayse"], _an(14, 9, 20)))
    await db.commit()
    client.clock.set(_an(14, 9, 25))
    await _tur(db, client)
    assert len((await db.scalars(select(SavunmaSureci))).all()) == 1
    assert (await _mesajlar(db, ortam["ayse"])).count("denge_savunma_talebi") == 1


async def test_takip_acilmadan_onceki_gecikme_sayilmaz(client, db, ortam):
    db.add_all([_kayit(ortam["ayse"], _an(4, 9, 30)), _kayit(ortam["baris"], _an(11, 8, 40))])
    db.add_all([_kayit(ortam["ayse"], _an(g, 9, 10)) for g in (11, 12)])
    await db.commit()
    client.clock.set(_an(12, 9, 15))
    await _tur(db, client)
    assert (await db.scalars(select(SavunmaSureci))).all() == []


async def test_personel_savunma_yazar(client, db, ortam):
    s = await _uc_gec(client, db, ortam)
    await _gir(client, "baris")
    assert (await client.get("/api/mesai-bildirim/savunma")).json() == []
    assert (
        await client.post(_yol(s, "yanit"), json={"version": 1, "metin": "x" * 20})
    ).status_code == 404

    await _gir(client, "ayse")
    [satir] = (await client.get("/api/mesai-bildirim/savunma")).json()
    assert satir["kendi"] and "ik_notu" not in satir and "ulasti" not in satir
    uyarilar = (await client.get("/api/raporlar/uyarilar")).text
    assert "savunma.bekleyen" in uyarilar
    kisa = await client.post(_yol(s, "yanit"), json={"version": satir["version"], "metin": "kısa"})
    assert kisa.status_code == 400
    tamam = await client.post(
        _yol(s, "yanit"),
        json={"version": satir["version"], "metin": "Servis arızalandı, özür dilerim."},
    )
    assert tamam.status_code == 200, tamam.text
    assert tamam.json()["durum"] == "VERILDI"
    # İkinci yazım ve eski sürüm reddedilir.
    yeniden = await client.post(
        _yol(s, "yanit"), json={"version": satir["version"], "metin": "Başka bir savunma metni"}
    )
    assert yeniden.status_code == 409
    # Savunma metni denetim izine düşmez.
    kayitlar = await db.scalars(select(AuditLog).where(AuditLog.entity == "savunma_sureci"))
    assert all("arızalandı" not in json.dumps(k.new_value or {}) for k in kayitlar)


async def test_sure_dolunca_imtina_yalniz_haber_ulastiysa(client, db, ortam):
    s = await _uc_gec(client, db, ortam)
    client.clock.set(_an(18, 10, 0))
    await _tur(db, client)
    await db.refresh(s)
    assert s.durum == "BEKLIYOR"  # mesaj gitmedi, yazı açılmadı
    await _bildirimi_ulastir(db)
    client.clock.set(_an(18, 2, 0))
    await _tur(db, client)
    await db.refresh(s)
    assert s.durum == "BEKLIYOR"  # gece yazı gitmez
    client.clock.set(_an(18, 10, 5))
    await _tur(db, client)
    await db.refresh(s)
    assert s.durum == "IMTINA" and "imtina" in s.imtina_metni
    assert "denge_savunma_imtina" in await _mesajlar(db, ortam["ayse"])


async def test_izin_sureyi_uzatir(client, db, ortam):
    s = await _uc_gec(client, db, ortam)
    await _bildirimi_ulastir(db)
    db.add(
        IzinTalebi(
            personel_id=ortam["ayse"].id, tur="YILLIK", baslangic=date(2027, 1, 14),
            bitis=date(2027, 1, 15), durum="ONAYLANDI", gun_sayisi=2,
                vekil_id=ortam["baris"].id, izin_ili="Ankara", iletisim_tel="05550000009",
        )
    )  # fmt: skip
    await db.commit()
    client.clock.set(_an(18, 10, 0))
    await _tur(db, client)
    await db.refresh(s)
    assert s.durum == "BEKLIYOR" and s.son_tarih == date(2027, 1, 19)


async def test_teblig_olmadan_genel_mudure_gitmez_ve_onay_kimseyi_cikarmaz(client, db, ortam):
    s = await _uc_gec(client, db, ortam)
    await _bildirimi_ulastir(db)
    client.clock.set(_an(18, 10, 0))
    await _tur(db, client)
    await _gir(client, "gm")
    assert (await client.get("/api/mesai-bildirim/savunma")).json() == []  # henüz sırası değil

    await _gir(client, "ik_uzmani")
    [d] = (await client.get("/api/mesai-bildirim/savunma")).json()
    govde = {"version": d["version"], "notu": "Tekrarlayan geç kalma"}
    red = await client.post(_yol(s, "gm-gonder"), json=govde)
    assert red.status_code == 409 and "tebliğ" in red.json()["detail"]
    d = (
        await client.post(_yol(s, "teblig"), json={"version": d["version"], "tarih": "2027-01-14"})
    ).json()
    d = (await client.post(_yol(s, "gm-gonder"), json=govde | {"version": d["version"]})).json()
    assert d["durum"] == "GM_ONAYINDA"
    karar = {"version": d["version"], "onay": True}
    assert (await client.post(_yol(s, "gm-karar"), json=karar)).status_code == 403

    await _gir(client, "gm")
    assert len((await client.get("/api/mesai-bildirim/savunma")).json()) == 1
    ret = await client.post(_yol(s, "gm-karar"), json=karar | {"onay": False})
    assert ret.status_code == 400  # gerekçesiz ret olmaz
    onay = await client.post(_yol(s, "gm-karar"), json=karar)
    assert onay.status_code == 200 and onay.json()["durum"] == "FESIH_ONAYLANDI"
    await db.refresh(ortam["ayse"])
    assert ortam["ayse"].is_active and ortam["ayse"].ayrilis_tarihi is None


async def test_ik_kendi_dosyasini_yonetemez(client, db, ortam):
    db.add_all([_kayit(ortam["ik"], _an(g, 9, 10)) for g in (11, 12, 13)])
    await db.commit()
    client.clock.set(_an(13, 9, 15))
    await _tur(db, client)
    s = (await db.scalars(select(SavunmaSureci))).one()
    await _gir(client, "ik_uzmani")
    cevap = await client.post(_yol(s, "kapat"), json={"version": 1, "notu": "Mazeret kabul"})
    assert cevap.status_code == 403
    muaf = await client.post(
        "/api/mesai-bildirim/muafiyetler", json={"user_id": ortam["ik"].id, "neden": "Yönetici"}
    )
    assert muaf.status_code == 403


async def test_ik_islemleri_ve_yazi(client, db, ortam):
    s = await _uc_gec(client, db, ortam)
    await _bildirimi_ulastir(db)
    client.clock.set(_an(18, 10, 0))
    await _tur(db, client)
    await _gir(client, "ik_uzmani")
    [d] = (await client.get("/api/mesai-bildirim/savunma")).json()
    for tur in ("talep", "imtina"):
        yazi = await client.get(_yol(s, f"yazi?tur={tur}"))
        assert yazi.status_code == 200 and "Tebellüğ eden" in yazi.text
    d = (await client.post(_yol(s, "sure-uzat"), json={"version": d["version"], "gun": 2})).json()
    assert d["durum"] == "BEKLIYOR" and d["son_tarih"] == "2027-01-20"
    # Kâğıtla gelen savunmayı İK işler, sonra dosyayı kapatır.
    d = (
        await client.post(
            _yol(s, "yanit"), json={"version": d["version"], "metin": "Kâğıt savunma: hastalık"}
        )
    ).json()
    assert d["durum"] == "VERILDI"
    d = (
        await client.post(_yol(s, "kapat"), json={"version": d["version"], "notu": "Mazeret kabul"})
    ).json()
    assert d["durum"] == "KAPATILDI"


async def test_ayar_tatil_muafiyet_uclari(client, db, ortam):
    await _gir(client, "baris")
    for yol in ("ay", "ayarlar", "tatiller", "muafiyetler", "mesajlar", "sablonlar"):
        assert (await client.get(f"/api/mesai-bildirim/{yol}")).status_code == 403
    await _gir(client, "ik_uzmani")
    assert (await client.get("/api/mesai-bildirim/sablonlar")).status_code == 403
    uc = "/api/mesai-bildirim/ayarlar"
    assert (await client.patch(uc, json={"whatsapp_erisim_anahtari": "x"})).status_code == 400
    ters = await client.patch(uc, json={"mesai_bildirim_saat_2": "08:50"})
    assert ters.status_code == 400
    tamam = await client.patch(uc, json={"mesai_bildirim_saat_1": "09:05"})
    assert tamam.status_code == 200 and tamam.json()["degerler"]["mesai_bildirim_saat_1"] == "09:05"
    assert "whatsapp_erisim_anahtari" not in tamam.text

    t = {"gun": "2027-03-09", "ad": "Ramazan Bayramı 1. gün"}
    t_id = (await client.post("/api/mesai-bildirim/tatiller", json=t)).json()["id"]
    assert (await client.post("/api/mesai-bildirim/tatiller", json=t)).status_code == 409
    assert (await client.delete(f"/api/mesai-bildirim/tatiller/{t_id}")).status_code == 204
    m = {"user_id": ortam["ayse"].id, "neden": "Vardiyalı"}
    m_id = (await client.post("/api/mesai-bildirim/muafiyetler", json=m)).json()["id"]
    assert (await client.post("/api/mesai-bildirim/muafiyetler", json=m)).status_code == 409
    assert (await client.delete(f"/api/mesai-bildirim/muafiyetler/{m_id}")).status_code == 204
    ozet = (await client.get("/api/mesai-bildirim/ay?yil=2027&ay=1")).json()
    assert ozet["takip_edilen"] == 2
    assert {k["id"] for k in ozet["pdks_kullanmayan"]} >= {ortam["ik"].id}


# ---------------------------------------------------------------- WhatsApp kutusu


async def _kutuya(db, client, kisi: User, anahtar: str = "A") -> WhatsappBildirimi:
    await whatsapp.ekle(
        db, kisi, modul="TEST", sablon="denge_deneme", parametreler=["Ad\n Soyad"],
        anahtar=anahtar, an=client.clock.now(), gecerlilik=timedelta(hours=1),
    )  # fmt: skip
    await db.commit()
    return await db.scalar(select(WhatsappBildirimi).where(WhatsappBildirimi.anahtar == anahtar))


def _sahte(monkeypatch, isle):
    istekler: list[httpx.Request] = []

    def _isle(istek: httpx.Request) -> httpx.Response:
        istekler.append(istek)
        return isle(istek)

    monkeypatch.setattr(
        whatsapp, "istemci", lambda: httpx.AsyncClient(transport=httpx.MockTransport(_isle))
    )
    return istekler


async def _bagla(db) -> None:
    await ayar_svc.set_many(
        db,
        {"whatsapp_telefon_kimligi": "123456", "whatsapp_erisim_anahtari": "deneme-anahtar"},
        None,
    )
    await db.commit()


async def test_gonderim_istegi_ve_tek_sefer(client, db, ortam, monkeypatch):
    istekler = _sahte(
        monkeypatch, lambda i: httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})
    )
    b = await _kutuya(db, client, ortam["ayse"])
    assert "girilmemiş" in await whatsapp.gonderim_gorevi(db, client.clock)
    assert istekler == []
    await _bagla(db)
    await whatsapp.gonderim_gorevi(db, client.clock)
    await whatsapp.gonderim_gorevi(db, client.clock)
    [istek] = istekler
    assert str(istek.url) == "https://graph.facebook.com/v24.0/123456/messages"
    assert istek.headers["authorization"] == "Bearer deneme-anahtar"
    govde = json.loads(istek.content)
    assert govde["to"] == "905550000001" and govde["template"]["name"] == "denge_deneme"
    assert govde["template"]["components"][0]["parameters"] == [
        {"type": "text", "text": "Ad Soyad"}
    ]
    await db.refresh(b)
    assert b.durum == "GONDERILDI" and b.saglayici_no == "wamid.1"


async def test_gonderim_hatalari(client, db, ortam, monkeypatch):
    await _bagla(db)

    def _koptu(istek):
        raise httpx.ConnectError("yok")

    _sahte(monkeypatch, _koptu)
    b = await _kutuya(db, client, ortam["ayse"])
    await whatsapp.gonderim_gorevi(db, client.clock)
    await db.refresh(b)
    assert b.durum == "BEKLIYOR" and b.sonraki_deneme_at is not None  # bağlanamadı: güvenle yeniden

    def _yanitsiz(istek):
        raise httpx.ReadTimeout("yok")

    istekler = _sahte(monkeypatch, _yanitsiz)
    client.clock.advance(minutes=2)
    await whatsapp.gonderim_gorevi(db, client.clock)
    client.clock.advance(minutes=20)
    await whatsapp.gonderim_gorevi(db, client.clock)
    await db.refresh(b)
    assert b.durum == "HATA" and len(istekler) == 1  # gitmiş olabilir: ikinci kez yollanmaz

    _sahte(
        monkeypatch,
        lambda i: httpx.Response(400, json={"error": {"code": 131026, "message": "905550000001"}}),
    )
    c = await _kutuya(db, client, ortam["ayse"], "B")
    await whatsapp.gonderim_gorevi(db, client.clock)
    await db.refresh(c)
    assert c.durum == "HATA" and "131026" in c.hata and "90555" not in c.hata


async def test_kapali_numarasiz_ve_suresi_gecen_gitmez(client, db, ortam, monkeypatch):
    await _bagla(db)
    istekler = _sahte(monkeypatch, lambda i: httpx.Response(200, json={}))
    ortam["baris"].is_cep = None
    await db.commit()
    assert (await _kutuya(db, client, ortam["baris"], "N")).durum == "NUMARA_YOK"
    eski = await _kutuya(db, client, ortam["ayse"], "E")
    client.clock.advance(hours=2)
    await whatsapp.gonderim_gorevi(db, client.clock)
    await db.refresh(eski)
    assert eski.durum == "SURESI_GECTI"

    sirada = await _kutuya(db, client, ortam["ayse"], "S")
    await ayar_svc.set_many(db, {"whatsapp_acik": False}, None)
    await db.commit()
    kapali = await _kutuya(db, client, ortam["ayse"], "K")
    assert kapali.durum == "DENEME"
    await whatsapp.gonderim_gorevi(db, client.clock)
    await ayar_svc.set_many(db, {"whatsapp_acik": True}, None)
    await db.commit()
    await whatsapp.gonderim_gorevi(db, client.clock)
    await db.refresh(sirada)
    assert sirada.durum == "DENEME" and istekler == []  # açılınca eskiler toplu gitmez
