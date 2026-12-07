"""Servis işinde cihaz tipi (2026-12-04 sahip isteği).

- Her birimde cihaz tipi girilir (listeden ya da elle); listede ekipmanın
  yanında, detayda ve saha kartında görünür.
- Öneri listesi birime göredir; elle yazılan tip o birimde sonra önerilir.
- Marka/model listede olmayan değerle (elle) açılabilir.
"""

import pytest
from servis_yardimci import acilis, giris, musteri

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


async def test_cihaz_tipi_her_birimde(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("ctyon", "SERVIS_YONETICI", ["GUVENLIK", "HABERLESME"])
    hesap = await musteri(db, "Cihaz Tipi Müşterisi")
    await giris(client, "ctyon")

    r = await client.get(f"{IS}/cihaz-tipleri", params={"birim": "HABERLESME"})
    assert r.status_code == 200, r.text
    assert "El telsizi" in r.json() and "X-Ray" not in r.json()

    # Haberleşme: listede olmayan marka/model ve elle yazılan cihaz tipi.
    r = await client.post(
        IS,
        json=acilis(
            hesap,
            birim="HABERLESME",
            konu="Telsiz açılmıyor",
            nitelikler=["ARIZA"],
            serisiz_cihazlar=[
                {"marka": "Yepyeni Marka", "model": "YM-1", "cihaz_tipi": "Masaüstü telsiz"},
                {"marka": "Yepyeni Marka", "model": "YM-1", "cihaz_tipi": "El telsizi"},
            ],
        ),
    )
    assert r.status_code == 201, r.text
    is_id = r.json()["id"]
    detay = (await client.get(f"{IS}/{is_id}")).json()
    assert sorted(s["cihaz_tipi"] for s in detay["seriler"]) == ["El telsizi", "Masaüstü telsiz"]
    assert {s["marka"] for s in detay["seriler"]} == {"Yepyeni Marka"}

    satir = next(x for x in (await client.get(IS)).json() if x["id"] == is_id)
    # Listede kısa, büyük harfle: her türlü telsiz → TELSİZ.
    assert satir["cihaz_tipleri"] == ["TELSİZ"]

    # Elle yazılan tip o birimde önerilir; başka birime sızmaz.
    assert "Masaüstü telsiz" in (await client.get(f"{IS}/cihaz-tipleri?birim=HABERLESME")).json()
    assert "Masaüstü telsiz" not in (await client.get(f"{IS}/cihaz-tipleri?birim=GUVENLIK")).json()

    # Güvenlik: seriyle açılan cihazda tip cihaz bilgisinden; sonra düzenlenir.
    r = await client.post(
        IS,
        json=acilis(
            hesap,
            seriler=["CT-SN-1"],
            cihaz_bilgileri=[
                {
                    "seri_no": "CT-SN-1",
                    "marka": "POWERGUARD",
                    "model": "6040",
                    "cihaz_tipi": "X-Ray",
                }
            ],
        ),
    )
    assert r.status_code == 201, r.text
    detay = (await client.get(f"{IS}/{r.json()['id']}")).json()
    cihaz = detay["seriler"][0]
    assert cihaz["cihaz_tipi"] == "X-Ray"
    r = await client.patch(
        f"{IS}/{detay['id']}/cihazlar/{cihaz['id']}", json={"cihaz_tipi": "Kapı dedektörü"}
    )
    assert r.status_code == 200, r.text
    detay = (await client.get(f"{IS}/{detay['id']}")).json()
    assert detay["seriler"][0]["cihaz_tipi"] == "Kapı dedektörü"


def test_ekipman_kisa_adi() -> None:
    """Liste "Ekipman" sütunu (2026-12-04): X-RAY, KMD, TELSİZ, RÖLE; eski
    kayıtta tip bakım formundan ya da katalog modelinden (konu dahil) çıkar."""
    from app.models.teknik_servis import ServiceOrderSerial
    from app.services.teknik_servis import cihaz_notlari as cn

    assert cn.kisa_tip("X-Ray") == "X-RAY"
    assert cn.kisa_tip("Kapı dedektörü") == "KMD"
    assert cn.kisa_tip("El telsizi") == "TELSİZ"
    assert cn.kisa_tip("Röle / tekrarlayıcı") == "RÖLE"
    assert cn.kisa_tip("Kamera") == "KAMERA"
    formlu = ServiceOrderSerial(is_active=True, bakim_formu={"cihaz_turu": "XRAY"})
    modelli = ServiceOrderSerial(is_active=True, model="PG-3000 KING")
    bos = ServiceOrderSerial(is_active=True)
    assert cn.ekipman_tipleri([formlu, modelli]) == ["X-RAY", "KMD"]
    assert cn.ekipman_tipleri([bos], "1. PERİYODİK BAKIM — POWERGUARD SC5030 A (1/7)") == ["X-RAY"]
    assert cn.ekipman_tipleri([], "Bakım — POWERGUARD PG-3000 KING") == ["KMD"]
    assert cn.ekipman_tipleri([bos], "Telsiz arızası") == []
    # İçe aktarılan cihazsız iş (2026-12-07): konudaki cihaz adı; bölünmüş satırda sondaki ad.
    assert cn.ekipman_tipleri([], "1 ADET X-RAY CİHAZININ ARIZA TESPİTİ") == ["X-RAY"]
    assert cn.ekipman_tipleri([], "D733-S2 KAPI DEDEKTÖRÜ KURULUMU - KAPI DEDEKTÖRÜ 2/3") == ["KMD"]
    assert cn.ekipman_tipleri([], "5030AC X-RAY / D118 KAPI DEDEKTÖRÜ - X-RAY 1/1") == ["X-RAY"]
    assert cn.ekipman_tipleri([], "2 ADET KROM AYAKLI SEHPA") == []
