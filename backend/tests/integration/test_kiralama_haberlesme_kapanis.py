"""Haberleşme kiralaması: altı aşama ve iki onaylı kapanış (2026-12-03 sahip kararı).

Yeni kayıt → Hazırlanıyor → Teslim edildi → İade alındı → Kontrol edildi →
[Onay bekliyor: takım lideri (gönderenin yöneticisi) → TS yöneticisi] → Kapandı.
Depo adetleri hareketlerden: sevk düşer, iade KONTROLDE alır, kontrol HAZIR yapar.
Ayrıca envanter girişinde ana (stok) depodan düşüm.
"""

import pytest
from kiralama_ortak import (
    URL,
    cihaz_durumlari,
    depo_ac,
    istemci,
    kalem_id,
    kiralama_ac,
    kiralik_urun_ac,
    musteri_ac,
    seri_idleri,
    stok_gir,
    tahsis,
)
from sqlalchemy import func, select

from app.models import StockMovement, Warehouse

pytestmark = pytest.mark.integration

HAB = ["HABERLESME"]


@pytest.fixture
async def kisiler(client, birimli_kullanici_ac, db):
    """Operatör (yaz/aşama), TS yöneticisi; takım lideri testte açılır
    ("Saha ve Operasyon Takım Lideri" rolü, 2026-12-03 sahip kararı)."""
    await birimli_kullanici_ac("hab_depo", "SERVIS_YONETICI", HAB)
    op = await birimli_kullanici_ac("hab_op", "SERVIS_OPERASYON", HAB)
    await birimli_kullanici_ac("hab_mudur", "SERVIS_YONETICI", HAB)
    istemciler = {ad: await istemci(ad) for ad in ("hab_depo", "hab_op", "hab_mudur")}
    yield {"op": op, "ac": birimli_kullanici_ac, **istemciler}
    for i in istemciler.values():
        await i.aclose()


async def _iade_alinmis(db, ist, on_ek: str):
    """Hazırlanmış, sevk edilmiş, tamamen iade alınmış Haberleşme kiralaması."""
    depo = await depo_ac(db, f"{on_ek}-D", birim="HABERLESME")
    seri = await kiralik_urun_ac(db, f"{on_ek}-TEL", seri=True, birim="HABERLESME")
    toplu = await kiralik_urun_ac(db, f"{on_ek}-SARJ", seri=False, birim="HABERLESME")
    musteri = await musteri_ac(db, f"{on_ek} Etkinlik A.Ş.")
    await stok_gir(ist, seri, depo, seriler=[f"{on_ek}-1", f"{on_ek}-2"])
    await stok_gir(ist, toplu, depo, adet=3)
    k = await kiralama_ac(ist, musteri, [(seri, 2), (toplu, 3)], birim="HABERLESME")
    assert k["onayli_kapanis"] is True
    # Yeni kayıt → Hazırlanıyor doğrudan (Planla yok).
    r = await ist.post(f"{URL}/{k['id']}/hazirla")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "HAZIRLANIYOR"
    cihazlar = await seri_idleri(db, seri)
    k = await tahsis(
        ist,
        k,
        [
            {"kalem_id": kalem_id(k, seri), "kiralik_idler": cihazlar},
            {"kalem_id": kalem_id(k, toplu), "depo_id": depo.id, "adet": 3},
        ],
    )
    assert await cihaz_durumlari(db, seri) == {"HAZIR": 2}  # tahsis adet düşürmez
    r = await ist.post(f"{URL}/{k['id']}/sevk", json={})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "SEVK_EDILDI"  # Teslim edildi
    assert await cihaz_durumlari(db, seri) == {"KIRADA": 2}
    satirlar = [
        {"tahsis_id": t["id"], "sonuc": "IADE_ALINDI", "depo_id": depo.id}
        | ({} if t["kiralik_id"] else {"adet": 3})
        for t in r.json()["tahsisler"]
    ]
    r = await ist.post(f"{URL}/{k['id']}/iade", json={"satirlar": satirlar})
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["status"] == "DEPOYA_ALINDI"  # İade alındı
    assert await cihaz_durumlari(db, seri) == {"KONTROLDE": 2}
    return {"k": k, "depo": depo, "seri": seri, "toplu": toplu, "cihazlar": cihazlar}


async def _kontrol_et(ist, h) -> dict:
    k = h["k"]
    r = await ist.post(
        f"{URL}/envanter/kontrol",
        json={
            "satirlar": [
                {"kiralik_id": c, "sonuc": "UYGUN", "rental_id": k["id"]} for c in h["cihazlar"]
            ]
            + [
                {
                    "product_id": h["toplu"].id,
                    "depo_id": h["depo"].id,
                    "adet": 3,
                    "sonuc": "UYGUN",
                    "rental_id": k["id"],
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    r = await ist.post(f"{URL}/{k['id']}/kontrol-tamamla")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "KONTROL_EDILDI"
    return r.json()


async def test_alti_asama_ve_iki_onayli_kapanis(kisiler, db) -> None:
    depo_ist, op, mudur = kisiler["hab_depo"], kisiler["hab_op"], kisiler["hab_mudur"]
    h = await _iade_alinmis(db, depo_ist, "HK")
    k = h["k"]
    yol = f"{URL}/{k['id']}"

    # Kontrolsüz cihaz varken Kontrol edildi'ye geçilmez (eski onaylı yol hâlâ çalışır).
    assert k["kontrol_bekleyen"] == 5
    bekleyen = (await depo_ist.get(f"{yol}/kontrol-bekleyen")).json()
    assert sorted(c["id"] for c in bekleyen) == sorted(h["cihazlar"])
    assert (await depo_ist.post(f"{yol}/kontrol-tamamla")).status_code == 409

    k = await _kontrol_et(depo_ist, h)
    assert await cihaz_durumlari(db, h["seri"]) == {"HAZIR": 2}  # yeniden kiralanabilir
    assert (await depo_ist.get(f"{yol}/kontrol-bekleyen")).json() == []

    # Birimde takım lideri rolünde kimse yokken onaya gönderilemez.
    r = await op.post(f"{yol}/onaya-gonder")
    assert r.status_code == 409 and "Takım Lideri" in r.json()["detail"]
    lider_kayit = await kisiler["ac"]("hab_lider", "SAHA_OPERASYON_LIDERI", HAB)
    await kisiler["ac"]("guv_lider", "SAHA_OPERASYON_LIDERI", ["GUVENLIK"])
    lider = await istemci("hab_lider")
    baska_lider = await istemci("guv_lider")

    r = await op.post(f"{yol}/onaya-gonder")
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["status"] == "ONAY_BEKLIYOR" and k["onay_sirasi"] == "LIDER"
    assert k["kapanis_lider_id"] is None

    # Sıra liderde: yönetici ve başka birimin lideri onaylayamaz; "onayım" lidere düşer.
    assert (await mudur.post(f"{yol}/kapanis-onay")).status_code == 403
    assert (await baska_lider.post(f"{yol}/kapanis-onay")).status_code in (403, 404)
    assert [x["id"] for x in (await lider.get(URL, params={"onayim": 1})).json()] == [k["id"]]
    assert (await mudur.get(URL, params={"onayim": 1})).json() == []
    assert (await lider.get(yol)).json()["onaylayabilir"] is True

    # Ret gerekçe ister; kayıt Kontrol edildi'ye döner, lider sıfırlanır.
    assert (await lider.post(f"{yol}/kapanis-red", json={"gerekce": ""})).status_code == 422
    r = await lider.post(f"{yol}/kapanis-red", json={"gerekce": "Şarj aleti sayısı tutmuyor"})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "KONTROL_EDILDI" and r.json()["kapanis_lider_id"] is None

    # Yeniden gönder → lider onayı → yönetici onayı kapatır.
    assert (await op.post(f"{yol}/onaya-gonder")).status_code == 200
    r = await lider.post(f"{yol}/kapanis-onay")
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["status"] == "ONAY_BEKLIYOR" and k["onay_sirasi"] == "YONETICI"
    assert k["kapanis_lider_onay_at"] is not None and k["kapanis_lider_id"] == lider_kayit.id
    assert (await lider.post(f"{yol}/kapanis-onay")).status_code == 403
    assert (await op.post(f"{yol}/kapanis-onay")).status_code == 403
    assert [x["id"] for x in (await mudur.get(URL, params={"onayim": 1})).json()] == [k["id"]]
    r = await mudur.post(f"{yol}/kapanis-onay")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "KAPANDI" and r.json()["kapanis_at"]
    assert (await mudur.post(f"{yol}/kapanis-onay")).status_code == 409

    olaylar = [(o["tur"], o["alan"]) for o in (await mudur.get(f"{yol}/gecmis")).json()]
    for beklenen in [
        ("ONAY_ISTEK", None),
        ("RED", "LIDER"),
        ("ONAY", "LIDER"),
        ("ONAY", "YONETICI"),
    ]:
        assert beklenen in olaylar
    assert [t for t, _ in olaylar].count("ONAY_ISTEK") == 2
    await lider.aclose()
    await baska_lider.aclose()


async def test_birimin_herhangi_bir_takim_lideri_onaylar(kisiler, db) -> None:
    depo_ist, op, mudur = kisiler["hab_depo"], kisiler["hab_op"], kisiler["hab_mudur"]
    await kisiler["ac"]("hab_lider1", "SAHA_OPERASYON_LIDERI", HAB)
    await kisiler["ac"]("hab_lider2", "SAHA_OPERASYON_LIDERI", HAB)
    h = await _iade_alinmis(db, depo_ist, "HT")
    await _kontrol_et(depo_ist, h)
    yol = f"{URL}/{h['k']['id']}"
    assert (await op.post(f"{yol}/onaya-gonder")).status_code == 200
    ikinci = await istemci("hab_lider2")
    assert (await ikinci.get(yol)).json()["onaylayabilir"] is True
    assert (await ikinci.post(f"{yol}/kapanis-onay")).status_code == 200
    await ikinci.aclose()
    r = await mudur.post(f"{yol}/kapanis-onay")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "KAPANDI"


async def test_haberlesme_disinda_hazirla_yok_guvenlik_kapat_degismez(kisiler, db) -> None:
    ist = kisiler["hab_depo"]
    musteri = await musteri_ac(db, "Güvenlik Müşterisi")
    urun = await kiralik_urun_ac(db, "HG-1", seri=False, birim="HABERLESME")
    k = await kiralama_ac(ist, musteri, [(urun, 1)], birim="HABERLESME")
    # Kalemsiz değil ama stok yok: hazırla müsaitlikten 409.
    assert (await ist.post(f"{URL}/{k['id']}/hazirla")).status_code == 409
    assert (await ist.post(f"{URL}/{k['id']}/kontrol-tamamla")).status_code == 409
    assert (await ist.post(f"{URL}/{k['id']}/onaya-gonder")).status_code == 409


async def test_envanter_girisi_ana_depodan_duser_stok_yoksa_yine_girer(kisiler, db) -> None:
    ist = kisiler["hab_depo"]
    kir_depo = await depo_ac(db, "HA-KIR", birim="HABERLESME")
    ana = Warehouse(code="HA-ANA", name="Ana Depo")
    db.add(ana)
    urun = await kiralik_urun_ac(db, "HA-TEL", seri=False, birim="HABERLESME")
    await db.flush()
    db.add(StockMovement(product_id=urun.id, warehouse_id=ana.id, qty=2, reason="GIRIS"))
    await db.commit()

    listede = [d["id"] for d in (await ist.get(f"{URL}/ana-depolar")).json()]
    assert ana.id in listede and kir_depo.id not in listede

    async def gir(adet: int, ana_depo_id: int | None) -> dict:
        r = await ist.post(
            f"{URL}/envanter",
            json={
                "product_id": urun.id,
                "depo_id": kir_depo.id,
                "adet": adet,
                "ana_depo_id": ana_depo_id,
                "not": "Test girişi",
            },
        )
        assert r.status_code == 201, r.text
        return r.json()

    async def ana_stok() -> int:
        return int(
            await db.scalar(
                select(func.coalesce(func.sum(StockMovement.qty), 0)).where(
                    StockMovement.product_id == urun.id, StockMovement.warehouse_id == ana.id
                )
            )
        )

    # Ana depoda 2 var, 5 giriliyor: 2 düşülür, 3 düşülemez; ana depo eksiye inmez.
    sonuc = await gir(5, ana.id)
    assert (sonuc["adet"], sonuc["ana_depo_dusulen"], sonuc["ana_depo_dusulemeyen"]) == (5, 2, 3)
    assert await ana_stok() == 0
    # Ana depoda hiç yok: giriş yine yapılır.
    sonuc = await gir(1, ana.id)
    assert (sonuc["ana_depo_dusulen"], sonuc["ana_depo_dusulemeyen"]) == (0, 1)
    assert await ana_stok() == 0
    # Ana depo seçilmezse düşüm yok.
    assert (await gir(1, None))["ana_depo_dusulen"] == 0
    # Kiralama deposu ana depo olamaz.
    r = await ist.post(
        f"{URL}/envanter",
        json={
            "product_id": urun.id,
            "depo_id": kir_depo.id,
            "adet": 1,
            "ana_depo_id": kir_depo.id,
            "not": "Test girişi",
        },
    )
    assert r.status_code == 400


async def test_iade_sonrasi_kaydi_tamamla_dogrudan_kapatir(kisiler, db) -> None:
    """2026-12-11: iade alınan Haberleşme kiralaması tek adımda kapanır; kontrol ve
    onay şartı yok, dönen cihazlar depoda Kontrolde kalır."""
    depo_ist = kisiler["hab_depo"]
    h = await _iade_alinmis(db, depo_ist, "KT")
    assert h["k"]["status"] == "DEPOYA_ALINDI"
    assert "KAPANDI" in h["k"]["sonraki_durumlar"]
    r = await depo_ist.post(f"{URL}/{h['k']['id']}/kapat")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "KAPANDI"
    assert (await cihaz_durumlari(db, h["seri"])).get("KONTROLDE") == len(h["cihazlar"])
