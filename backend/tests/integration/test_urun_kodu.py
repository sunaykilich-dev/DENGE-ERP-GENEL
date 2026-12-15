"""Ürün kodu: Logo kodu ve eski kodlar (URUN_KODU_KARARLAR 2026-12-12, fdj000000001).

- Kart; kendi kodu, Logo kodu ya da eski kodlarından biriyle bulunur
  (içe aktarma, arama, katalog süzgeci).
- Kod değişince eski kod deftere yazılır; yeni kart başka kartın Logo/eski
  koduyla açılamaz.
"""

import pytest

from app.models import Product, UrunEskiKodu
from app.services.urun_kodu import kod_kullanimda, urun_bul, urunler_bul

pytestmark = pytest.mark.integration


async def _giris(client, kullanici_ac) -> None:
    await kullanici_ac("yonetici", "ADMIN")
    r = await client.post(
        "/api/auth/login", json={"username": "yonetici", "password": "parola1234"}
    )
    assert r.status_code == 200, r.text


async def _birlesmis_kart(db) -> Product:
    """PNC370 örneği: ana kart yeni kodda, eski kodu ve birleşen kartın kodu defterde."""
    ana = Product(code="CHZ-HYT-PNC370", logo_kodu="HYTR.PNC370.0001", name="Hytera PNC370")
    eski = Product(code="TLK.KRL.PNC370-X", name="HYT PNC 370", is_deleted=True, is_active=False)
    db.add_all([ana, eski])
    await db.flush()
    db.add_all(
        [
            UrunEskiKodu(kod="TLK.KRL.PNC370", product_id=ana.id, neden="KOD_DEGISIMI"),
            UrunEskiKodu(
                kod="TLK.KRL.PNC370-X", product_id=ana.id, eski_urun_id=eski.id, neden="BIRLESTIRME"
            ),
        ]
    )
    await db.commit()
    return ana


async def test_kart_kodu_logo_kodu_ve_eski_kodla_bulunur(client, db) -> None:
    ana = await _birlesmis_kart(db)
    for kod in ("CHZ-HYT-PNC370", "HYTR.PNC370.0001", "TLK.KRL.PNC370", "TLK.KRL.PNC370-X"):
        bulunan = await urun_bul(db, kod)
        assert bulunan is not None and bulunan.id == ana.id, kod
    assert await urun_bul(db, "YOK-BOYLE") is None
    toplu = await urunler_bul(db, ["TLK.KRL.PNC370", "HYTR.PNC370.0001", "YOK"])
    assert {k: u.id for k, u in toplu.items()} == {
        "TLK.KRL.PNC370": ana.id,
        "HYTR.PNC370.0001": ana.id,
    }
    assert await kod_kullanimda(db, "TLK.KRL.PNC370")
    assert not await kod_kullanimda(db, "TLK.KRL.PNC370", haric_id=ana.id)


async def test_katalog_eski_kodla_arar_ve_eski_kodlari_gosterir(client, db, kullanici_ac) -> None:
    ana = await _birlesmis_kart(db)
    await _giris(client, kullanici_ac)
    r = await client.get("/api/urunler", params={"q": "PNC370-X"})
    assert [u["id"] for u in r.json()] == [ana.id]
    r = await client.get("/api/urunler", params={"q": "HYTR.PNC370"})
    assert [u["id"] for u in r.json()] == [ana.id]
    detay = (await client.get(f"/api/urunler/{ana.id}")).json()
    assert detay["logo_kodu"] == "HYTR.PNC370.0001"
    assert set(detay["eski_kodlar"]) == {"TLK.KRL.PNC370", "TLK.KRL.PNC370-X"}
    genel = await client.get("/api/arama", params={"q": "TLK.KRL.PNC370"})
    assert genel.status_code == 200, genel.text
    assert any(s["tur"] == "URUN" and s["id"] == ana.id for s in genel.json())


async def test_baska_kartin_logo_ya_da_eski_koduyla_kart_acilmaz(client, db, kullanici_ac) -> None:
    await _birlesmis_kart(db)
    await _giris(client, kullanici_ac)
    for kod in ("TLK.KRL.PNC370", "HYTR.PNC370.0001"):
        r = await client.post(
            "/api/urunler", json={"code": kod, "name": "Mükerrer", "identity_kind": "YOK"}
        )
        assert r.status_code == 409, (kod, r.text)
    r = await client.post(
        "/api/urunler",
        json={
            "code": "AKS-HYT-YENI",
            "logo_kodu": "TLK.KRL.PNC370-X",
            "name": "Yeni",
            "identity_kind": "YOK",
        },
    )
    assert r.status_code == 409
    r = await client.post(
        "/api/urunler",
        json={"code": "AKS-HYT-YENI", "logo_kodu": "  ", "name": "Yeni", "identity_kind": "YOK"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["logo_kodu"] is None


async def test_kod_degisince_eski_kod_deftere_yazilir(client, db, kullanici_ac) -> None:
    await _giris(client, kullanici_ac)
    r = await client.post(
        "/api/urunler", json={"code": "ESKI.KOD.1", "name": "Kart", "identity_kind": "YOK"}
    )
    urun = r.json()
    r = await client.patch(
        f"/api/urunler/{urun['id']}",
        json={"code": "AKS-XXX-KART", "logo_kodu": "ESKI.KOD.1", "version": urun["version"]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["eski_kodlar"] == ["ESKI.KOD.1"]
    assert (await urun_bul(db, "ESKI.KOD.1")).id == urun["id"]
    # Eski koda geri dönüş: defter satırı silinir, yenisi yazılır.
    r = await client.patch(
        f"/api/urunler/{urun['id']}", json={"code": "ESKI.KOD.1", "version": r.json()["version"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["eski_kodlar"] == ["AKS-XXX-KART"]
