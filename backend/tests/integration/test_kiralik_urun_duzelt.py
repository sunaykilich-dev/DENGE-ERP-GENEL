"""Kiralık cihazda yanlış girilmiş ürünü (modeli) düzeltme (2026-12-08 sahip isteği).

- Yalnız yönetici (`kiralama.sil`); gerekçe zorunlu.
- Yeni ürün aynı birimin aktif kataloğunda ve seri takipli olmalı.
- Depo/durum korunur; geçmiş hareketler kalır, düzeltme DUZENLEME hareketiyle yazılır.
- Tahsisli cihaz ve yeni üründe aynı seri varsa 409.
"""

import pytest
from kiralama_ortak import URL, depo_ac, hazir_kiralama, istemci, kiralik_urun_ac, stok_gir

pytestmark = pytest.mark.integration


async def test_urun_duzelt(client, db, kullanici_ac) -> None:
    await kullanici_ac("ud_yon", "SERVIS_YONETICI")
    await kullanici_ac("ud_op", "SERVIS_OPERASYON")
    ist = await istemci("ud_yon")
    op = await istemci("ud_op")
    try:
        depo = await depo_ac(db, "UD-D1", birim="GUVENLIK")
        yanlis = await kiralik_urun_ac(db, "UD-YANLIS", seri=True)
        dogru = await kiralik_urun_ac(db, "UD-DOGRU", seri=True)
        toplu = await kiralik_urun_ac(db, "UD-TOPLU", seri=False)
        baska_birim = await kiralik_urun_ac(db, "UD-HAB", seri=True, birim="HABERLESME")
        cid = (await stok_gir(ist, yanlis, depo, seriler=["UD-SN1"]))["kiralik_idler"][0]
        kart = (await ist.get(f"{URL}/envanter/{cid}")).json()
        yol = f"{URL}/envanter/{cid}/urun-duzelt"

        def govde(pid: int, gerekce: str = "Model yanlış girilmiş") -> dict:
            return {"version": kart["version"], "product_id": pid, "gerekce": gerekce}

        r = await op.post(yol, json=govde(dogru.id))
        assert r.status_code == 403, r.text
        assert (await ist.post(yol, json=govde(dogru.id, " "))).status_code == 400
        assert (await ist.post(yol, json=govde(toplu.id))).status_code == 400
        assert (await ist.post(yol, json=govde(baska_birim.id))).status_code == 400
        assert (await ist.post(yol, json=govde(yanlis.id))).status_code == 400

        r = await ist.post(yol, json=govde(dogru.id))
        assert r.status_code == 200, r.text
        yeni = r.json()
        assert yeni["product_id"] == dogru.id
        assert yeni["durum"] == "HAZIR" and yeni["depo_id"] == depo.id
        turler = [h["kind"] for h in yeni["hareketler"]]
        assert turler.count("DUZENLEME") == 1 and "GIRIS" in turler
        assert (await ist.get(f"{URL}/envanter", params={"product_id": yanlis.id})).json() == []
        assert [
            c["id"]
            for c in (await ist.get(f"{URL}/envanter", params={"product_id": dogru.id})).json()
        ] == [cid]
        # Eski sürümle ikinci istek iyimser kilitle reddedilir.
        assert (await ist.post(yol, json=govde(yanlis.id))).status_code == 409

        # Hedef üründe aynı seri varsa 409.
        await stok_gir(ist, yanlis, depo, seriler=["UD-SN2"])
        await stok_gir(ist, dogru, depo, seriler=["UD-SN2"])
        cift = (await ist.get(f"{URL}/envanter", params={"product_id": yanlis.id})).json()[0]
        r = await ist.post(
            f"{URL}/envanter/{cift['id']}/urun-duzelt",
            json={"version": cift["version"], "product_id": dogru.id, "gerekce": "Deneme"},
        )
        assert r.status_code == 409, r.text

        # Tahsisli cihazın ürünü değişmez.
        hazir = await hazir_kiralama(db, ist, seri_adet=1, on_ek="UD2", depo=depo)
        tid = hazir["cihazlar"][0]
        tk = (await ist.get(f"{URL}/envanter/{tid}")).json()
        r = await ist.post(
            f"{URL}/envanter/{tid}/urun-duzelt",
            json={"version": tk["version"], "product_id": dogru.id, "gerekce": "Deneme"},
        )
        assert r.status_code == 409, r.text
    finally:
        await ist.aclose()
        await op.aclose()
