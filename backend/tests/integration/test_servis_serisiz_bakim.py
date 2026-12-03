"""Toplu bakım: serisiz cihaz satırları, kapanışta seri zorunlu, lider tayini, ay sonu uyarısı.

2026-12-03 sahip kararları:
- Marka/model + adet → o kadar "seri girilmedi" cihaz satırı (ör. 20 + 30).
- Seri sonradan Cihaz bilgisi'nden girilir/düzeltilir; satırın bilgisi korunur.
- Serisi girilmemiş cihaz varken iş TAMAMLANDI/KAPATILDI olamaz.
- Bakım işi açanın yöneticisine (takım lideri) tayin edilir.
- Bakım ay içinde uyarı vermez; ay sonuna 10 gün kala "Tarihi yaklaşan bakım".
"""

from datetime import UTC, datetime, timedelta

import pytest
from servis_yardimci import giris
from sqlalchemy import select

from app.clock import FakeClock
from app.models import ServiceOrder, User
from app.services.teknik_servis.kancalar import ServisHatasi

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


def _bakim(hesap_id: int, **kw) -> dict:
    govde = {
        "birim": "GUVENLIK",
        "tur": "PLANSIZ_BAKIM",
        "konu": "Kapı dedektörleri aylık bakım",
        "customer_id": hesap_id,
        "talep_kanali": "TELEFON",
        "iletisim_ad": "Tesis Sorumlusu",
        "iletisim_telefon": "+905321112233",
        "cihaz_gruplari": [
            {"marka": "POWERGUARD", "model": "5030A", "adet": 20},
            {"marka": "CEIA", "model": "HI-PE", "adet": 30},
        ],
    }
    govde.update(kw)
    return govde


@pytest.fixture
async def kisiler(birimli_kullanici_ac, db):
    """Birimin takım lideri = "Saha ve Operasyon Takım Lideri" rolü (2026-12-03)."""
    lider = await birimli_kullanici_ac(
        "blider", "SAHA_OPERASYON_LIDERI", ["GUVENLIK"], saha_rolu="SEF"
    )
    op = await birimli_kullanici_ac("bop", "SERVIS_OPERASYON", ["GUVENLIK"])
    return {"lider": lider, "op": op}


async def test_toplu_serisiz_cihaz_seri_girisi_ve_kapanis(client, db, kisiler, lokasyon_ac) -> None:
    lok = await lokasyon_ac()
    await giris(client, "bop")
    r = await client.post(IS, json=_bakim(lok.account_id))
    assert r.status_code == 201, r.text
    so = r.json()
    assert len(so["seriler"]) == 50
    assert all(s["seri_no"] is None and s["seri_bekliyor"] for s in so["seriler"])
    assert sum(1 for s in so["seriler"] if s["marka"] == "POWERGUARD") == 20
    assert sum(1 for s in so["seriler"] if s["model"] == "HI-PE") == 30

    # Bakım, birimin takım liderine tayin edildi.
    ekip = (await client.get(f"{IS}/{so['id']}/ekip")).json()
    assert [e["user_id"] for e in ekip] == [kisiler["lider"].id]

    # Seri girilmemiş cihaz varken kapanış kancası engeller.
    from app.services.teknik_servis import cihaz_notlari

    is_ = await db.get(ServiceOrder, so["id"])
    with pytest.raises(ServisHatasi):
        await cihaz_notlari.kapanista_seri_dogrula(db, is_, "TAMAMLANDI", "sonuc")
    with pytest.raises(ServisHatasi):
        await cihaz_notlari.kapanista_seri_dogrula(db, is_, "KAPATILDI", "ekran")
    await cihaz_notlari.kapanista_seri_dogrula(db, is_, "BEKLEMEDE", "ekran")  # yalnız kapanış

    # Seri girilir: satır aynı kalır, marka/model korunur; aynı seri ikinci satıra 400.
    ilk, ikinci = so["seriler"][0], so["seriler"][1]
    url = f"{IS}/{so['id']}/cihazlar"
    r = await client.patch(f"{url}/{ilk['id']}", json={"seri_no": " PG-001 ", "notlar": "Sağlam"})
    assert r.status_code == 200, r.text
    assert r.json()["seri_no"] == "PG-001" and r.json()["marka"] == "POWERGUARD"
    assert r.json()["id"] == ilk["id"] and r.json()["notlar"] == "Sağlam"
    r = await client.patch(f"{url}/{ikinci['id']}", json={"seri_no": "pg-001"})
    assert r.status_code == 400, r.text
    r = await client.patch(f"{url}/{ikinci['id']}", json={"seri_no": "  "})
    assert r.status_code == 400, r.text
    # Rastgele girilen seri düzeltilir (eski → yeni geçmişe).
    r = await client.patch(f"{url}/{ilk['id']}", json={"seri_no": "PG-001-GERCEK"})
    assert r.status_code == 200 and r.json()["seri_no"] == "PG-001-GERCEK"
    olaylar = (await client.get(f"{IS}/{so['id']}/gecmis")).json()
    assert any("PG-001 → PG-001-GERCEK" in (o.get("ozet") or "") for o in olaylar)

    # Seri eşitleme (PUT seriler) serisiz satırları silmez.
    r = await client.put(f"{IS}/{so['id']}/seriler", json={"seriler": ["PG-001-GERCEK", "EK-1"]})
    assert r.status_code == 200, r.text
    detay = (await client.get(f"{IS}/{so['id']}")).json()
    assert len(detay["seriler"]) == 51
    assert sum(1 for s in detay["seriler"] if s["seri_no"] is None) == 49

    # Bütün seriler girilince kapanış kancası geçer.
    for i, s in enumerate(x for x in detay["seriler"] if x["seri_no"] is None):
        r = await client.patch(f"{url}/{s['id']}", json={"seri_no": f"SN-{i:03d}"})
        assert r.status_code == 200, r.text
    await db.refresh(is_)
    await cihaz_notlari.kapanista_seri_dogrula(db, is_, "TAMAMLANDI", "sonuc")


async def test_seri_zorunlu_turde_grup_ve_lidersiz_acilis(
    client, db, birimli_kullanici_ac, lokasyon_ac
) -> None:
    await birimli_kullanici_ac("bop2", "SERVIS_OPERASYON", ["GUVENLIK"])
    lok = await lokasyon_ac()
    await giris(client, "bop2")
    # Marka/model boş grup 422; adet 0 → 422.
    r = await client.post(
        IS, json=_bakim(lok.account_id, cihaz_gruplari=[{"marka": "", "model": "X", "adet": 2}])
    )
    assert r.status_code == 422
    r = await client.post(
        IS, json=_bakim(lok.account_id, cihaz_gruplari=[{"marka": "A", "model": "B", "adet": 0}])
    )
    assert r.status_code == 422
    # Birimde takım lideri yok: iş açılır, tayin bekler.
    r = await client.post(
        IS, json=_bakim(lok.account_id, cihaz_gruplari=[{"marka": "A", "model": "B", "adet": 2}])
    )
    assert r.status_code == 201, r.text
    assert (await client.get(f"{IS}/{r.json()['id']}/ekip")).json() == []


async def test_bakim_ay_sonu_uyarisi(client, db, kisiler, lokasyon_ac) -> None:
    from app.services.teknik_servis import panel
    from app.services.teknik_servis.yerel_zaman import YEREL

    lok = await lokasyon_ac()
    await giris(client, "bop")
    r = await client.post(IS, json=_bakim(lok.account_id, cihaz_gruplari=[]))
    assert r.status_code == 201, r.text
    so = await db.get(ServiceOrder, r.json()["id"])
    # Bakımda SLA damgası yok (ay sonu kuralı).
    assert so.sla_policy_id is None
    lider = await db.scalar(select(User).where(User.username == "blider"))
    yerel = so.created_at.astimezone(YEREL)
    ay_sonu = (yerel.replace(day=28) + timedelta(days=4)).replace(day=1)  # gelecek ayın 1'i

    async def say(an: datetime) -> tuple[int, int]:
        saat = FakeClock(an.astimezone(UTC))
        return (
            await panel.kpi_sayisi(db, "bakim_ayi_yaklasan", lider, saat),
            await panel.kpi_sayisi(db, "bakim_ayi_gecen", lider, saat),
        )

    # Ay sonuna 10 günden fazla varken uyarı yok (açılış ayın ilk 20 günündeyse sınanır).
    if (ay_sonu - yerel).days > 10:
        assert await say(yerel) == (0, 0)
    assert await say(ay_sonu - timedelta(days=5)) == (1, 0)
    assert await say(ay_sonu + timedelta(days=2)) == (0, 1)
