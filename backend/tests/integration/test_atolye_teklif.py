"""Atölye teklif aşaması ve gönderim adımları (2026-12-11, "DENGE ERP GELİŞTİRME" belgesi).

Gerçek hikâye: BGA 2 telsiz gönderdi. Usta teşhiste gerekli parçaları girer;
operasyon uzmanı iki cihazı toplu seçip teklif oluşturur (kalemler seri no ile
gelir, tutarlar elle). Müşteri kabul edince kayıtlar onaylanır, usta teklifteki
adede kadar parçayı amir onayı olmadan ister; fazlası şef onayına düşer. Red
gelen teklifte cihaz onarılmadan iade olur. Onarım bitince operasyon gönderime
hazırlar, muhasebe irsaliye/fatura keser, cihaz gönderime hazır olur.
"""

import pytest
from atolye_yardimci import ONEK, detay, duzelt, gec, kabul_et, sef, teshis_et
from servis_yardimci import giris, musteri
from sqlalchemy import select

from app.models import Product, Quote, Warehouse, WorkshopRecord

pytestmark = pytest.mark.integration

PARCA = "/api/teknik-servis/parca"


async def _ortam(client, db, birimli_kullanici_ac):
    await sef(birimli_kullanici_ac)
    await birimli_kullanici_ac("atl_ops", "SERVIS_OPERASYON", ["HABERLESME"])
    await birimli_kullanici_ac("atl_usta", "ATOLYE", ["HABERLESME"])
    depo = Warehouse(
        code="SRV-HAB-T",
        name="Haberleşme Atölye Deposu",
        birim="HABERLESME",
        servis_deposu=True,
        location_type="BOLGE_DEPO",
    )
    urun = Product(
        code="YP-PTT", name="PTT buton", type="AKSESUAR", identity_kind="YOK", yedek_parca=True
    )
    db.add_all([depo, urun])
    await db.commit()
    hesap = await musteri(db)
    await giris(client, "atl_sef")
    so_ids = []
    for seri in ("SN-T1", "SN-T2"):
        so_id = (await kabul_et(client, hesap.id, seri=seri, project_name="BGA Proje"))["so_id"]
        await teshis_et(client, db, so_id, onay=False)
        await gec(client, so_id, "ONAY_BEKLIYOR")
        so_ids.append(so_id)
    return so_ids, urun, depo, hesap


async def _teklif(client, db, so_ids):
    await giris(client, "atl_ops")
    r = await client.post(f"{ONEK}/teklif-olustur", json={"so_ids": so_ids})
    assert r.status_code == 201, r.text
    return r.json()


async def _karar(client, db, quote_id, kabul: bool):
    t = await db.get(Quote, quote_id, populate_existing=True)
    t.status = "GONDERILDI"  # iç onay + e-posta gönderimi teklif testlerinde sınanır
    await db.commit()
    govde = {"kabul": kabul} if kabul else {"kabul": False, "red_nedeni": "Fiyat yüksek"}
    r = await client.post(f"/api/teklifler/{quote_id}/karar", json=govde)
    assert r.status_code == 200, r.text
    return r.json()


async def test_toplu_teklif_kabul_onaylar_ve_kota_icinde_talep_onaysiz(
    client, db, birimli_kullanici_ac
) -> None:
    so_ids, urun, depo, _ = await _ortam(client, db, birimli_kullanici_ac)
    r = await client.put(
        f"{ONEK}/{so_ids[0]}/gerekli-parcalar",
        json={"satirlar": [{"product_id": urun.id, "adet": 2}]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["gerekli_parcalar"][0]["adet"] == 2

    sonuc = await _teklif(client, db, so_ids)
    # Stok yok: atölye + ana depo uyarısı.
    assert any("YP-PTT" in u and "satın alma" in u for u in sonuc["uyarilar"])
    r = await client.get(f"/api/teklifler/{sonuc['quote_id']}")
    assert r.status_code == 200, r.text
    kalemler = r.json()["guncel"]["kalemler"]
    assert len(kalemler) == 3  # 2 işçilik + 1 parça
    assert all(k["service_order_id"] in so_ids for k in kalemler)
    assert any("SN-T1" in k["description"] and "BGA Proje" in k["description"] for k in kalemler)
    assert sonuc["quote_no"] in [
        t["quote_no"] for t in (await detay(client, so_ids[1]))["teklifler"]
    ]

    # Aynı cihaz ikinci teklife alınmaz.
    r = await client.post(f"{ONEK}/teklif-olustur", json={"so_ids": [so_ids[0]]})
    assert r.status_code == 409, r.text

    await _karar(client, db, sonuc["quote_id"], kabul=True)
    for so_id in so_ids:
        d = await detay(client, so_id)
        assert d["approval_decision"] == "ONAYLANDI" and d["approval_channel"] == "TEKLIF"

    # Usta onarıma başlar; teklifteki 2 adede kadar talep amir onayı istemez.
    await giris(client, "atl_usta")
    await gec(client, so_ids[0], "ONARIMDA")
    r = await client.post(
        f"{PARCA}/talepler",
        json={"service_order_id": so_ids[0], "product_id": urun.id, "adet": 2, "depo_id": depo.id},
    )
    assert r.status_code == 201, r.text
    assert r.json()["durum"] == "ACIK"
    # İkinci cihazın teklifinde bu parça yok → fazladan talep şef onayına düşer.
    await gec(client, so_ids[1], "ONARIMDA")
    r = await client.post(
        f"{PARCA}/talepler",
        json={"service_order_id": so_ids[1], "product_id": urun.id, "adet": 1, "depo_id": depo.id},
    )
    assert r.status_code == 201, r.text
    assert r.json()["durum"] == "ONAY_BEKLIYOR"


async def test_red_onarilmadan_iadeye_alir_ve_farkli_musteri_409(
    client, db, birimli_kullanici_ac
) -> None:
    so_ids, _, _, _ = await _ortam(client, db, birimli_kullanici_ac)
    baska = await musteri(db, "Başka Müşteri A.Ş.")
    await giris(client, "atl_sef")
    diger = (await kabul_et(client, baska.id, seri="SN-X9"))["so_id"]
    await teshis_et(client, db, diger, onay=False)
    await giris(client, "atl_ops")
    r = await client.post(f"{ONEK}/teklif-olustur", json={"so_ids": [so_ids[0], diger]})
    assert r.status_code == 409, r.text
    assert "aynı müşteri" in r.text

    sonuc = await _teklif(client, db, so_ids)
    await _karar(client, db, sonuc["quote_id"], kabul=False)
    for so_id in so_ids:
        k = await db.scalar(
            select(WorkshopRecord)
            .where(WorkshopRecord.service_order_id == so_id)
            .execution_options(populate_existing=True)
        )
        assert k.approval_decision == "REDDEDILDI"
        assert k.status == "ONARILMADAN_IADE"


async def test_onarim_bitti_irsaliye_fatura_gonderime_hazir(
    client, db, birimli_kullanici_ac, kullanici_ac
) -> None:
    await sef(birimli_kullanici_ac)
    await birimli_kullanici_ac("atl_ops", "SERVIS_OPERASYON", ["HABERLESME"])
    await kullanici_ac("muh", "MUHASEBE_DESTEK", "parola1234")
    hesap = await musteri(db)
    await giris(client, "atl_sef")
    so_id = (await kabul_et(client, hesap.id))["so_id"]
    await teshis_et(client, db, so_id)
    await gec(client, so_id, "ONARIMDA")
    await duzelt(client, so_id, repair_category="PARCA_DEGISIMI", repair_note="Buton")
    await gec(client, so_id, "TEST_KONTROL")
    await duzelt(client, so_id, test_result="GECTI")
    # Test sonrası doğrudan "gönderime hazır" yok: önce Onarım bitti.
    await gec(client, so_id, "TESLIME_HAZIR", 409)
    await gec(client, so_id, "ONARIM_BITTI")
    assert (await detay(client, so_id))["completed_at"] is not None

    await giris(client, "atl_ops")
    await gec(client, so_id, "IRSALIYE_FATURA")
    # İrsaliye/fatura hazır işaretini yalnız muhasebe verir.
    await gec(client, so_id, "TESLIME_HAZIR", 403)

    await giris(client, "muh")
    r = await client.get("/api/raporlar/uyarilar")
    assert r.status_code == 200, r.text
    kodlar = {u["kod"]: u["adet"] for u in r.json()["uyarilar"]}
    assert kodlar.get("atolye.irsaliye_fatura") == 1
    await gec(client, so_id, "TESLIME_HAZIR")
    assert (await detay(client, so_id))["status"] == "TESLIME_HAZIR"


# --- 2026-12-11 ikinci tur: kısmi kabul, fiyat, onay eşiği, otomatik yönlendirme ------------


async def _fiyatla(client, quote_id: int, iscilik: float, parca: float) -> dict:
    t = (await client.get(f"/api/teklifler/{quote_id}")).json()
    kalemler = [
        {
            "item_type": k["item_type"],
            "product_id": k["product_id"],
            "description": k["description"],
            "qty": k["qty"],
            "unit_price": iscilik if k["item_type"] == "ISCILIK" else parca,
            "vat_rate": k["vat_rate"],
            "service_order_id": k["service_order_id"],
        }
        for k in t["guncel"]["kalemler"]
    ]
    r = await client.put(
        f"/api/teklifler/{quote_id}",
        json={
            "customer_id": t["customer_id"],
            "version": t["version"],
            "birim": t["birim"],
            "valid_until": t["guncel"]["valid_until"],
            "contact_id": t["contact_id"],
            "address_id": t["address_id"],
            "kalemler": kalemler,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _kayit(db, so_id: int) -> WorkshopRecord:
    return await db.scalar(
        select(WorkshopRecord)
        .where(WorkshopRecord.service_order_id == so_id)
        .execution_options(populate_existing=True)
    )


async def test_fiyatlar_dolar_ve_musteri_linkinden_kismi_kabul(
    client, db, birimli_kullanici_ac, monkeypatch
) -> None:
    from app.models import QuoteVersion
    from app.services import settings as ayarlar

    monkeypatch.setitem(ayarlar.DEFAULTS, "atolye_iscilik_ucretleri", {"TELSIZ": 1500})
    so_ids, urun, _, _ = await _ortam(client, db, birimli_kullanici_ac)
    urun = await db.get(Product, urun.id)
    urun.list_price = 250
    await db.commit()
    await client.put(
        f"{ONEK}/{so_ids[1]}/gerekli-parcalar",
        json={"satirlar": [{"product_id": urun.id, "adet": 1}]},
    )
    sonuc = await _teklif(client, db, so_ids)
    assert not any("fiyatı bulunamadı" in u for u in sonuc["uyarilar"])
    kalemler = (await client.get(f"/api/teklifler/{sonuc['quote_id']}")).json()["guncel"][
        "kalemler"
    ]
    assert {k["item_type"]: float(k["unit_price"]) for k in kalemler} == {
        "ISCILIK": 1500.0,
        "URUN": 250.0,
    }

    # Tümünü reddeden "kısmi kabul" olmaz: teklif reddedilir.
    t = await db.get(Quote, sonuc["quote_id"], populate_existing=True)
    t.status = "GONDERILDI"
    v = await db.get(QuoteVersion, t.current_version_id)
    v.sent_at = t.updated_at
    await db.commit()
    r = await client.post(
        f"/api/teklifler/{t.id}/karar", json={"kabul": True, "reddedilen_isler": so_ids}
    )
    assert r.status_code == 400, r.text

    # Müşteri sayfası iki cihazı ayrı gösterir; ikinci cihazı reddeder.
    jeton = f"/api/public/teklif/{v.public_token}"
    r = await client.get(jeton)
    assert r.status_code == 200, r.text
    assert [c["so_id"] for c in r.json()["cihazlar"]] == so_ids
    assert "SN-T2" in r.json()["cihazlar"][1]["ad"]
    r = await client.post(f"{jeton}/karar", json={"kabul": True, "reddedilen_isler": [so_ids[1]]})
    assert r.status_code == 200, r.text
    assert r.json()["durum"] == "KABUL" and r.json()["reddedilen_isler"] == [so_ids[1]]

    k0, k1 = await _kayit(db, so_ids[0]), await _kayit(db, so_ids[1])
    assert k0.approval_decision == "ONAYLANDI" and k0.status == "ONAY_BEKLIYOR"
    assert k1.approval_decision == "REDDEDILDI" and k1.status == "ONARILMADAN_IADE"
    # Reddedilen cihazın teklif kotası yok: parça talebi şef onayına düşer.
    from app.services.teknik_servis import atolye_teklif

    assert await atolye_teklif.teklif_kotasi_kalan(db, so_ids[1], urun.id) == 0


@pytest.mark.teklif_onay_esigi
async def test_sifir_fiyat_engeli_ve_onay_esigi(client, db, birimli_kullanici_ac) -> None:
    so_ids, _, _, _ = await _ortam(client, db, birimli_kullanici_ac)
    kucuk = await _teklif(client, db, [so_ids[0]])
    assert any("fiyatı bulunamadı" in u for u in kucuk["uyarilar"])
    r = await client.post(f"/api/teklifler/{kucuk['quote_id']}/onaya-gonder")
    assert r.status_code == 400, r.text
    assert "fiyatı 0" in r.text

    # Eşik (50.000 TL) altı: onaya gönderince doğrudan onaylanır.
    await _fiyatla(client, kucuk["quote_id"], iscilik=1500, parca=0)
    r = await client.post(f"/api/teklifler/{kucuk['quote_id']}/onaya-gonder")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ONAYLANDI"

    # Eşik üstü: yönetici onayına düşer.
    buyuk = await _teklif(client, db, [so_ids[1]])
    await _fiyatla(client, buyuk["quote_id"], iscilik=60000, parca=0)
    r = await client.post(f"/api/teklifler/{buyuk['quote_id']}/onaya-gonder")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ONAY_BEKLIYOR"


async def test_onarim_bitti_kendiliginden_yonlenir(client, db, birimli_kullanici_ac) -> None:
    so_ids, _, _, hesap = await _ortam(client, db, birimli_kullanici_ac)
    sonuc = await _teklif(client, db, [so_ids[0]])
    await _fiyatla(client, sonuc["quote_id"], iscilik=1500, parca=0)
    await _karar(client, db, sonuc["quote_id"], kabul=True)

    # Garanti içi, teklifsiz ikinci cihaz (onay telefonla).
    await giris(client, "atl_sef")
    garantili = (await kabul_et(client, hesap.id, seri="SN-G1"))["so_id"]
    await teshis_et(client, db, garantili)
    k = await _kayit(db, garantili)
    k.warranty_status = "GARANTI_ICI"
    await db.commit()

    for so_id in (so_ids[0], garantili, so_ids[1]):
        if so_id == so_ids[1]:
            # Teklifsiz, garantisiz: telefonla onaylı; operasyon karar verecek.
            await duzelt(
                client,
                so_id,
                approval_decision="ONAYLANDI",
                approval_channel="TELEFON",
                approved_by_name="Onaylayan Kişi",
            )
        await gec(client, so_id, "ONARIMDA")
        await duzelt(client, so_id, repair_category="PARCA_DEGISIMI", repair_note="Kart")
        await gec(client, so_id, "TEST_KONTROL")
        await duzelt(client, so_id, test_result="GECTI")
        await gec(client, so_id, "ONARIM_BITTI")

    assert (await detay(client, so_ids[0]))["status"] == "IRSALIYE_FATURA"
    assert (await detay(client, garantili))["status"] == "TESLIME_HAZIR"
    assert (await detay(client, so_ids[1]))["status"] == "ONARIM_BITTI"
