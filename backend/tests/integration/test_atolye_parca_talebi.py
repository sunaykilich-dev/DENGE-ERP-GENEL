"""Atölye işinde parça talebi + "işi beklet" (2026-12-10, Haberleşme devreye alma).

Gerçek hikâye: genel bekleme ucu atölye işinde kilitli olduğundan (yalnız
atölye ekranı durum değiştirir) parça talebinde "işi beklet" işaretlenince
istek 409 "Bu işin durumu Atölye ekranından değişir" ile düşüyordu. Artık:
talep atölye kaydını PARCA_BEKLIYOR'a atölye makinesiyle alır; bağlı
talepler kapanınca (depo teslimi, iptal, red) kayıt ONARIMDA'ya döner.
"""

import pytest
from atolye_yardimci import detay, duzelt, gec, kabul_et, sef, teshis_et
from servis_yardimci import giris, musteri
from sqlalchemy import select

from app.clock import FakeClock
from app.models import Product, ServiceHold, ServiceOrder, Warehouse
from app.services.teknik_servis import parca as svc

pytestmark = pytest.mark.integration

URL = "/api/teknik-servis/parca"


async def _ortam(client, db, birimli_kullanici_ac):
    await sef(birimli_kullanici_ac)
    depocu = await birimli_kullanici_ac("depo_h", "SERVIS_DEPO", ["HABERLESME"])
    depo = Warehouse(
        code="SRV-HAB", name="Haberleşme Servis Deposu", birim="HABERLESME",
        servis_deposu=True, location_type="BOLGE_DEPO",
    )
    urun = Product(
        code="YP-HOP", name="Hoparlör", type="AKSESUAR", identity_kind="YOK", yedek_parca=True
    )
    db.add_all([depo, urun])
    await db.commit()
    await svc.hareket_yaz(
        db, tur="GIRIS", satirlar=[svc.Satir(urun.id, 5)], user=depocu,
        clock=FakeClock(), warehouse_id=depo.id,
    )
    await db.commit()
    hesap = await musteri(db)
    await giris(client, "atl_sef")
    so_id = (await kabul_et(client, hesap.id))["so_id"]
    await teshis_et(client, db, so_id)
    await gec(client, so_id, "ONARIMDA")
    return so_id, urun


async def _durum(client, db, so_id):
    so = await db.get(ServiceOrder, so_id, populate_existing=True)
    acik = await db.scalar(
        select(ServiceHold).where(
            ServiceHold.service_order_id == so_id, ServiceHold.released_at.is_(None)
        )
    )
    return (await detay(client, so_id))["status"], so.status, acik


async def test_isi_beklet_parca_bekliyor_teslimde_onarima_doner(
    client, db, birimli_kullanici_ac
) -> None:
    so_id, urun = await _ortam(client, db, birimli_kullanici_ac)
    r = await client.post(
        f"{URL}/talepler",
        json={"service_order_id": so_id, "product_id": urun.id, "adet": 1, "isi_beklet": True},
    )
    assert r.status_code == 201, r.text
    talep = r.json()
    assert talep["durum"] == "ACIK"  # şefin kendi talebi tek adım
    kayit, servis, bekleme = await _durum(client, db, so_id)
    assert kayit == "PARCA_BEKLIYOR" and servis == "BEKLEMEDE"
    assert bekleme is not None and bekleme.neden == "MALZEME"

    # İkinci parça aynı beklemeye bağlanır; ilk teslim kaydı çözmez.
    urun2 = Product(code="YP-TUL", name="Hoparlör tülü", type="AKSESUAR",
                    identity_kind="YOK", yedek_parca=True)
    db.add(urun2)
    await db.commit()
    r = await client.post(
        f"{URL}/talepler",
        json={"service_order_id": so_id, "product_id": urun2.id, "adet": 1, "isi_beklet": True},
    )
    assert r.status_code == 201, r.text
    talep2 = r.json()

    await giris(client, "depo_h")
    r = await client.post(f"{URL}/talepler/teslim", json={"talep_id": talep["id"]})
    assert r.status_code == 200, r.text
    await giris(client, "atl_sef")
    kayit, servis, _ = await _durum(client, db, so_id)
    assert kayit == "PARCA_BEKLIYOR" and servis == "BEKLEMEDE"

    # Kalan talep iptal → hiçbir açık talep kalmadı → ONARIMDA, bekleme biter.
    r = await client.post(
        f"{URL}/talepler/iptal", json={"talep_id": talep2["id"], "neden": "Stokta muadil var"}
    )
    assert r.status_code == 200, r.text
    kayit, servis, bekleme = await _durum(client, db, so_id)
    assert kayit == "ONARIMDA" and servis == "ATOLYEDE" and bekleme is None


async def test_beklet_isaretsiz_durum_degismez_ve_yanlis_asamada_409(
    client, db, birimli_kullanici_ac
) -> None:
    so_id, urun = await _ortam(client, db, birimli_kullanici_ac)
    r = await client.post(
        f"{URL}/talepler", json={"service_order_id": so_id, "product_id": urun.id, "adet": 1}
    )
    assert r.status_code == 201, r.text
    kayit, servis, _ = await _durum(client, db, so_id)
    assert kayit == "ONARIMDA" and servis == "ATOLYEDE"
    # Test aşamasındaki cihaz parça beklemeye alınmaz (veri değişmez).
    await client.post(f"{URL}/talepler/iptal", json={"talep_id": r.json()["id"], "neden": "x x"})
    await duzelt(client, so_id, repair_category="PARCA_DEGISIMI", repair_note="Değişti")
    await gec(client, so_id, "TEST_KONTROL")
    r = await client.post(
        f"{URL}/talepler",
        json={"service_order_id": so_id, "product_id": urun.id, "adet": 1, "isi_beklet": True},
    )
    assert r.status_code == 409, r.text
    kayit, _, _ = await _durum(client, db, so_id)
    assert kayit == "TEST_KONTROL"
