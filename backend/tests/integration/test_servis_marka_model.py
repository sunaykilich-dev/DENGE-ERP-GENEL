"""2026-11-30: yeni servis kaydında cihaz marka/model.

Marka ve model açılır listeden seçilir (kütük + atölye model listesi);
listede olmayan "Diğer" ile elle yazılır. Değer cihaz satırına yazılır,
iş detayında görünür, düzenlenir ve onarım fişine basılır.
"""

import pytest
from servis_yardimci import giris

from app.models import AtolyeModeli, ServiceEquipment, ServiceOrder

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


async def test_marka_model_listesi(client, db, birimli_kullanici_ac, monkeypatch) -> None:
    db.add_all(
        [
            ServiceEquipment(
                birim="GUVENLIK",
                equipment_type="XRAY",
                serial_no="MM-1",
                brand="Smiths",
                model="HI-SCAN 6040",
            ),
            # Aynı marka farklı yazım tek marka sayılır.
            ServiceEquipment(
                birim="GUVENLIK",
                equipment_type="XRAY",
                serial_no="MM-2",
                brand="SMITHS",
                model="HI-SCAN 5030",
            ),
            ServiceEquipment(
                birim="HABERLESME",
                equipment_type="TELSIZ",
                serial_no="MM-3",
                brand="Kenwood",
                model="TK-3000",
            ),
            AtolyeModeli(marka="HYTERA", model="PD785"),
            AtolyeModeli(marka="CEIA", model="PD240"),
            # "Diğer" marka listeye girmez (ekranda zaten "Diğer" seçeneği var).
            AtolyeModeli(marka="DIGER", model="X"),
        ]
    )
    await db.commit()
    await birimli_kullanici_ac("op_mm", "SERVIS_OPERASYON", ["GUVENLIK"])
    await giris(client, "op_mm")

    r = await client.get(f"{IS}/marka-modelleri", params={"birim": "GUVENLIK"})
    assert r.status_code == 200, r.text
    liste = {m["marka"].upper(): m["modeller"] for m in r.json()}
    assert liste["SMITHS"] == ["HI-SCAN 5030", "HI-SCAN 6040"]
    assert liste["CEIA"] == ["PD240"]
    # 2026-12-03: telsiz atölyesinin markası (HYTERA) Elektronik biriminde gelmez.
    assert "HYTERA" not in liste
    assert "KENWOOD" not in liste  # başka birimin kütüğü
    assert "DIGER" not in liste

    r = await client.get(f"{IS}/marka-modelleri", params={"birim": "HABERLESME"})
    liste = {m["marka"].upper(): m["modeller"] for m in r.json()}
    assert liste["HYTERA"] == ["PD785"] and liste["KENWOOD"] == ["TK-3000"]
    assert "SMITHS" not in liste and "CEIA" not in liste

    # Şirket süzgeci yok: hepsi.
    r = await client.get(f"{IS}/marka-modelleri")
    assert {"KENWOOD", "HYTERA", "SMITHS"} <= {m["marka"].upper() for m in r.json()}

    # Birim seçilmeden DENGE ELEKTRONİK etkinken: telsiz markası yok.
    from app.services import sirketler

    elektronik = frozenset({"GUVENLIK", "BARIYER"})
    monkeypatch.setattr(sirketler, "etkin_birimler", lambda user: elektronik)
    r = await client.get(f"{IS}/marka-modelleri")
    markalar = {m["marka"].upper() for m in r.json()}
    assert "SMITHS" in markalar and "CEIA" in markalar
    assert "HYTERA" not in markalar and "KENWOOD" not in markalar


async def test_acilista_marka_model(client, db, birimli_kullanici_ac, lokasyon_ac) -> None:
    await birimli_kullanici_ac("op_mm2", "SERVIS_OPERASYON", ["GUVENLIK"])
    lok = await lokasyon_ac()
    await giris(client, "op_mm2")
    r = await client.post(
        IS,
        json={
            "birim": "GUVENLIK",
            "tur": "ARIZA",
            "konu": "Marka model denemesi",
            "customer_id": lok.account_id,
            "talep_kanali": "ELDEN",
            "iletisim_ad": "Getiren Kişi",
            "iletisim_telefon": "+905321112233",
            "seriler": ["MM-A", "MM-B", "MM-C"],
            "cihaz_bilgileri": [
                {"seri_no": "MM-A", "marka": "Smiths", "model": "HI-SCAN 6040"},
                # Listede olmayan: "Diğer" ile elle yazılmış.
                {"seri_no": "MM-B", "marka": "  Yerli Üretici ", "model": "YU-100"},
            ],
        },
    )
    assert r.status_code == 201, r.text
    so = r.json()
    cihaz = {c["seri_no"]: c for c in so["seriler"]}
    assert (cihaz["MM-A"]["marka"], cihaz["MM-A"]["model"]) == ("Smiths", "HI-SCAN 6040")
    assert (cihaz["MM-B"]["marka"], cihaz["MM-B"]["model"]) == ("Yerli Üretici", "YU-100")
    assert cihaz["MM-C"]["marka"] is None

    # Sonradan düzenleme ve silme.
    r = await client.patch(
        f"{IS}/{so['id']}/cihazlar/{cihaz['MM-C']['id']}", json={"marka": "Rapiscan", "model": None}
    )
    assert r.status_code == 200, r.text
    assert r.json()["marka"] == "Rapiscan" and r.json()["model"] is None

    # Uzunluk sınırı (kütükle aynı).
    r = await client.patch(
        f"{IS}/{so['id']}/cihazlar/{cihaz['MM-C']['id']}", json={"marka": "x" * 61}
    )
    assert r.status_code == 422

    # Onarım fişine marka/model basılır.
    from app.clock import RealClock
    from app.services.teknik_servis import servis_fisleri

    is_ = await db.get(ServiceOrder, so["id"])
    b = await servis_fisleri.baglam(db, is_, "onarim", fiyatli=False, clock=RealClock())
    fis = {c["seri_no"]: c for c in b["s"]["cihazlar"]}
    assert fis["MM-A"]["marka_model"] == "Smiths HI-SCAN 6040"
    assert fis["MM-C"]["marka_model"] == "Rapiscan"
