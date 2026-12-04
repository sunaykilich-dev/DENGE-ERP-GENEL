"""Servis formlarında iş akışı (2026-12-04 sahip isteği).

Formda işin ne zaman açıldığı, kime tayin edildiği, kimin hangi durumu
değiştirdiği ve her adımın süresi görünür (olay geçmişinden).
"""

import pytest
from servis_yardimci import acilis, giris, musteri, teknisyen

from app.models import ServiceOrder
from app.services.pdf import html_uret
from app.services.teknik_servis import onay

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


async def test_is_akisi_tayin_kisi_ve_sure(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("akyon", "SERVIS_YONETICI", ["GUVENLIK"])
    tek = await teknisyen(birimli_kullanici_ac, "aktek")
    hesap = await musteri(db, "Akış Müşterisi")
    await giris(client, "akyon")
    r = await client.post(
        IS,
        json=acilis(hesap, atamalar=[{"user_id": tek.id, "rol": "TEKNISYEN", "is_lead": True}]),
    )
    assert r.status_code == 201, r.text
    so = await db.get(ServiceOrder, r.json()["id"])
    await db.refresh(so)

    akis = (await onay._is_bolumu(db, so))["akis"]
    adimlar = [a["adim"] for a in akis]
    assert adimlar[0] == "Açılış" and "Tayin" in adimlar
    tayin = next(a for a in akis if a["adim"] == "Tayin")
    # Kime tayin edildiği adıyla yazılır; kaydı yapan kişi ayrı sütunda.
    assert "Tayin edildi: Aktek" in tayin["ozet"]
    assert tayin["kisi"] == "Akyon"
    assert akis[0]["acilistan"] is None and akis[-1]["sure"] is None
    assert all(a["sure"] for a in akis[:-1])

    # Genel servis formunda da basılır.
    html = html_uret("servis_formu.html", **await onay.servis_formu_baglami(db, so))
    assert "İŞ AKIŞI" in html and "Tayin edildi: Aktek" in html


def test_aralik_metni() -> None:
    assert onay._aralik_metni(0) == "0 dk"
    assert onay._aralik_metni(25 * 60) == "25 dk"
    assert onay._aralik_metni(90 * 60) == "1 sa 30 dk"
    assert onay._aralik_metni((2 * 24 * 60 + 61) * 60) == "2 gün 1 sa 1 dk"
    assert onay._aralik_metni(24 * 60 * 60) == "1 gün"
