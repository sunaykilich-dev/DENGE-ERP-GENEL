"""Kiralama kaleminde barkodla okutulan seriler (2026-12-01 sahip isteği).

Yeni kiralama formunda okutulan seriler aynı kalemde saklanır; adet okutulan
seri sayısından az olamaz, aynı seri iki kez okutulamaz. Düzenlemede
`seriler` gönderilmezse mevcut liste korunur; değişiklik KALEM olayı yazar.
"""

import pytest
from kiralama_ortak import URL, istemci, kiralama_ac, kiralik_urun_ac, musteri_ac

pytestmark = pytest.mark.integration


@pytest.fixture
async def ist(client, kullanici_ac):
    await kullanici_ac("kir_seri", "SERVIS_YONETICI")
    i = await istemci("kir_seri")
    yield i
    await i.aclose()


def _govde(musteri, kalemler: list[dict]) -> dict:
    return {
        "birim": "GUVENLIK",
        "customer_id": musteri.id,
        "baslangic": "2026-12-03",
        "bitis": "2027-01-07",
        "kalemler": kalemler,
    }


async def test_okutulan_seriler_kalemde_saklanir(ist, db) -> None:
    urun = await kiralik_urun_ac(db, "SKS-1", seri=True)
    toplu = await kiralik_urun_ac(db, "SKS-2", seri=False)
    musteri = await musteri_ac(db)

    # Adet okutulan seriden az → 400.
    r = await ist.post(
        URL, json=_govde(musteri, [{"product_id": urun.id, "qty": 1, "seriler": ["A1", "A2"]}])
    )
    assert r.status_code == 400, r.text
    # Aynı seri iki kalemde (büyük/küçük harf farkı aynı seridir) → 400.
    r = await ist.post(
        URL,
        json=_govde(
            musteri,
            [
                {"product_id": urun.id, "qty": 1, "seriler": ["ab-1"]},
                {"product_id": toplu.id, "qty": 1, "seriler": ["AB-1"]},
            ],
        ),
    )
    assert r.status_code == 400, r.text
    # 201 karakterlik seri → 422.
    r = await ist.post(
        URL, json=_govde(musteri, [{"product_id": urun.id, "qty": 1, "seriler": ["X" * 201]}])
    )
    assert r.status_code == 422, r.text

    r = await ist.post(
        URL,
        json=_govde(
            musteri,
            [
                {"product_id": urun.id, "qty": 3, "seriler": ["  SN 001 ", "SN002", " "]},
                {"product_id": toplu.id, "qty": 2},
            ],
        ),
    )
    assert r.status_code == 201, r.text
    k = r.json()
    kalemler = {x["product_id"]: x for x in k["kalemler"]}
    assert kalemler[urun.id]["seriler"] == ["SN 001", "SN002"]
    assert kalemler[toplu.id]["seriler"] == []

    # Düzenlemede `seriler` gönderilmezse liste korunur.
    yol = f"{URL}/{k['id']}"
    govde = [
        {"id": kalemler[urun.id]["id"], "product_id": urun.id, "qty": 3},
        {"id": kalemler[toplu.id]["id"], "product_id": toplu.id, "qty": 2},
    ]
    r = await ist.put(yol, json={"version": k["version"], "kalemler": govde})
    assert r.status_code == 200, r.text
    k = r.json()
    assert {x["product_id"]: x["seriler"] for x in k["kalemler"]}[urun.id] == ["SN 001", "SN002"]

    # Seri eklenir: liste güncellenir, geçmişe KALEM olayı düşer.
    govde[0]["seriler"] = ["SN 001", "SN002", "SN003"]
    r = await ist.put(yol, json={"version": k["version"], "kalemler": govde})
    assert r.status_code == 200, r.text
    k = r.json()
    assert {x["product_id"]: x["seriler"] for x in k["kalemler"]}[urun.id] == [
        "SN 001",
        "SN002",
        "SN003",
    ]
    olaylar = (await ist.get(f"{yol}/gecmis")).json()
    assert [o["tur"] for o in olaylar].count("KALEM") == 1

    # Eski istemci gibi seri alanı olmadan açılan kiralama da çalışır.
    eski = await kiralama_ac(ist, musteri, [(urun, 1)])
    assert eski["kalemler"][0]["seriler"] == []
