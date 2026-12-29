"""Ürün fiyatları: içe aktarma, alış/bayi gizliliği ve belge para birimi."""

import io
from decimal import Decimal

import pytest
from openpyxl import Workbook
from sqlalchemy import select

from app.models import Product, UrunAlisFiyati
from app.services.imports.urun import _fiyat_coz
from app.services.quotes import kalem_alanlari

pytestmark = pytest.mark.integration

BASLIK = [
    "Ürün Kodu",
    "Ürün Adı",
    "Tür",
    "Alış Fiyatı",
    "Bayi Fiyatı",
    "Liste Fiyatı",
    "Para Birimi",
]


def _dosya(*satirlar) -> bytes:
    wb = Workbook()
    for s in (BASLIK, *satirlar):
        wb.active.append(list(s))
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


async def _giris(client, kullanici_ac, ad: str, rol: str) -> None:
    await kullanici_ac(ad, rol)
    r = await client.post("/api/auth/login", json={"username": ad, "password": "parola1234"})
    assert r.status_code == 200, r.text


async def _yukle(client, icerik: bytes):
    return await client.post("/api/ice-aktarma/urun", files={"file": ("p.xlsx", icerik)})


def test_fiyat_cozumu() -> None:
    assert _fiyat_coz("1,734", 4) == Decimal("1.7340")
    assert _fiyat_coz("0.051", 4) == Decimal("0.0510")
    assert _fiyat_coz("1.250,50", 2) == Decimal("1250.50")
    assert _fiyat_coz("0", 2) is None and _fiyat_coz("", 2) is None
    assert _fiyat_coz("0,004", 2) is None
    for bozuk in ("1.734", "-1", "abc", "NaN"):
        with pytest.raises(ValueError):
            _fiyat_coz(bozuk, 4)


async def test_ice_aktarma_fiyat_yazar_ve_gunceller(client, db, kullanici_ac) -> None:
    await _giris(client, kullanici_ac, "yonetici", "ADMIN")
    r = await _yukle(
        client,
        _dosya(
            ["PRC-1", "Hoparlör", "Yedek parça", "0,03", "0,051", "10", "USD"],
            ["PRC-2", "Fiyatsız parça", "Yedek parça", "0", None, None, None],
            ["PRC-3", "Belirsiz", "Yedek parça", "1.734", None, None, "USD"],
            ["PRC-4", "Kötü para", "Yedek parça", "1", None, None, "XYZ"],
        ),
    )
    assert r.status_code == 201, r.text
    assert [bool(s["hatalar"]) for s in r.json()["satirlar"]] == [False, False, True, True]
    pid = r.json()["parti"]["id"]
    r = await client.post(f"/api/ice-aktarma/partiler/{pid}/uygula", json={"kararlar": {}})
    assert r.status_code == 200, r.text
    p = await db.scalar(select(Product).where(Product.code == "PRC-1"))
    assert (p.list_price, p.currency, p.yedek_parca) == (Decimal("10.00"), "USD", True)
    a = await db.get(UrunAlisFiyati, p.id)
    assert (a.alis_fiyati, a.bayi_fiyati, a.currency) == (
        Decimal("0.0300"),
        Decimal("0.0510"),
        "USD",
    )
    p2 = await db.scalar(select(Product).where(Product.code == "PRC-2"))
    assert p2.list_price is None and await db.get(UrunAlisFiyati, p2.id) is None

    # Fiyatsız yüklenmiş kart, aynı dosyanın fiyatlısıyla güncellenebilir.
    r = await _yukle(client, _dosya(["PRC-2", "Fiyatlı", "Yedek parça", "2", "3", "5,1", "USD"]))
    assert r.json()["satirlar"][0]["cakisma"]
    pid, no = r.json()["parti"]["id"], r.json()["satirlar"][0]["satir_no"]
    r = await client.post(
        f"/api/ice-aktarma/partiler/{pid}/uygula", json={"kararlar": {str(no): "guncelle"}}
    )
    assert r.status_code == 200, r.text
    await db.refresh(p2)
    assert (p2.list_price, p2.currency) == (Decimal("5.10"), "USD")
    assert (await db.get(UrunAlisFiyati, p2.id)).alis_fiyati == Decimal("2.0000")


async def test_alis_fiyati_yetkisize_kapali(client, db, kullanici_ac) -> None:
    urun = Product(code="PRC-9", name="Parça", type="AKSESUAR", identity_kind="YOK")
    db.add(urun)
    await db.commit()
    yol = f"/api/urunler/{urun.id}/alis-fiyati"
    await _giris(client, kullanici_ac, "yonetici", "ADMIN")
    r = await client.put(yol, json={"alis_fiyati": 1.25, "bayi_fiyati": 2, "currency": "USD"})
    assert r.status_code == 200, r.text
    assert (await client.get(yol)).json()["alis_fiyati"] == 1.25
    assert "alis_fiyati" not in (await client.get(f"/api/urunler/{urun.id}")).json()
    assert (await client.put(yol, json={"alis_fiyati": -1})).status_code == 422

    await _giris(client, kullanici_ac, "satisci", "SATIS")
    assert (await client.get(f"/api/urunler/{urun.id}")).status_code == 200
    assert (await client.get(yol)).status_code == 403
    assert (await client.put(yol, json={"alis_fiyati": 1})).status_code == 403


async def test_farkli_para_biriminde_liste_fiyati_kullanilmaz(client, db) -> None:
    urun = Product(
        code="PRC-8", name="Parça", type="AKSESUAR", identity_kind="YOK",
        list_price=Decimal("10"), currency="USD",
    )  # fmt: skip
    db.add(urun)
    await db.commit()
    ortak = {
        "item_type": "URUN", "product_id": urun.id, "description": None,
        "qty": Decimal(1), "discount_pct": Decimal(0), "vat_rate": None,
    }  # fmt: skip
    with pytest.raises(ValueError, match="birim fiyatı yazın"):
        await kalem_alanlari(db, **ortak, unit_price=None, para_birimi="TRY")
    ayni = await kalem_alanlari(db, **ortak, unit_price=None, para_birimi="USD")
    assert ayni["unit_price"] == Decimal("10.00")
    elle = await kalem_alanlari(db, **ortak, unit_price=Decimal("420"), para_birimi="TRY")
    assert elle["unit_price"] == Decimal("420.00")


async def test_secim_listesi_katalogun_tamamini_doner(client, db, kullanici_ac) -> None:
    db.add_all(
        [
            Product(code=f"PRC-T{i}", name=f"Parça {i}", type="AKSESUAR", identity_kind="YOK")
            for i in range(520)
        ]
    )
    await db.commit()
    await _giris(client, kullanici_ac, "yonetici", "ADMIN")
    r = await client.get("/api/urunler", params={"limit": 20000})
    assert r.status_code == 200, r.text
    assert sum(u["code"].startswith("PRC-T") for u in r.json()) == 520
