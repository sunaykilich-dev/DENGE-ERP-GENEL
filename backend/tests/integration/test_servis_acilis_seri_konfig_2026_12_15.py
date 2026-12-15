"""2026-12-15 sahip istekleri.

1. İş açılışında cihaz satırında seri girilebilir (her birimde). Serisi
   açılışta girilen cihaz için kapanışta seri istenmez; yalnız boş
   bırakılanlar için istenir.
2. Servis işi eklerine telsiz/repeater konfigürasyon dosyası (KONFIGURASYON)
   eklenebilir: üreticiye özel uzantılı ikili dosya ham saklanır ve yalnız
   indirilir; çalıştırılabilir uzantılar reddedilir; diğer türlerde beyaz
   liste değişmez.
"""

import pytest
from servis_yardimci import acilis, giris, musteri

from app.models import ServiceOrder
from app.services.teknik_servis import cihaz_notlari
from app.services.teknik_servis.kancalar import ServisHatasi

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"
CODEPLUG = b"HYT\x00\x01\x02\x00\xffkonfig" + b"\x00" * 64


async def _haberlesme_isi(client, db, birimli_kullanici_ac, **kw) -> dict:
    await birimli_kullanici_ac("hyon", "SERVIS_YONETICI", ["HABERLESME"])
    hesap = await musteri(db, "Haberleşme Müşterisi")
    await giris(client, "hyon")
    govde = {
        "birim": "HABERLESME",
        "konu": "Telsiz bakımı",
        "nitelikler": ["ARIZA"],
        # Ön yüzün cihaz satırından gelen gövde: serisi girilenler seri +
        # cihaz bilgisi, boş bırakılanlar serisiz cihaz.
        "seriler": ["HYT-001", "HYT-002"],
        "cihaz_bilgileri": [
            {
                "seri_no": "HYT-001",
                "marka": "HYTERA",
                "model": "PNC360S",
                "cihaz_tipi": "El telsizi",
            },
            {
                "seri_no": "HYT-002",
                "marka": "HYTERA",
                "model": "PNC360S",
                "cihaz_tipi": "El telsizi",
            },
        ],
        "serisiz_cihazlar": [{"marka": "HYTERA", "model": "PNC360S", "cihaz_tipi": "El telsizi"}],
    }
    govde.update(kw)
    r = await client.post(IS, json=acilis(hesap, **govde))
    assert r.status_code == 201, r.text
    return r.json()


async def test_acilista_girilen_seri_kapanista_istenmez(client, db, birimli_kullanici_ac) -> None:
    so = await _haberlesme_isi(client, db, birimli_kullanici_ac)
    detay = (await client.get(f"{IS}/{so['id']}")).json()
    seriler = detay["seriler"]
    assert len(seriler) == 3
    serili = [s for s in seriler if s["seri_no"]]
    assert sorted(s["seri_no"] for s in serili) == ["HYT-001", "HYT-002"]
    assert all(s["marka"] == "HYTERA" and s["model"] == "PNC360S" for s in serili)
    assert all(not s["seri_bekliyor"] for s in serili)
    bos = [s for s in seriler if s["seri_no"] is None]
    assert len(bos) == 1 and bos[0]["seri_bekliyor"]

    # Yalnız boş bırakılan cihaz kapanışı engeller.
    is_ = await db.get(ServiceOrder, so["id"])
    with pytest.raises(ServisHatasi):
        await cihaz_notlari.kapanista_seri_dogrula(db, is_, "TAMAMLANDI", "sonuc")
    r = await client.patch(f"{IS}/{so['id']}/cihazlar/{bos[0]['id']}", json={"seri_no": "HYT-003"})
    assert r.status_code == 200, r.text
    await db.refresh(is_)
    await cihaz_notlari.kapanista_seri_dogrula(db, is_, "TAMAMLANDI", "sonuc")


async def test_tum_seriler_acilista_girildiyse_kapanis_serbest(
    client, db, birimli_kullanici_ac
) -> None:
    so = await _haberlesme_isi(client, db, birimli_kullanici_ac, serisiz_cihazlar=[])
    is_ = await db.get(ServiceOrder, so["id"])
    await cihaz_notlari.kapanista_seri_dogrula(db, is_, "TAMAMLANDI", "sonuc")


async def _yukle(client, so_id: int, ad: str, icerik: bytes, kind="KONFIGURASYON", mime=None):
    return await client.post(
        f"/api/ekler/service_orders/{so_id}",
        params={"kind": kind},
        files={"file": (ad, icerik, mime or "application/octet-stream")},
    )


async def test_konfigurasyon_dosyasi_eklenir_ve_indirilir(client, db, birimli_kullanici_ac) -> None:
    so = await _haberlesme_isi(client, db, birimli_kullanici_ac)

    r = await _yukle(client, so["id"], "PNC360S_Filyos.rdt", CODEPLUG)
    assert r.status_code == 201, r.text
    ek = r.json()
    assert ek["kind"] == "KONFIGURASYON"
    assert ek["mime_type"] == "application/octet-stream"
    assert ek["file_name"] == "PNC360S_Filyos.rdt"

    # Tarayıcıda açılmaz, özgün adıyla indirilir; içerik bozulmaz.
    r = await client.get(f"/api/ekler/dosya/{ek['id']}")
    assert r.status_code == 200
    assert r.content == CODEPLUG
    assert r.headers["content-disposition"].startswith("attachment")
    assert "PNC360S_Filyos.rdt" in r.headers["content-disposition"]
    assert r.headers.get("x-content-type-options") == "nosniff"

    # Uzantısız dosya da (repeater dökümü) kabul edilir; tarayıcı tipi ne derse desin ham saklanır.
    r = await _yukle(client, so["id"], "repeater_dump", CODEPLUG, mime="text/html")
    assert r.status_code == 201, r.text
    assert r.json()["mime_type"] == "application/octet-stream"

    # Tanınan uzantı kendi tipini ve içerik denetimini korur.
    r = await _yukle(client, so["id"], "kanal_listesi.pdf", b"%PDF-1.4\n" + b"0" * 32)
    assert r.status_code == 201, r.text
    assert r.json()["mime_type"] == "application/pdf"
    r = await _yukle(client, so["id"], "sahte.pdf", CODEPLUG)
    assert r.status_code in (400, 422), r.text


@pytest.mark.parametrize("ad", ["kur.exe", "a.BAT", "b.js", "c.html", "d.svg", "e.ps1"])
async def test_konfigurasyonda_calistirilabilir_reddedilir(
    client, db, birimli_kullanici_ac, ad
) -> None:
    so = await _haberlesme_isi(client, db, birimli_kullanici_ac)
    r = await _yukle(client, so["id"], ad, CODEPLUG)
    assert r.status_code == 422, r.text


async def test_diger_turlerde_ham_dosya_kabul_edilmez(client, db, birimli_kullanici_ac) -> None:
    so = await _haberlesme_isi(client, db, birimli_kullanici_ac)
    for kind in ("DIGER", "SERVIS_FORMU"):
        r = await _yukle(client, so["id"], "PNC360S.rdt", CODEPLUG, kind=kind)
        assert r.status_code == 422, (kind, r.text)
