"""Açılışta cihaz, marka ve model zorunlu değil (2026-12-25 sahip kararı)."""

import pytest
from servis_yardimci import acilis, giris, musteri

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
