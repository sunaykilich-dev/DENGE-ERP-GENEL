"""`depo.tanim` (2026-12-21; migration fdr000000002): alt depo açma `sistem.ayar`
vermeden. Saha ve Operasyon Takım Lideri bu izinle yalnız kendi biriminde alt
stok açar/düzenler; lokasyon tanımlayamaz, Parametreler'e giremez.
"""

import pytest
from kiralama_ortak import istemci
from sqlalchemy import delete, select

from app.models import DepoLokasyonu, UserUnit
from app.permissions import permissions_of

pytestmark = pytest.mark.integration

API = "/api/alt-stoklar"


@pytest.fixture(autouse=True)
async def _ek_lokasyonlari_temizle(client, db):
    await db.execute(delete(DepoLokasyonu).where(DepoLokasyonu.kod.not_in(("KBK", "SRF", "YLV"))))
    await db.commit()


def test_izin_yalniz_liderde() -> None:
    assert "depo.tanim" in permissions_of("SAHA_OPERASYON_LIDERI")
    assert "sistem.ayar" not in permissions_of("SAHA_OPERASYON_LIDERI")
    assert "depo.tanim" not in permissions_of("SERVIS_SEF")
    assert "depo.tanim" not in permissions_of("SERVIS_OPERASYON")


async def test_lider_kendi_biriminde_alt_stok_acar(client, db, kullanici_ac) -> None:
    u = await kullanici_ac("dt_lider", "SAHA_OPERASYON_LIDERI")
    db.add(UserUnit(user_id=u.id, birim="HABERLESME", is_primary=True))
    s = await kullanici_ac("dt_sef", "SERVIS_SEF")
    db.add(UserUnit(user_id=s.id, birim="HABERLESME", is_primary=True))
    await db.commit()
    lider = await istemci("dt_lider")
    sef = await istemci("dt_sef")
    kbk = await db.scalar(select(DepoLokasyonu).where(DepoLokasyonu.kod == "KBK"))
    govde = {"lokasyon_id": kbk.id, "amac": "SATIS"}
    try:
        # Lokasyon tanımı yine sistem.ayar.
        r = await lider.post(f"{API}/lokasyonlar", json={"kod": "DTX", "ad": "X"})
        assert r.status_code == 403

        # Kendi birimi: açılır ve düzenlenir.
        r = await lider.post(
            API, json={**govde, "birim": "HABERLESME", "code": "DT-HAB-SAT", "name": "Hab. alt"}
        )
        assert r.status_code == 201, r.text
        depo_id = r.json()["id"]
        r = await lider.patch(f"{API}/{depo_id}", json={"name": "Haberleşme alt depo"})
        assert r.status_code == 200, r.text
        assert r.json()["name"] == "Haberleşme alt depo"

        # Başka birim: açılamaz.
        r = await lider.post(
            API, json={**govde, "birim": "GUVENLIK", "code": "DT-GUV-SAT", "name": "Güvenlik alt"}
        )
        assert r.status_code == 403

        # İzni olmayan şef açamaz.
        r = await sef.post(
            API, json={**govde, "birim": "HABERLESME", "code": "DT-HAB-2", "name": "x"}
        )
        assert r.status_code == 403
    finally:
        await lider.aclose()
        await sef.aclose()
