"""Depo lokasyonu ve alt stok (KARARLAR 2026-12-11 K1–K5, K9; fdi000000001).

- Lokasyonlar migration ile gelir (KBK merkez, SRF, YLV); yeri verilmeyen
  depo merkeze, araç deposu hiçbir lokasyona bağlanmaz.
- Amaç verilmezse eski bayraklardan türetilir; çelişki şemada reddedilir.
- Görünürlük tek kural: satış `cihaz.gor`, kiralık `kiralama.gor` + birim,
  servis parça `parca.gor` + depo kapsamı; bariyeri yalnız şef ve üstü ile
  kiralama ekibi görür (ATÖLYE görmez).
"""

import pytest
from kiralama_ortak import URL, depo_ac, istemci, kiralik_urun_ac, stok_gir
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import DepoLokasyonu, StockMovement, UserUnit, Warehouse

pytestmark = pytest.mark.integration

API = "/api/alt-stoklar"


@pytest.fixture(autouse=True)
async def _ek_lokasyonlari_temizle(client, db):
    """Lokasyon tablosu kullanıcıya bağlı değil, testler arası TRUNCATE'e girmez
    (migration'ın KBK/SRF/YLV satırları kalsın); testin açtıkları silinir."""
    from sqlalchemy import delete

    await db.execute(delete(DepoLokasyonu).where(DepoLokasyonu.kod.not_in(("KBK", "SRF", "YLV"))))
    await db.commit()


async def _lok(db, kod: str) -> DepoLokasyonu:
    return await db.scalar(select(DepoLokasyonu).where(DepoLokasyonu.kod == kod))


async def _kullanici(db, kullanici_ac, ad: str, rol: str, birim: str | None = None):
    u = await kullanici_ac(ad, rol)
    if birim:
        db.add(UserUnit(user_id=u.id, birim=birim, is_primary=True))
        await db.commit()
    return await istemci(ad)


async def _kodlar(ist, **params) -> set[str]:
    r = await ist.get(API, params=params)
    assert r.status_code == 200, r.text
    return {d["code"] for d in r.json()}


async def test_lokasyonlar_migrationdan_gelir_ve_depo_merkeze_baglanir(client, db) -> None:
    kbk, srf, ylv = [await _lok(db, k) for k in ("KBK", "SRF", "YLV")]
    assert kbk.merkez and not srf.merkez and not ylv.merkez
    satis = await depo_ac(db, "T-SATIS", birim="HABERLESME", kiralama=False)
    kiralik = await depo_ac(db, "T-KIR", birim="BARIYER")
    servis = await depo_ac(db, "T-SRV", birim="GUVENLIK", kiralama=False, servis=True)
    assert (satis.amac, kiralik.amac, servis.amac) == ("SATIS", "KIRALIK", "SERVIS_PARCA")
    assert {satis.lokasyon_id, kiralik.lokasyon_id, servis.lokasyon_id} == {kbk.id}
    arac = Warehouse(
        code="T-ARAC", name="Araç", birim="GUVENLIK", servis_deposu=True, location_type="TEKNISYEN"
    )
    db.add(arac)
    await db.commit()
    assert arac.lokasyon_id is None and arac.amac == "SERVIS_PARCA"


async def test_amac_bayraklari_yazar_celiski_reddedilir(client, db) -> None:
    ikinci = Warehouse(code="T-2EL", name="İkinci el", birim="GUVENLIK", amac="IKINCI_EL")
    db.add(ikinci)
    await db.commit()
    assert ikinci.kiralama_deposu and ikinci.ikinci_el and not ikinci.servis_deposu
    db.add(Warehouse(code="T-BOZUK", name="Çelişki", amac="DEMO", kiralama_deposu=True))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()


async def test_gorunurluk_tek_kural_ve_bariyer(client, db, kullanici_ac) -> None:
    await depo_ac(db, "S-TLK", birim="HABERLESME", kiralama=False)
    await depo_ac(db, "K-GUV", birim="GUVENLIK")
    await depo_ac(db, "K-BAR", birim="BARIYER")
    await depo_ac(db, "P-GUV", birim="GUVENLIK", kiralama=False, servis=True)
    await depo_ac(db, "P-HAB", birim="HABERLESME", kiralama=False, servis=True)

    yonetici = await _kullanici(db, kullanici_ac, "ast_yon", "SERVIS_YONETICI")
    atolye = await _kullanici(db, kullanici_ac, "ast_atl", "ATOLYE", "GUVENLIK")
    kdepo = await _kullanici(db, kullanici_ac, "ast_kdp", "KIRALAMA_DEPO", "GUVENLIK")
    sef = await _kullanici(db, kullanici_ac, "ast_sef", "SERVIS_SEF", "GUVENLIK")
    tekn = await _kullanici(db, kullanici_ac, "ast_tek", "SERVIS_TEKNISYEN", "HABERLESME")
    depocu = await _kullanici(db, kullanici_ac, "ast_dep", "DEPO")
    try:
        assert {"K-GUV", "K-BAR", "P-GUV", "P-HAB"} <= await _kodlar(yonetici)
        # ATÖLYE yalnız görür: güvenlik kiralığı evet, bariyer hayır (K5). Satış
        # deposu `cihaz.gor` ile görünür (şirket süzgeci bu testte kapalı).
        assert await _kodlar(atolye) == {"S-TLK", "K-GUV", "P-GUV"}
        # Kiralama ekibi ve şef bariyeri görür (havuz GUVENLIK+BARIYER).
        assert {"K-GUV", "K-BAR"} <= await _kodlar(kdepo)
        assert {"K-GUV", "K-BAR", "P-GUV"} <= await _kodlar(sef)
        assert "P-HAB" not in await _kodlar(sef)
        assert await _kodlar(tekn) == {"S-TLK", "P-HAB"}
        satis = await _kodlar(depocu)
        assert "S-TLK" in satis and not satis & {"K-GUV", "K-BAR", "P-GUV"}
        # Kiralık ekranının depo seçicisi de aynı kuralı izler.
        r = await atolye.get(f"{URL}/depolar")
        assert r.status_code == 200, r.text
        assert {d["code"] for d in r.json()} == {"K-GUV"}
    finally:
        for i in (yonetici, atolye, kdepo, sef, tekn, depocu):
            await i.aclose()


async def test_atolye_bariyer_envanterini_gormez(client, db, kullanici_ac) -> None:
    kdepo = await _kullanici(db, kullanici_ac, "ast_kd2", "KIRALAMA_DEPO", "BARIYER")
    atolye = await _kullanici(db, kullanici_ac, "ast_at2", "ATOLYE", "GUVENLIK")
    try:
        depo = await depo_ac(db, "K-BAR2", birim="BARIYER")
        bariyer = await kiralik_urun_ac(db, "AKORDIYON", seri=False, birim="BARIYER")
        await stok_gir(kdepo, bariyer, depo, adet=10)
        r = await kdepo.get(f"{URL}/envanter/bakiyeler")
        assert r.status_code == 200, r.text
        assert any(s["product_id"] == bariyer.id for s in r.json())
        r = await atolye.get(f"{URL}/envanter/bakiyeler")
        assert r.status_code == 200, r.text
        assert not any(s["product_id"] == bariyer.id for s in r.json())
    finally:
        await kdepo.aclose()
        await atolye.aclose()


async def test_lokasyon_ve_alt_stok_tanimi(client, db, kullanici_ac) -> None:
    await kullanici_ac("ast_adm", "ADMIN")
    adm = await istemci("ast_adm")
    okur = await _kullanici(db, kullanici_ac, "ast_ok", "SERVIS_YONETICI")
    try:
        r = await adm.post(f"{API}/lokasyonlar", json={"kod": "gbz", "ad": "Gebze"})
        assert r.status_code == 201, r.text
        gbz = r.json()
        assert gbz["kod"] == "GBZ" and not gbz["merkez"]
        r = await adm.post(f"{API}/lokasyonlar", json={"kod": "GBZ", "ad": "Gebze 2"})
        assert r.status_code == 409
        kbk = await _lok(db, "KBK")
        r = await adm.patch(f"{API}/lokasyonlar/{kbk.id}", json={"is_active": False})
        assert r.status_code == 400
        # sistem.ayar olmadan tanım yok.
        r = await okur.post(f"{API}/lokasyonlar", json={"kod": "X", "ad": "X"})
        assert r.status_code == 403

        # Mobilite'de yalnız Satış/Demo (K9).
        govde = {"lokasyon_id": gbz["id"], "birim": "MOBILITE", "amac": "KIRALIK"}
        r = await adm.post(API, json={**govde, "code": "GBZ-MOB-KRL", "name": "x"})
        assert r.status_code == 400
        r = await adm.post(
            API,
            json={**govde, "amac": "DEMO", "code": "GBZ-MOB-DEMO", "name": "Gebze Mobilite Demo"},
        )
        assert r.status_code == 201, r.text
        assert r.json()["amac"] == "DEMO" and r.json()["lokasyon"]["kod"] == "GBZ"

        r = await adm.post(
            API,
            json={
                "lokasyon_id": gbz["id"],
                "birim": "BARIYER",
                "amac": "KIRALIK",
                "code": "GBZ-KRL-BAR",
                "name": "Gebze Bariyer",
            },
        )
        assert r.status_code == 201, r.text
        kb = r.json()
        depo = await db.get(Warehouse, kb["id"])
        assert depo.kiralama_deposu and not depo.servis_deposu
        assert kb["sirket"] == "ELEKTRONIK"

        # Hareketi olmayan alt stok başka lokasyona alınabilir; olanı alınamaz.
        r = await adm.patch(f"{API}/{kb['id']}", json={"lokasyon_id": kbk.id})
        assert r.status_code == 200, r.text
        satis = await depo_ac(db, "GBZ-SAT", birim="GUVENLIK", kiralama=False)
        bariyer = await kiralik_urun_ac(db, "B-SAT", seri=False, birim="BARIYER")
        db.add(StockMovement(product_id=bariyer.id, warehouse_id=satis.id, qty=3, reason="GIRIS"))
        await db.commit()
        r = await adm.patch(f"{API}/{satis.id}", json={"lokasyon_id": gbz["id"]})
        assert r.status_code == 409
        r = await adm.patch(f"{API}/{satis.id}", json={"name": "Gebze Satış", "is_active": False})
        assert r.status_code == 200 and r.json()["is_active"] is False
        assert "GBZ-SAT" not in await _kodlar(adm)
        assert "GBZ-SAT" in await _kodlar(adm, pasifler="true")
    finally:
        await adm.aclose()
        await okur.aclose()


@pytest.mark.sirket_ayrimi
async def test_gorunurluk_sirket_bazli_istisna_yok(client, db, kullanici_ac) -> None:
    """K4: Telekom seçiliyken Elektronik'in bariyer ve satış stoğu görünmez."""
    from app.models import KullaniciSirketi

    await depo_ac(db, "S-TLK", birim="HABERLESME", kiralama=False)
    await depo_ac(db, "S-ELK", birim="GUVENLIK", kiralama=False)
    await depo_ac(db, "K-BAR", birim="BARIYER")
    await depo_ac(db, "K-HAB", birim="HABERLESME")
    u = await kullanici_ac("ast_sir", "SERVIS_YONETICI")
    for s in ("TELEKOM", "ELEKTRONIK"):
        db.add(KullaniciSirketi(user_id=u.id, sirket_kod=s))
    await db.commit()
    ist = await istemci("ast_sir")
    try:
        r = await ist.put("/api/oturum/aktif-sirket", json={"kod": "TELEKOM"})
        assert r.status_code == 200, r.text
        assert await _kodlar(ist) == {"S-TLK", "K-HAB"}
        r = await ist.put("/api/oturum/aktif-sirket", json={"kod": "ELEKTRONIK"})
        assert r.status_code == 200, r.text
        assert await _kodlar(ist) == {"S-ELK", "K-BAR"}
    finally:
        await ist.aclose()
