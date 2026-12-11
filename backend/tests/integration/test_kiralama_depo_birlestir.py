"""Aynı birimin iki kiralama deposunu birleştirme (2026-12-11, KIR-HAB / KRL-HAB).

Defter ekleme-yalnız: stok TRANSFER hareketiyle taşınır, geçmiş hareketler
değişmez; sevk bekleyen tahsis hedef depoya çevrilir; kaynak pasife alınır.
"""

import pytest
from kiralama_ortak import (
    URL,
    bakiye,
    depo_ac,
    hareket_sayisi,
    istemci,
    kalem_id,
    kiralama_ac,
    kiralik_urun_ac,
    musteri_ac,
    planla,
    seri_idleri,
    stok_gir,
    tahsis,
)
from sqlalchemy import select

from app.models import RentalAllocation, RentalAsset, Warehouse

pytestmark = pytest.mark.integration


@pytest.fixture
async def ist(client, kullanici_ac):
    await kullanici_ac("brl_yon", "SERVIS_YONETICI")
    i = await istemci("brl_yon")
    yield i
    await i.aclose()


async def test_depo_birlestir_stok_ve_tahsis_tasinir(ist, db) -> None:
    hedef = await depo_ac(db, "KIR-GUV", birim="GUVENLIK")
    kaynak = await depo_ac(db, "KRL-GUV", birim="GUVENLIK")
    toplu = await kiralik_urun_ac(db, "BR-PIL", seri=False)
    seri = await kiralik_urun_ac(db, "BR-TELSIZ", seri=True)
    await stok_gir(ist, toplu, kaynak, adet=10)
    await stok_gir(ist, toplu, kaynak, adet=2, durum="KONTROLDE")
    await stok_gir(ist, toplu, hedef, adet=4)
    await stok_gir(ist, seri, kaynak, seriler=["S-1", "S-2"])
    k = await kiralama_ac(ist, await musteri_ac(db), [(toplu, 3)])
    await planla(ist, k)
    await tahsis(ist, k, [{"kalem_id": kalem_id(k, toplu), "depo_id": kaynak.id, "adet": 3}])
    transfer_once = await hareket_sayisi(db, "TRANSFER")

    r = await ist.post(
        f"{URL}/depolar/birlestir",
        json={"kaynak_depo_id": kaynak.id, "hedef_depo_id": hedef.id, "gerekce": "Mükerrer depo"},
    )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "kaynak": "KRL-GUV",
        "hedef": "KIR-GUV",
        "seri_adet": 2,
        "toplu_adet": 12,
        "tasinan_tahsis": 1,
    }
    assert await bakiye(db, toplu, kaynak, "HAZIR") == 0
    assert await bakiye(db, toplu, kaynak, "KONTROLDE") == 0
    assert await bakiye(db, toplu, hedef, "HAZIR") == 14
    assert await bakiye(db, toplu, hedef, "KONTROLDE") == 2
    cihaz_depolari = set(
        (
            await db.scalars(
                select(RentalAsset.warehouse_id).where(
                    RentalAsset.id.in_(await seri_idleri(db, seri))
                )
            )
        ).all()
    )
    assert cihaz_depolari == {hedef.id}
    t = await db.scalar(select(RentalAllocation).where(RentalAllocation.rental_id == k["id"]))
    assert t.from_warehouse_id == hedef.id
    assert await hareket_sayisi(db, "TRANSFER") == transfer_once + 4  # 2 seri + 2 toplu durum
    k_depo = await db.get(Warehouse, kaynak.id, populate_existing=True)
    assert k_depo.is_active is False
    kodlar = {d["code"] for d in (await ist.get(f"{URL}/depolar")).json()}
    assert kodlar == {"KIR-GUV"}
    # Pasif depo ikinci kez birleştirilemez.
    r = await ist.post(
        f"{URL}/depolar/birlestir",
        json={"kaynak_depo_id": kaynak.id, "hedef_depo_id": hedef.id, "gerekce": "Tekrar"},
    )
    assert r.status_code == 400


async def test_farkli_birim_ve_yetkisiz_kullanici_reddedilir(ist, db, kullanici_ac) -> None:
    guv = await depo_ac(db, "KIR-G2", birim="GUVENLIK")
    hab = await depo_ac(db, "KIR-H2", birim="HABERLESME")
    r = await ist.post(
        f"{URL}/depolar/birlestir",
        json={"kaynak_depo_id": guv.id, "hedef_depo_id": hab.id, "gerekce": "x"},
    )
    assert r.status_code == 400
    r = await ist.post(
        f"{URL}/depolar/birlestir",
        json={"kaynak_depo_id": guv.id, "hedef_depo_id": guv.id, "gerekce": "x"},
    )
    assert r.status_code == 400
    await kullanici_ac("brl_tek", "KIRALAMA_DEPO")
    tek = await istemci("brl_tek")
    try:
        r = await tek.post(
            f"{URL}/depolar/birlestir",
            json={"kaynak_depo_id": guv.id, "hedef_depo_id": hab.id, "gerekce": "x"},
        )
        assert r.status_code == 403
    finally:
        await tek.aclose()
