"""Kiralamada müşteriye satılan ürün ve faturaya devri (2026-12-09).

Senaryo (canlıdaki BL1506 bataryası): 16 batarya sevk edilir, 11'i döner,
5'i müşteriye fatura edilecek. İade al'da "SATILDI" seçilince ürün
envanterden "Cihaz satışı" nedeniyle çıkar, kiralama İade alındı olur,
satış Fatura Devri'nin kiralık sekmesine düşer. Faturaya iletilmiş satışın
aşaması geri alınamaz; işaret kaldırılınca geri alınır.
"""

import pytest
from kiralama_ortak import URL, bakiye, cihaz_durumlari, hazir_kiralama, istemci

pytestmark = pytest.mark.integration


@pytest.fixture
async def ist(client, kullanici_ac):
    await kullanici_ac("ks_yon", "SERVIS_YONETICI")
    await kullanici_ac("ks_fin", "FINANS_YONETICI")
    yon = await istemci("ks_yon")
    fin = await istemci("ks_fin")
    yield yon, fin
    await yon.aclose()
    await fin.aclose()


async def test_toplu_urun_kismi_satis_faturaya_iletilir_ve_geri_alinir(ist, db) -> None:
    yon, fin = ist
    h = await hazir_kiralama(db, yon, toplu_adet=16, on_ek="KS", sevk=True)
    k = h["k"]
    t = k["tahsisler"][0]["id"]
    r = await yon.post(
        f"{URL}/{k['id']}/iade",
        json={
            "satirlar": [
                {"tahsis_id": t, "sonuc": "IADE_ALINDI", "adet": 11, "depo_id": h["depo"].id},
                {"tahsis_id": t, "sonuc": "SATILDI", "adet": 5, "not": "Müşteriye fatura"},
            ]
        },
    )
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["status"] == "DEPOYA_ALINDI" and k["iade_gosterimi"] == "TAM"
    kalem = k["kalemler"][0]
    assert (kalem["sevk"], kalem["iade"], kalem["kayip"], kalem["satis"]) == (16, 11, 0, 5)
    assert k["tahsisler"][0]["satis_adet"] == 5 and k["tahsisler"][0]["musteride"] == 0
    assert await bakiye(db, h["toplu"], h["depo"], "KONTROLDE") == 11
    assert await bakiye(db, h["toplu"], None, "CIKTI") == 5

    # Fatura Devri: servis yöneticisi göremez (tahsilat.gor yok), finans görür.
    assert (await yon.get(f"{URL}/satislar")).status_code == 403
    r = await fin.get(f"{URL}/satislar")
    assert r.status_code == 200, r.text
    [satis] = r.json()
    assert satis["adet"] == 5 and satis["kiralama_no"] == k["rental_no"]
    assert satis["musteri"] == h["musteri"].title and satis["note"] == "Müşteriye fatura"

    r = await fin.post(f"{URL}/satislar/isaretle", json={"hareket_idler": [satis["hareket_id"]]})
    assert r.status_code == 200, r.text
    assert (await fin.get(f"{URL}/satislar")).json() == []
    [iletilen] = (await fin.get(f"{URL}/satislar", params={"durum": "ILETILEN"})).json()
    assert iletilen["iletildi_at"] and iletilen["iletildi_by"]
    # Aynı satış ikinci kez işaretlenemez.
    r = await fin.post(f"{URL}/satislar/isaretle", json={"hareket_idler": [satis["hareket_id"]]})
    assert r.status_code == 409

    # Faturaya iletilmiş satışın aşaması geri alınamaz.
    r = await yon.post(f"{URL}/{k['id']}/geri-al", json={"gerekce": "Yanlış girildi"})
    assert r.status_code == 409
    assert "faturaya iletilmiş" in r.json()["detail"]

    # İşaret gerekçeyle kaldırılınca geri alma çalışır; satış listeden düşer.
    r = await fin.post(
        f"{URL}/satislar/{satis['hareket_id']}/geri-al", json={"gerekce": "Fatura iptal"}
    )
    assert r.status_code == 204, r.text
    r = await yon.post(f"{URL}/{k['id']}/geri-al", json={"gerekce": "Yanlış girildi"})
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["status"] == "SEVK_EDILDI" and k["kalemler"][0]["satis"] == 0
    assert await bakiye(db, h["toplu"], None, "CIKTI") == 0
    assert (await fin.get(f"{URL}/satislar")).json() == []
    assert (await fin.get(f"{URL}/satislar", params={"durum": "ILETILEN"})).json() == []


async def test_seri_cihaz_satilinca_envanterden_cikar(ist, db) -> None:
    yon, _ = ist
    h = await hazir_kiralama(db, yon, seri_adet=2, on_ek="KSS", sevk=True)
    k = h["k"]
    t1, t2 = (x["id"] for x in k["tahsisler"])
    r = await yon.post(
        f"{URL}/{k['id']}/iade",
        json={
            "satirlar": [
                {"tahsis_id": t1, "sonuc": "IADE_ALINDI", "depo_id": h["depo"].id},
                {"tahsis_id": t2, "sonuc": "SATILDI"},
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "DEPOYA_ALINDI"
    assert await cihaz_durumlari(db, h["seri"]) == {"KONTROLDE": 1, "CIKTI": 1}
