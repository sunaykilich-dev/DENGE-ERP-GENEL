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

    # Otomatik tayin yok (2026-12-03): açan kişi açarken ya da sonra tayin eder.
    assert (await client.get(f"{IS}/{so['id']}/ekip")).json() == []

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


async def test_guvenlik_bakiminda_cihaz_basina_bakim_formu(
    client, db, kisiler, lokasyon_ac
) -> None:
    """Açılıştaki kartlar → cihaz satırı + Servis Bakım Formu; form no otomatik;
    form eksikken kapanış kancası engeller; "aynı modele uygula" 2 cihazı doldurur."""
    from app.services.teknik_servis import servis_bakim_formu as sbf

    lok = await lokasyon_ac()
    await giris(client, "bop")
    r = await client.post(
        IS,
        json=_bakim(
            lok.account_id,
            cihaz_gruplari=[],
            serisiz_cihazlar=[
                {"marka": "CEIA", "model": "HI-PE", "notlar": "Giriş kapısı"},
                {"marka": "CEIA", "model": "HI-PE"},
                {"marka": "POWERGUARD", "model": "100100 PLUS"},
            ],
        ),
    )
    assert r.status_code == 201, r.text
    so = (await client.get(f"{IS}/{r.json()['id']}")).json()
    assert "form_no" not in so  # 2026-12-04: ayrı form numarası yok (iş emri no)
    cihazlar = so["seriler"]
    assert [c["bakim_formu"]["sablon"] for c in cihazlar] == [
        "KAPI_DEDEKTORU",
        "KAPI_DEDEKTORU",
        "XRAY",
    ]
    assert cihazlar[0]["notlar"] == "Giriş kapısı"
    assert not any(c["bakim_formu_tamam"] for c in cihazlar)

    is_ = await db.get(ServiceOrder, so["id"])
    with pytest.raises(ServisHatasi):
        await sbf.kapanis_dogrula(db, is_, "TAMAMLANDI", "sonuc")

    # Kapı dedektörü: tümü uygun + aynı modele uygula → iki cihaz dolar; seri de girilir.
    kapi = {m.kod: {"sonuc": "UYGUN"} for m in sbf.SABLONLAR["KAPI_DEDEKTORU"]}
    url = f"{IS}/{so['id']}/cihazlar"
    r = await client.put(
        f"{url}/{cihazlar[0]['id']}/bakim-formu",
        json={"sablon": "KAPI_DEDEKTORU", "maddeler": kapi, "seri_no": "PG-1", "ayni_modele": True},
    )
    assert r.status_code == 200, r.text
    assert len(r.json()["yazilan"]) == 2 and r.json()["tamam"]
    # X-Ray: ölçüm maddesi değersiz → eksik; değerle tamam.
    xray = {m.kod: {"sonuc": "UYGUN"} for m in sbf.SABLONLAR["XRAY"]}
    r = await client.put(
        f"{url}/{cihazlar[2]['id']}/bakim-formu", json={"sablon": "XRAY", "maddeler": xray}
    )
    assert r.status_code == 200 and r.json()["tamam"] is False
    for m in sbf.SABLONLAR["XRAY"]:
        if m.olcum:  # voltaj/besleme dahil bütün ölçümler zorunlu
            xray[m.kod]["deger"] = "230 V" if m.kod != "X07F" else "140 kV / 0.7 mA"
    r = await client.put(
        f"{url}/{cihazlar[2]['id']}/bakim-formu", json={"sablon": "XRAY", "maddeler": xray}
    )
    assert r.json()["tamam"] is True
    # Bilinmeyen madde 400.
    r = await client.put(
        f"{url}/{cihazlar[2]['id']}/bakim-formu",
        json={"sablon": "XRAY", "maddeler": {"YOK": {"sonuc": "UYGUN"}}},
    )
    assert r.status_code == 400
    await db.refresh(is_)
    await sbf.kapanis_dogrula(db, is_, "TAMAMLANDI", "sonuc")

    # Güvenlik dışı birimde form ve form no yok.
    await birimli_haberlesme(client, db, lok)


async def birimli_haberlesme(client, db, lok) -> None:
    from app.models import User
    from app.models.rbac import UserUnit

    kisi = await db.scalar(select(User).where(User.username == "bop"))
    db.add(UserUnit(user_id=kisi.id, birim="HABERLESME", is_primary=False))
    await db.commit()
    r = await client.post(
        IS,
        json=_bakim(
            lok.account_id,
            birim="HABERLESME",
            nitelikler=["BAKIM"],
            cihaz_gruplari=[],
            serisiz_cihazlar=[{"marka": "HYTERA", "model": "PD785"}],
        ),
    )
    if r.status_code != 201:  # Haberleşme nitelik kuralları değişirse test bunu söylesin
        raise AssertionError(r.text)
    so = (await client.get(f"{IS}/{r.json()['id']}")).json()
    assert so["seriler"][0]["bakim_formu"] is None


async def test_toplu_bakim_her_cihaza_ayri_is_ve_tayin(client, db, kisiler, lokasyon_ac) -> None:
    """Güvenlik toplu bakım: marka/model + adet → cihaz başına AYRI iş emri;
    açan kişi (planlama yetkisi yok) açarken takım liderine tayin eder.
    Kapı dedektöründe kapanışta seri şartı yok, X-Ray'de var."""
    from app.services.teknik_servis import cihaz_notlari
    from app.services.teknik_servis import servis_bakim_formu as sbf

    lok = await lokasyon_ac()
    await giris(client, "bop")
    adaylar = (await client.get(f"{IS}/toplu-bakim/tayin-adaylari")).json()
    assert adaylar[0]["id"] == kisiler["lider"].id and adaylar[0]["takim_lideri"] is True
    govde = _bakim(
        lok.account_id,
        cihaz_gruplari=[],
        gruplar=[
            {"marka": "CEIA", "model": "HI-PE", "adet": 3, "notlar": ["Ana giriş", None, "Arka"]},
            {"marka": "RAPISCAN", "model": "620DV", "adet": 2},
        ],
        atamalar=[{"user_id": kisiler["lider"].id, "rol": "SEF", "is_lead": False}],
    )
    r = await client.post(f"{IS}/toplu-bakim", json=govde)
    assert r.status_code == 201, r.text
    isler = r.json()["isler"]
    assert r.json()["adet"] == 5 and len({i["so_no"] for i in isler}) == 5
    detaylar = [(await client.get(f"{IS}/{i['id']}")).json() for i in isler]
    assert all(len(d["seriler"]) == 1 for d in detaylar)
    assert [d["seriler"][0]["bakim_formu"]["sablon"] for d in detaylar] == [
        "KAPI_DEDEKTORU"
    ] * 3 + ["XRAY"] * 2
    assert detaylar[0]["seriler"][0]["notlar"] == "Ana giriş"
    assert "CEIA HI-PE (1/3)" in detaylar[0]["konu"]
    for d in detaylar:
        ekip = (await client.get(f"{IS}/{d['id']}/ekip")).json()
        assert [e["user_id"] for e in ekip] == [kisiler["lider"].id]

    # Kapı dedektörü: seri yok ama form tamam → kapanış kancaları geçer.
    kapi = detaylar[0]
    kapi_form = {m.kod: {"sonuc": "UYGUN"} for m in sbf.SABLONLAR["KAPI_DEDEKTORU"]}
    r = await client.put(
        f"{IS}/{kapi['id']}/cihazlar/{kapi['seriler'][0]['id']}/bakim-formu",
        json={"sablon": "KAPI_DEDEKTORU", "maddeler": kapi_form, "not": "Sağlam"},
    )
    assert r.status_code == 200 and r.json()["tamam"]
    is_ = await db.get(ServiceOrder, kapi["id"])
    await cihaz_notlari.kapanista_seri_dogrula(db, is_, "TAMAMLANDI", "sonuc")
    await sbf.kapanis_dogrula(db, is_, "TAMAMLANDI", "sonuc")
    # X-Ray: voltaj değeri boşsa form eksik; seri yoksa kapanış engellenir.
    xr = detaylar[3]
    xr_form = {m.kod: {"sonuc": "UYGUN", "deger": "x"} for m in sbf.SABLONLAR["XRAY"]}
    xr_form["X07A"] = {"sonuc": "UYGUN"}
    url = f"{IS}/{xr['id']}/cihazlar/{xr['seriler'][0]['id']}/bakim-formu"
    r = await client.put(url, json={"sablon": "XRAY", "maddeler": xr_form})
    assert r.json()["tamam"] is False
    xr_form["X07A"]["deger"] = "228 V"
    r = await client.put(url, json={"sablon": "XRAY", "maddeler": xr_form})
    assert r.json()["tamam"] is True
    is_ = await db.get(ServiceOrder, xr["id"])
    with pytest.raises(ServisHatasi):
        await cihaz_notlari.kapanista_seri_dogrula(db, is_, "TAMAMLANDI", "sonuc")

    # Güvenlik dışı ya da Bakım dışı toplu açılış 400.
    r = await client.post(f"{IS}/toplu-bakim", json={**govde, "tur": "ARIZA"})
    assert r.status_code == 400

    # Ayrı bakım açılış ekranı: yalnız cari + konu + gruplar (talep eden yok).
    # El dedektörü formsuz: ne madde formu ne seri şartı; kapanış kancaları geçer.
    katalog = (await client.get(f"{IS}/toplu-bakim/katalog")).json()
    assert {"kod": "EL_DEDEKTORU", "ad": "El dedektörü", "formlu": False} in katalog["turler"]
    assert {"tur": "XRAY", "marka": "POWERGUARD", "model": "100100 PLUS"} in katalog["modeller"]
    # 2026-12-22: GARRETT, CEIA ve HIKVISION servis ve bakım formunda seçilir.
    turler = {(m["marka"], m["tur"]) for m in katalog["modeller"]}
    assert {
        ("GARRETT", "KAPI_DEDEKTORU"), ("GARRETT", "EL_DEDEKTORU"),
        ("CEIA", "KAPI_DEDEKTORU"), ("CEIA", "EL_DEDEKTORU"),
        ("HIKVISION", "KAPI_DEDEKTORU"), ("HIKVISION", "XRAY"),
    } <= turler  # fmt: skip
    uclu = [(m["tur"], m["marka"], m["model"]) for m in katalog["modeller"]]
    assert len(uclu) == len(set(uclu))
    r = await client.post(
        f"{IS}/toplu-bakim",
        json={
            "customer_id": lok.account_id,
            "konu": "Aralık 2026 periyodik bakım",
            "gruplar": [
                {"cihaz_turu": "EL_DEDEKTORU", "marka": "POWERGUARD", "model": "PD-900", "adet": 1},
                {"cihaz_turu": "XRAY", "marka": "POWERGUARD", "model": "100100 PLUS", "adet": 1},
            ],
        },
    )
    assert r.status_code == 201, r.text
    el, xr2 = [(await client.get(f"{IS}/{i['id']}")).json() for i in r.json()["isler"]]
    assert el["seriler"][0]["bakim_formu"]["sablon"] is None
    assert el["seriler"][0]["bakim_formu"]["cihaz_turu"] == "EL_DEDEKTORU"
    assert el["seriler"][0]["bakim_formu_tamam"] is True
    assert xr2["seriler"][0]["bakim_formu"]["sablon"] == "XRAY"
    is_el = await db.get(ServiceOrder, el["id"])
    await cihaz_notlari.kapanista_seri_dogrula(db, is_el, "TAMAMLANDI", "sonuc")
    await sbf.kapanis_dogrula(db, is_el, "TAMAMLANDI", "sonuc")
