"""Servis işi çalışma yeri: saha / atölye-laboratuvar (2026-12-15 kullanıcı kararı).

Servis İşleri ve Planlama iki tarafa ayrılır. Atölye kabul işi her zaman
atölyede; frekans ayarlama varsayılan olarak laboratuvarda; öteki işler sahada
başlar ve ekrandan laboratuvara alınabilir. Liste süzgeci `alan` şu an
atölyede duran saha işini (ATOLYEDE) de atölye tarafında sayar; iki taraf
birlikte her işi tam bir kez kapsar.
"""

import pytest
from servis_yardimci import acilis, giris, musteri

pytestmark = pytest.mark.integration

URL = "/api/teknik-servis/isler"


async def _idler(client, **params) -> set[int]:
    r = await client.get(URL, params={"kapali_dahil": True, **params})
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()}


async def test_alan_suzgeci_iki_tarafi_tam_kapsar(
    client, birimli_kullanici_ac, servis_isi_ac
) -> None:
    await birimli_kullanici_ac("sef_cy1", "SERVIS_SEF", ["GUVENLIK"])
    saha = await servis_isi_ac()
    atolye_kabul = await servis_isi_ac(tur="ATOLYE")
    lab = await servis_isi_ac(calisma_yeri="ATOLYE")
    atolyeye_alinan = await servis_isi_ac(durum="ATOLYEDE")
    await giris(client, "sef_cy1")

    assert atolye_kabul.calisma_yeri == "ATOLYE"  # türden varsayılan
    assert saha.calisma_yeri == "SAHA"
    atolye_tarafi = await _idler(client, alan="ATOLYE")
    saha_tarafi = await _idler(client, alan="SAHA")
    assert atolye_tarafi == {atolye_kabul.id, lab.id, atolyeye_alinan.id}
    assert saha_tarafi == {saha.id}
    assert atolye_tarafi | saha_tarafi == await _idler(client)

    r = await client.get(URL, params={"alan": "UZAY"})
    assert r.status_code == 400
    r = await client.get(URL, params={"alan": "SAHA"})
    assert all(x["calisma_yeri"] == "SAHA" for x in r.json())


async def test_acilista_varsayilan_ve_secim(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("op_cy2", "SERVIS_OPERASYON", ["GUVENLIK", "HABERLESME"])
    hesap = await musteri(db)
    await giris(client, "op_cy2")

    r = await client.post(URL, json=acilis(hesap))
    assert r.status_code == 201, r.text
    assert r.json()["calisma_yeri"] == "SAHA"

    r = await client.post(URL, json=acilis(hesap, calisma_yeri="ATOLYE"))
    assert r.status_code == 201, r.text
    assert r.json()["calisma_yeri"] == "ATOLYE"

    frekans = acilis(hesap, birim="HABERLESME", tur="FREKANS_AYARLAMA", nitelikler=["DIGER"])
    r = await client.post(URL, json=frekans)
    assert r.status_code == 201, r.text
    assert r.json()["calisma_yeri"] == "ATOLYE"

    r = await client.post(URL, json=acilis(hesap, calisma_yeri="AY"))
    assert r.status_code == 400


async def test_duzeltme(client, birimli_kullanici_ac, servis_isi_ac) -> None:
    await birimli_kullanici_ac("sef_cy3", "SERVIS_SEF", ["GUVENLIK"])
    so = await servis_isi_ac()
    kabul = await servis_isi_ac(tur="ATOLYE")
    await giris(client, "sef_cy3")

    r = await client.patch(f"{URL}/{so.id}", json={"version": so.version, "calisma_yeri": "ATOLYE"})
    assert r.status_code == 200, r.text
    assert r.json()["calisma_yeri"] == "ATOLYE"

    r = await client.patch(
        f"{URL}/{kabul.id}", json={"version": kabul.version, "calisma_yeri": "SAHA"}
    )
    assert r.status_code == 409
    assert "saha" in r.json()["detail"]
