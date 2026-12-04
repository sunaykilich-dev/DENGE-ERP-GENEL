"""İş detayında aynı cari + lokasyondaki önceki işler (2026-12-04 sahip isteği).

- İşi açabilen herkes (saha personeli dahil) aynı cari + lokasyonun önceki
  işlerini görür; kişinin kendi iş kapsamı listeyi daraltmaz.
- Kişinin açamadığı iş `erisim=false` döner (ekranda link olmadan).
- Başka lokasyonun işi listeye girmez; işin kendisi listede yoktur.
"""

import pytest
from servis_yardimci import acilis, giris, musteri, teknisyen

from app.models import Address

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


async def test_onceki_isler_lokasyon_ve_erisim(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("oiyon", "SERVIS_YONETICI", ["GUVENLIK"])
    tek = await teknisyen(birimli_kullanici_ac, "oitek")
    hesap = await musteri(db, "Önceki İşler Müşterisi")
    diger = Address(account_id=hesap.id, kind="TESIS", label="Tesis", site_name="İkinci Tesis")
    db.add(diger)
    await db.commit()

    await giris(client, "oiyon")
    r = await client.post(IS, json=acilis(hesap, konu="X-Ray görüntü yok"))
    assert r.status_code == 201, r.text
    eski = r.json()
    r = await client.post(IS, json=acilis(hesap, konu="Başka tesis arızası", address_id=diger.id))
    assert r.status_code == 201, r.text
    baska = r.json()
    r = await client.post(
        IS,
        json=acilis(
            hesap,
            konu="Kapı dedektörü öttü",
            atamalar=[{"user_id": tek.id, "rol": "TEKNISYEN", "is_lead": True}],
        ),
    )
    assert r.status_code == 201, r.text
    yeni = r.json()

    # Yönetici: yeni işte eski iş görünür ve açılabilir; başka tesis yok.
    r = await client.get(f"{IS}/{yeni['id']}/onceki-isler")
    assert r.status_code == 200, r.text
    liste = r.json()
    assert [x["so_no"] for x in liste] == [eski["so_no"]]
    assert liste[0]["erisim"] is True
    assert liste[0]["konu"] == "X-Ray görüntü yok" and liste[0]["tur_adi"]
    # Ayrı sayfa 200'e kadar ister; sınır dışı 422.
    r = await client.get(f"{IS}/{yeni['id']}/onceki-isler", params={"sinir": 200})
    assert r.status_code == 200 and len(r.json()) == 1, r.text
    r = await client.get(f"{IS}/{yeni['id']}/onceki-isler", params={"sinir": 201})
    assert r.status_code == 422, r.text

    # Teknisyen yalnız kendi işini açabilir ama önceki işi yine GÖRÜR (link yok).
    await giris(client, "oitek")
    r = await client.get(f"{IS}/{yeni['id']}/onceki-isler")
    assert r.status_code == 200, r.text
    liste = r.json()
    assert [x["so_no"] for x in liste] == [eski["so_no"]]
    assert liste[0]["erisim"] is False
    # Açamadığı işin listesi istenemez (404).
    r = await client.get(f"{IS}/{eski['id']}/onceki-isler")
    assert r.status_code == 404, r.text

    # Başka tesisin işinde bu tesisin işleri yok.
    await giris(client, "oiyon")
    r = await client.get(f"{IS}/{baska['id']}/onceki-isler")
    assert r.status_code == 200 and r.json() == [], r.text
