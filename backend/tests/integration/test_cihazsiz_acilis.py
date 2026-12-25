"""Açılışta cihaz, marka ve model zorunlu değil (2026-12-25 sahip kararı)."""

import pytest
from servis_yardimci import acilis, giris, musteri, tazele, teknisyen

from app.models import ServiceOrderSerial

pytestmark = [pytest.mark.integration, pytest.mark.seri_okutma]

IS = "/api/teknik-servis/isler"


async def test_cihazsiz_ve_marka_modelsiz_is_acilir(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("sef_c1", "SERVIS_SEF", ["GUVENLIK"])
    hesap = await musteri(db)
    await giris(client, "sef_c1")
    r = await client.post(IS, json=acilis(hesap))
    assert r.status_code == 201, r.text
    assert r.json()["seriler"] == []
    # Yalnız notu olan, markasız/modelsiz cihaz kartı da kaydolur.
    r = await client.post(
        IS, json=acilis(hesap, serisiz_cihazlar=[{"notlar": "Binanın jeneratörü"}])
    )
    assert r.status_code == 201, r.text
    (satir,) = r.json()["seriler"]
    assert satir["marka"] is None and satir["model"] is None


async def test_cihazsiz_is_telefonla_tamamlanir(client, db, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("sef_c2", "SERVIS_SEF", ["GUVENLIK"])
    hesap = await musteri(db)
    await giris(client, "sef_c2")
    so_id = (await client.post(IS, json=acilis(hesap))).json()["id"]
    r = await client.post(
        f"{IS}/{so_id}/sonuc",
        json={
            "sonuc": "COZULDU",
            "cozum_kanali": "TELEFON",
            "yapilan_islem": "Telefonda çözüldü",
            "sure_eksik_onay": True,
        },
    )
    assert r.status_code == 200, r.text


SONUC = {
    "sonuc": "COZULDU",
    "cozum_kanali": "YERINDE",
    "yapilan_islem": "Jeneratör onarıldı",
    "sure_eksik_onay": True,
}


@pytest.mark.parametrize("satir", [None, {"notlar": "Binanın jeneratörü"}])
async def test_cihazsiz_is_sahada_serisiz_tamamlanir_ve_kapanir(
    client, db, birimli_kullanici_ac, servis_isi_ac, satir
) -> None:
    tek = await teknisyen(birimli_kullanici_ac, "tek_c3")
    await birimli_kullanici_ac("mud_c3", "SERVIS_YONETICI", ["GUVENLIK"])
    so = await servis_isi_ac(durum="SAHADA", atananlar=[tek], seri=None)
    so_id = so.id
    if satir:
        db.add(ServiceOrderSerial(service_order_id=so_id, **satir))
        await db.commit()
    await giris(client, "tek_c3")
    d = (await client.get(f"{IS}/{so_id}")).json()
    assert d["cihazsiz"] is True and d["seri_okutma_zorunlu"] is False
    r = await client.post(f"{IS}/{so_id}/sonuc", json=SONUC)
    assert r.status_code == 200 and r.json()["status"] == "TAMAMLANDI", r.text
    await giris(client, "mud_c3")
    r = await client.post(f"{IS}/{so_id}/kapat", json={})
    assert r.status_code == 200, r.text
    assert (await tazele(db, so)).status == "KAPATILDI"


@pytest.mark.parametrize(
    "satir", [{"marka": "Garrett"}, {"cihaz_tipi": "X-Ray"}, {"seri_no": "SN-1"}]
)
async def test_cihazli_iste_seri_sarti_surer(
    client, db, birimli_kullanici_ac, servis_isi_ac, satir
) -> None:
    tek = await teknisyen(birimli_kullanici_ac, "tek_c4")
    so_id = (await servis_isi_ac(durum="SAHADA", atananlar=[tek], seri=None)).id
    db.add(ServiceOrderSerial(service_order_id=so_id, **satir))
    await db.commit()
    await giris(client, "tek_c4")
    d = (await client.get(f"{IS}/{so_id}")).json()
    assert d["cihazsiz"] is False and d["seri_okutma_zorunlu"] is True
    r = await client.post(f"{IS}/{so_id}/sonuc", json=SONUC)
    assert r.status_code in (400, 409) and "seri" in r.json()["detail"], r.text
