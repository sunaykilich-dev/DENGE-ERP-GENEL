"""Telsiz frekans programlama kaydı (2026-12-15 kullanıcı kararı).

Frekans Ayarlama işi açılışta programlama bilgisiyle (sipariş, irsaliye,
temsilci, programlama türü/tarihi, telsiz başı maliyet) tek işlemde açılır;
toplu cihazlar tek işte durur. Maliyet yalnız `maliyet.gor` sahibine döner ve
yalnız onun gönderdiği değer yazılır.
"""

from datetime import date
from decimal import Decimal
from io import BytesIO

import pytest
from openpyxl import Workbook
from servis_yardimci import acilis, giris, musteri

from app.models import Order, OrderLine, Product, ServiceProgramlama

pytestmark = pytest.mark.integration

URL = "/api/teknik-servis/isler"


def _frekans(hesap, **kw):
    return acilis(
        hesap,
        birim="HABERLESME",
        tur="FREKANS_AYARLAMA",
        nitelikler=["PROGRAMLAMA"],
        seriler=["HYT-001", "HYT-002"],
        **kw,
    )


async def _siparis(db, hesap_id: int, no: str = "SIP-0001") -> Order:
    urun = Product(code=f"TLS-HYT-{no}", name="Hytera el telsizi", brand="HYTERA", model="PD405")
    db.add(urun)
    await db.flush()
    s = Order(order_no=no, customer_id=hesap_id, order_date=date(2026, 12, 10), status="ONAYLANDI")
    db.add(s)
    await db.flush()
    db.add(
        OrderLine(
            order_id=s.id,
            product_id=urun.id,
            description="Hytera PD405",
            qty=Decimal(2),
            unit_price=Decimal(100),
            vat_rate=Decimal("0.2"),
        )
    )
    await db.commit()
    return s


async def test_acilista_kayit_ve_maliyet_gizliligi(
    client, db, birimli_kullanici_ac, kullanici_ac
) -> None:
    await birimli_kullanici_ac("op_pr1", "SERVIS_OPERASYON", ["HABERLESME"])
    await kullanici_ac("mudur_pr1", "SERVIS_YONETICI")
    hesap = await musteri(db)
    siparis = await _siparis(db, hesap.id)
    await giris(client, "op_pr1")

    programlama = {
        "siparis_id": siparis.id,
        "irsaliye_no": "IRS-9",
        "programlama_turu": "YENI",
        "programlama_tarihi": "2026-12-15",
        "birim_maliyet_usd": "12.50",  # yetkisiz: sessizce yok sayılır
    }
    r = await client.post(URL, json=_frekans(hesap, programlama=programlama))
    assert r.status_code == 201, r.text
    is_ = r.json()
    p = is_["programlama"]
    assert p["siparis_no"] == "SIP-0001" and p["irsaliye_no"] == "IRS-9"
    assert p["cihaz_adedi"] == 2
    assert "programlama_maliyeti_usd" not in p
    assert is_["calisma_yeri"] == "ATOLYE"
    kayit = await db.scalar(
        ServiceProgramlama.__table__.select().where(
            ServiceProgramlama.service_order_id == is_["id"]
        )
    )
    assert kayit is not None

    await giris(client, "mudur_pr1")
    r = await client.put(f"{URL}/{is_['id']}/programlama", json={"birim_maliyet_usd": "12.50"})
    assert r.status_code == 200, r.text
    p = r.json()["programlama"]
    assert Decimal(p["programlama_maliyeti_usd"]) == Decimal("12.50")
    assert Decimal(p["programlama_maliyet_toplam_usd"]) == Decimal("25.00")

    await giris(client, "op_pr1")
    p = (await client.get(f"{URL}/{is_['id']}")).json()["programlama"]
    assert "programlama_maliyeti_usd" not in p and "programlama_maliyet_toplam_usd" not in p


async def test_kurallar(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("op_pr2", "SERVIS_OPERASYON", ["HABERLESME", "GUVENLIK"])
    hesap = await musteri(db)
    baska = await musteri(db, "Başka Müşteri A.Ş.")
    baskasinin = await _siparis(db, baska.id, "SIP-0002")
    await giris(client, "op_pr2")

    # Başka türde programlama kaydı olmaz; iş de açılmaz.
    r = await client.post(URL, json=acilis(hesap, programlama={"siparis_no": "X"}))
    assert r.status_code == 409
    # Sipariş işin müşterisine ait olmalı.
    r = await client.post(URL, json=_frekans(hesap, programlama={"siparis_id": baskasinin.id}))
    assert r.status_code == 400
    r = await client.post(URL, json=_frekans(hesap, programlama={"programlama_turu": "UZAY"}))
    assert r.status_code == 400
    # ERP'de olmayan sipariş elle yazılır.
    r = await client.post(URL, json=_frekans(hesap, programlama={"siparis_no": "ELLE-7"}))
    assert r.status_code == 201, r.text
    assert r.json()["programlama"]["siparis_no"] == "ELLE-7"
    assert r.json()["programlama"]["programlama_turu"] == "YENI"


async def test_siparis_arama_ve_excel_seri(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("op_pr3", "SERVIS_OPERASYON", ["HABERLESME"])
    hesap = await musteri(db)
    await _siparis(db, hesap.id, "SIP-0003")
    await giris(client, "op_pr3")

    r = await client.get(
        "/api/teknik-servis/programlama/siparisler", params={"musteri_id": hesap.id}
    )
    assert r.status_code == 200, r.text
    [s] = r.json()
    assert s["no"] == "SIP-0003"
    assert s["kalemler"] == [
        {"aciklama": "Hytera PD405", "marka": "HYTERA", "model": "PD405", "adet": 2}
    ]

    kitap = Workbook()
    sayfa = kitap.active
    for deger in ("Seri no", "HYT-1", 12345.0, None, "HYT-1", " HYT-2 "):
        sayfa.append([deger])
    tampon = BytesIO()
    kitap.save(tampon)
    r = await client.post(
        "/api/teknik-servis/seri-excel",
        files={"file": ("seriler.xlsx", tampon.getvalue(), "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    assert r.json()["seriler"] == ["HYT-1", "12345", "HYT-2"]
    r = await client.post(
        "/api/teknik-servis/seri-excel", files={"file": ("bozuk.xlsx", b"degil", "text/plain")}
    )
    assert r.status_code == 400

