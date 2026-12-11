"""Atölye "Parça kullan" + depo koordinasyonu (2026-12-11 kullanıcı isteği).

Usta parçayı atölye (servis) deposundan hemen alır ya da depodan ister.
Atölye deposunda yoksa depocu teslimde eksiği ana (stok) depodan getirir:
ana depoda ÇIKIŞ + atölye deposuna GİRİŞ + işe ÇIKIŞ tek işlemde; ana depo
eksiye inmez (409, hiçbir şey yazılmaz).
"""

import pytest
from atolye_yardimci import detay, gec, kabul_et, sef, teshis_et
from servis_yardimci import giris, musteri
from sqlalchemy import func, select

from app.clock import FakeClock
from app.models import Product, StockMovement, Warehouse
from app.services import stock as stok_svc
from app.services.teknik_servis import parca as svc

pytestmark = pytest.mark.integration

URL = "/api/teknik-servis/parca"


async def _ortam(client, db, birimli_kullanici_ac, *, atolyede: int, anada: int):
    await sef(birimli_kullanici_ac)
    depocu = await birimli_kullanici_ac("depo_ana", "SERVIS_DEPO", ["HABERLESME"])
    atolye = Warehouse(
        code="SRV-HAB-A",
        name="Haberleşme Atölye Deposu",
        birim="HABERLESME",
        servis_deposu=True,
        location_type="BOLGE_DEPO",
    )
    ana = Warehouse(code="ANA-01", name="Ana Depo", location_type="MERKEZ_DEPO")
    urun = Product(
        code="YP-SIG",
        name="Şarj sigortası",
        type="AKSESUAR",
        identity_kind="YOK",
        yedek_parca=True,
    )
    db.add_all([atolye, ana, urun])
    await db.commit()
    if atolyede:
        await svc.hareket_yaz(
            db,
            tur="GIRIS",
            satirlar=[svc.Satir(urun.id, atolyede)],
            user=depocu,
            clock=FakeClock(),
            warehouse_id=atolye.id,
        )
    if anada:
        await stok_svc.stok_hareketi(
            db,
            product_id=urun.id,
            qty=anada,
            reason="GIRIS",
            warehouse_id=ana.id,
            user_id=depocu.id,
        )
    await db.commit()
    hesap = await musteri(db)
    await giris(client, "atl_sef")
    so_id = (await kabul_et(client, hesap.id))["so_id"]
    await teshis_et(client, db, so_id)
    await gec(client, so_id, "ONARIMDA")
    return so_id, urun, atolye, ana


async def _bakiye(db, urun_id, depo_id) -> int:
    return int(
        await db.scalar(
            select(func.coalesce(func.sum(StockMovement.qty), 0)).where(
                StockMovement.product_id == urun_id, StockMovement.warehouse_id == depo_id
            )
        )
    )


async def test_parca_stogu_atolye_ve_ana_depoyu_gosterir(client, db, birimli_kullanici_ac):
    so_id, urun, atolye, ana = await _ortam(client, db, birimli_kullanici_ac, atolyede=1, anada=7)
    r = await client.get(f"{URL}/isler/{so_id}/parca-stok", params={"product_id": urun.id})
    assert r.status_code == 200, r.text
    v = r.json()
    assert {(d["id"], d["adet"]) for d in v["atolye_depolari"]} == {(atolye.id, 1)}
    assert (ana.id, 7) in {(d["id"], d["adet"]) for d in v["ana_depolar"]}


async def test_depodan_iste_ana_depodan_getirerek_teslim(client, db, birimli_kullanici_ac):
    so_id, urun, atolye, ana = await _ortam(client, db, birimli_kullanici_ac, atolyede=1, anada=7)
    r = await client.post(
        f"{URL}/talepler",
        json={
            "service_order_id": so_id,
            "product_id": urun.id,
            "adet": 3,
            "depo_id": atolye.id,
            "isi_beklet": True,
        },
    )
    assert r.status_code == 201, r.text
    talep_id = r.json()["id"]
    assert (await detay(client, so_id))["status"] == "PARCA_BEKLIYOR"
    # Talepler ekranı "Onay bekliyor" süzgeci (13 karakter) 422 vermemeli.
    r = await client.get(f"{URL}/talepler", params={"durum": "ONAY_BEKLIYOR"})
    assert r.status_code == 200, r.text

    await giris(client, "depo_ana")
    # Ana depo seçilmezse atölye deposundaki 1 adet yetmez → 409, hiçbir şey yazılmaz.
    r = await client.post(f"{URL}/talepler/teslim", json={"talep_id": talep_id})
    assert r.status_code == 409, r.text
    assert await _bakiye(db, urun.id, ana.id) == 7

    r = await client.post(
        f"{URL}/talepler/teslim", json={"talep_id": talep_id, "ana_depo_id": ana.id}
    )
    assert r.status_code == 200, r.text
    assert r.json()["talep"]["durum"] == "KARSILANDI"
    # Eksik 2 adet ana depodan atölyeye alındı; 3 adet işe çıktı.
    assert await _bakiye(db, urun.id, ana.id) == 5
    assert await _bakiye(db, urun.id, atolye.id) == 0
    net = await db.scalar(
        select(func.sum(StockMovement.qty)).where(StockMovement.service_order_id == so_id)
    )
    assert net == -3

    await giris(client, "atl_sef")
    assert (await detay(client, so_id))["status"] == "ONARIMDA"


async def test_ana_depoda_da_yoksa_409_ve_eksiye_inmez(client, db, birimli_kullanici_ac):
    so_id, urun, atolye, ana = await _ortam(client, db, birimli_kullanici_ac, atolyede=0, anada=1)
    r = await client.post(
        f"{URL}/talepler",
        json={"service_order_id": so_id, "product_id": urun.id, "adet": 2, "depo_id": atolye.id},
    )
    assert r.status_code == 201, r.text
    await giris(client, "depo_ana")
    r = await client.post(
        f"{URL}/talepler/teslim", json={"talep_id": r.json()["id"], "ana_depo_id": ana.id}
    )
    assert r.status_code == 409, r.text
    assert "Ana depoda yetersiz" in r.text
    assert await _bakiye(db, urun.id, ana.id) == 1
    assert await _bakiye(db, urun.id, atolye.id) == 0
