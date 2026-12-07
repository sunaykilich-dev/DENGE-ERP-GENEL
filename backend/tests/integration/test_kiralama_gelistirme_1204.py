"""Kiralama geliştirmeleri (2026-12-04 sahip belgesi "DENGE ERP GELİŞTİRME").

- Kalemde cihaz aksesuarları (listeden + Diğer) ve elden/kargo işareti.
- Envanter girişinde neden zorunlu; son girişler nedeniyle listelenir.
- Satış / yedek parça nedenli çıkış: kayıt silinmez, cihaz "Envanterden çıktı".
- İkinci el deposu: Kiralık Envanter'de görünmez, kiralamaya tahsis edilmez.
- Toplu ürün adedi nedenle düzeltilir; seri takipli üründe 400.
- Hatalı kayıt (kiralama, envanter girişi) yalnız `kiralama.sil` ile silinir.
"""

import pytest
from kiralama_ortak import (
    URL,
    bakiye,
    cihaz_durumlari,
    depo_ac,
    hazir_kiralama,
    istemci,
    kalem_id,
    kiralama_ac,
    kiralik_urun_ac,
    musteri_ac,
    planla,
    seri_idleri,
    stok_gir,
    tahsis,
)
from sqlalchemy import select

from app.models import Rental, RentalAsset
from app.services import settings as ayarlar

pytestmark = pytest.mark.integration


@pytest.fixture
async def ist(client, kullanici_ac):
    await kullanici_ac("gl_yon", "SERVIS_YONETICI")
    i = await istemci("gl_yon")
    yield i
    await i.aclose()


async def test_aksesuar_ve_teslim_sekli(ist, db) -> None:
    depo = await depo_ac(db, "GA-D1", birim="GUVENLIK")
    telsiz = await kiralik_urun_ac(db, "GA-TELSIZ", seri=True)
    await stok_gir(ist, telsiz, depo, seriler=["GA-1", "GA-2"])
    musteri = await musteri_ac(db, "Aksesuar Müşterisi")
    r = await ist.post(
        URL,
        json={
            "birim": "GUVENLIK",
            "customer_id": musteri.id,
            "baslangic": "2026-11-01",
            "bitis": "2026-11-05",
            "teslim_sekli": "kargo",
            "kalemler": [
                {
                    "product_id": telsiz.id,
                    "qty": 2,
                    # Küçük harf liste adına çekilir, tekrar atılır, Diğer serbest metin.
                    "aksesuarlar": ["batarya", "BATARYA", "Klips", "Kemer askısı"],
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    k = r.json()
    assert k["teslim_sekli"] == "KARGO"
    assert k["kalemler"][0]["aksesuarlar"] == ["BATARYA", "KLİPS", "Kemer askısı"]

    # Düzenlemede aksesuar verilmezse korunur; verilirse değişir.
    kalem = k["kalemler"][0]
    r = await ist.put(
        f"{URL}/{k['id']}",
        json={
            "version": k["version"],
            "teslim_sekli": "ELDEN",
            "kalemler": [{"id": kalem["id"], "product_id": telsiz.id, "qty": 2}],
        },
    )
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["teslim_sekli"] == "ELDEN"
    assert k["kalemler"][0]["aksesuarlar"] == ["BATARYA", "KLİPS", "Kemer askısı"]
    r = await ist.put(
        f"{URL}/{k['id']}",
        json={
            "version": k["version"],
            "kalemler": [
                {"id": kalem["id"], "product_id": telsiz.id, "qty": 2, "aksesuarlar": ["ANTEN"]}
            ],
        },
    )
    assert r.status_code == 200 and r.json()["kalemler"][0]["aksesuarlar"] == ["ANTEN"], r.text

    r = await ist.put(
        f"{URL}/{k['id']}", json={"version": r.json()["version"], "teslim_sekli": "X"}
    )
    assert r.status_code == 400, r.text

    # Teslim tutanağı şirketin formundaki gibi: cihaz, altında aksesuarlar, seriler.
    from app.clock import FakeClock
    from app.services.pdf import html_uret
    from app.services.teknik_servis import kiralama as svc

    k = (await ist.get(f"{URL}/{k['id']}")).json()
    await planla(ist, k)
    await tahsis(
        ist, k, [{"kalem_id": kalem["id"], "kiralik_idler": await seri_idleri(db, telsiz)}]
    )
    kayit = await db.get(Rental, k["id"])
    await db.refresh(kayit)
    baglam = await svc.tutanak_baglami(db, kayit, tur="TESLIM", clock=FakeClock())
    assert baglam["gun_sayisi"] == 4 and baglam["teslim_sekli"] == "Elden"
    assert [(s["ad"], s["adet"], s["aksesuar"]) for s in baglam["cihaz_satirlari"]] == [
        ("GA-TELSIZ Kiralık", 2, False),
        ("ANTEN", 2, True),
    ]
    assert sorted(baglam["seriler"]) == ["GA-1", "GA-2"]
    html = html_uret("kiralama_tutanak.html", **baglam, font_dir="")
    assert "KİRALAMA TESLİM TUTANAĞI" in html and "SERİ NOLAR" in html
    assert "ANTEN" in html and "GA-2" in html and "Denge Mobilite" not in html


async def test_giris_nedeni_zorunlu_ve_son_girisler(ist, db) -> None:
    depo = await depo_ac(db, "GN-D1", birim="GUVENLIK")
    toplu = await kiralik_urun_ac(db, "GN-KLIPS", seri=False)
    govde = {"product_id": toplu.id, "depo_id": depo.id, "adet": 3}
    r = await ist.post(f"{URL}/envanter", json=govde)
    assert r.status_code == 400 and "neden" in r.text, r.text
    r = await ist.post(f"{URL}/envanter", json={**govde, "not": "   "})
    assert r.status_code == 400, r.text
    r = await ist.post(f"{URL}/envanter", json={**govde, "not": "Yeni alım faturası 123"})
    assert r.status_code == 201, r.text
    r = await ist.get(f"{URL}/envanter/son-girisler")
    assert r.status_code == 200, r.text
    satir = next(s for s in r.json() if s["product_id"] == toplu.id)
    assert satir["neden"] == "Yeni alım faturası 123" and satir["adet"] == 3


async def test_nedenli_cikis(ist, db) -> None:
    hazir = await hazir_kiralama(db, ist, seri_adet=1, on_ek="GC", sevk=True)
    depo = hazir["depo"]
    seri = await kiralik_urun_ac(db, "GC-TELSIZ2", seri=True)
    await stok_gir(ist, seri, depo, seriler=["GC2-1", "GC2-2"])
    cihazlar = await seri_idleri(db, seri)
    toplu = await kiralik_urun_ac(db, "GC-BATARYA", seri=False)
    await stok_gir(ist, toplu, depo, adet=10)

    # Neden seçilmeli; Diğer'de açıklama zorunlu.
    r = await ist.post(f"{URL}/envanter/cikis", json={"neden": "X", "kiralik_idler": cihazlar})
    assert r.status_code == 400, r.text
    r = await ist.post(f"{URL}/envanter/cikis", json={"neden": "DIGER", "kiralik_idler": cihazlar})
    assert r.status_code == 400, r.text
    # Kiradaki cihaz çıkamaz.
    r = await ist.post(
        f"{URL}/envanter/cikis",
        json={"neden": "CIHAZ_SATISI", "kiralik_idler": hazir["cihazlar"]},
    )
    assert r.status_code == 409, r.text

    r = await ist.post(
        f"{URL}/envanter/cikis",
        json={"neden": "CIHAZ_SATISI", "aciklama": "Fatura 55", "kiralik_idler": cihazlar},
    )
    assert r.status_code == 200 and r.json()["adet"] == 2, r.text
    assert await cihaz_durumlari(db, seri) == {"CIKTI": 2}
    r = await ist.get(f"{URL}/envanter/{cihazlar[0]}")
    son = r.json()["hareketler"][-1]
    assert son["kind"] == "CIKIS" and son["cikis_nedeni"] == "CIHAZ_SATISI"
    assert son["note"] == "Cihaz satışı: Fatura 55"

    # Toplu: depodan adetle; bakiyeden fazlası 409.
    govde = {"neden": "YEDEK_PARCA", "product_id": toplu.id, "depo_id": depo.id, "adet": 11}
    r = await ist.post(f"{URL}/envanter/cikis", json=govde)
    assert r.status_code == 409, r.text
    r = await ist.post(f"{URL}/envanter/cikis", json={**govde, "adet": 4})
    assert r.status_code == 200, r.text
    assert await bakiye(db, toplu, depo, "HAZIR") == 6
    assert await bakiye(db, toplu, None, "CIKTI") == 4


async def test_ikinci_el_deposu_ayri(ist, db) -> None:
    kiralik_depo = await depo_ac(db, "GI-KIR", birim="GUVENLIK")
    r = await ist.post(
        f"{URL}/depolar/ikinci-el",
        json={"kod": "gi-2el", "ad": "Güvenlik İkinci El", "birim": "GUVENLIK"},
    )
    assert r.status_code == 201, r.text
    ikinci = r.json()
    assert ikinci["code"] == "GI-2EL" and ikinci["ikinci_el"] is True
    r = await ist.post(f"{URL}/depolar/ikinci-el", json={"kod": "GI-2EL", "ad": "Tekrar"})
    assert r.status_code == 409, r.text

    seri = await kiralik_urun_ac(db, "GI-TELSIZ", seri=True)
    await stok_gir(ist, seri, kiralik_depo, seriler=["GI-K1"])
    r = await ist.post(
        f"{URL}/envanter",
        json={
            "product_id": seri.id,
            "depo_id": ikinci["id"],
            "seriler": ["GI-E1", "GI-E2"],
            "not": "Müşteriden ikinci el alındı",
        },
    )
    assert r.status_code == 201, r.text

    # Kiralık Envanter (varsayılan): yalnız kiralık depo.
    bak = (await ist.get(f"{URL}/envanter/bakiyeler")).json()
    satirlar = [b for b in bak if b["product_id"] == seri.id]
    assert sum(b["adet"] for b in satirlar) == 1 and not any(b["ikinci_el"] for b in satirlar)
    bak = (await ist.get(f"{URL}/envanter/bakiyeler", params={"sinif": "IKINCI_EL"})).json()
    satirlar = [b for b in bak if b["product_id"] == seri.id]
    assert sum(b["adet"] for b in satirlar) == 2 and all(b["ikinci_el"] for b in satirlar)
    liste = (await ist.get(f"{URL}/envanter", params={"product_id": seri.id})).json()
    assert [c["serial_no"] for c in liste] == ["GI-K1"]
    liste = (
        await ist.get(f"{URL}/envanter", params={"product_id": seri.id, "sinif": "IKINCI_EL"})
    ).json()
    assert sorted(c["serial_no"] for c in liste) == ["GI-E1", "GI-E2"]
    depolar = (await ist.get(f"{URL}/depolar", params={"sinif": "IKINCI_EL"})).json()
    assert [d["id"] for d in depolar] == [ikinci["id"]]

    # İkinci el cihaz kiralamaya tahsis edilemez.
    musteri = await musteri_ac(db, "İkinci El Müşterisi")
    k = await kiralama_ac(ist, musteri, [(seri, 1)])
    await planla(ist, k)
    ikinci_cihaz = (
        await db.scalars(select(RentalAsset.id).where(RentalAsset.serial_no == "GI-E1"))
    ).one()
    await tahsis(
        ist, k, [{"kalem_id": kalem_id(k, seri), "kiralik_idler": [ikinci_cihaz]}], beklenen=400
    )


async def test_adet_duzeltme(ist, db) -> None:
    depo = await depo_ac(db, "GD-D1", birim="GUVENLIK")
    toplu = await kiralik_urun_ac(db, "GD-KULAKLIK", seri=False)
    seri = await kiralik_urun_ac(db, "GD-TELSIZ", seri=True)
    await stok_gir(ist, toplu, depo, adet=10)
    govde = {"product_id": toplu.id, "depo_id": depo.id, "durum": "HAZIR", "yeni_adet": 7}
    r = await ist.post(f"{URL}/envanter/adet-duzelt", json={**govde, "gerekce": " "})
    assert r.status_code == 400, r.text
    r = await ist.post(f"{URL}/envanter/adet-duzelt", json={**govde, "gerekce": "Sayımda 7 çıktı"})
    assert r.status_code == 200 and r.json()["degisti"], r.text
    assert await bakiye(db, toplu, depo, "HAZIR") == 7
    r = await ist.post(
        f"{URL}/envanter/adet-duzelt",
        json={**govde, "yeni_adet": 12, "gerekce": "Depoda kutu bulundu"},
    )
    assert r.status_code == 200, r.text
    assert await bakiye(db, toplu, depo, "HAZIR") == 12
    r = await ist.post(
        f"{URL}/envanter/adet-duzelt", json={**govde, "yeni_adet": 12, "gerekce": "Aynı"}
    )
    assert r.status_code == 200 and r.json()["degisti"] is False, r.text
    r = await ist.post(
        f"{URL}/envanter/adet-duzelt",
        json={**govde, "product_id": seri.id, "gerekce": "Seri takipli"},
    )
    assert r.status_code == 400, r.text

    # 2026-12-07: geçici ayar; kapatılınca kiralık depoda düzeltme 403.
    assert (await ist.get(f"{URL}/envanter/ayarlar")).json() == {"adet_duzeltme_acik": True}
    await ayarlar.set_many(db, {"kiralama_adet_duzeltme_acik": False}, None)
    await db.commit()
    assert (await ist.get(f"{URL}/envanter/ayarlar")).json() == {"adet_duzeltme_acik": False}
    r = await ist.post(
        f"{URL}/envanter/adet-duzelt", json={**govde, "yeni_adet": 3, "gerekce": "Kapalı"}
    )
    assert r.status_code == 403, r.text
    assert await bakiye(db, toplu, depo, "HAZIR") == 12


async def test_hatali_kayit_silme(ist, db, kullanici_ac) -> None:
    await kullanici_ac("gl_op", "SERVIS_OPERASYON")
    op = await istemci("gl_op")
    try:
        depo = await depo_ac(db, "GS-D1", birim="GUVENLIK")
        seri = await kiralik_urun_ac(db, "GS-TELSIZ", seri=True)
        toplu = await kiralik_urun_ac(db, "GS-ANTEN", seri=False)
        giris = await stok_gir(ist, seri, depo, seriler=["GS-YANLIS"])
        toplu_giris = await stok_gir(ist, toplu, depo, adet=5)

        # Yetkisi olmayan silemez; gerekçe zorunlu.
        h = giris["hareket_idler"][0]
        r = await op.post(f"{URL}/envanter/giris/{h}/sil", json={"gerekce": "Yanlış seri"})
        assert r.status_code == 403, r.text
        r = await ist.post(f"{URL}/envanter/giris/{h}/sil", json={"gerekce": ""})
        assert r.status_code == 400, r.text
        r = await ist.post(f"{URL}/envanter/giris/{h}/sil", json={"gerekce": "Yanlış seri"})
        assert r.status_code == 200, r.text
        assert (await ist.get(f"{URL}/envanter", params={"product_id": seri.id})).json() == []
        cihaz = await db.get(RentalAsset, giris["kiralik_idler"][0])
        await db.refresh(cihaz)
        assert cihaz.is_deleted is True
        # Aynı seri yeniden girilebilir; aynı giriş ikinci kez silinemez.
        await stok_gir(ist, seri, depo, seriler=["GS-YANLIS"])
        r = await ist.post(f"{URL}/envanter/giris/{h}/sil", json={"gerekce": "Tekrar"})
        assert r.status_code == 404, r.text

        # Toplu giriş: adet depodan kullanıldıysa silinemez, değilse silinir.
        th = toplu_giris["hareket_idler"][0]
        r = await ist.post(
            f"{URL}/envanter/cikis",
            json={"neden": "YEDEK_PARCA", "product_id": toplu.id, "depo_id": depo.id, "adet": 1},
        )
        assert r.status_code == 200, r.text
        r = await ist.post(f"{URL}/envanter/giris/{th}/sil", json={"gerekce": "Yanlış adet"})
        assert r.status_code == 409, r.text
        ikinci = await stok_gir(ist, toplu, depo, adet=3)
        r = await ist.post(
            f"{URL}/envanter/giris/{ikinci['hareket_idler'][0]}/sil", json={"gerekce": "Mükerrer"}
        )
        assert r.status_code == 200, r.text
        assert await bakiye(db, toplu, depo, "HAZIR") == 4

        # Kiralama: tahsisli (hazırlanıyor) kayıt silinir, tahsis çözülür.
        hazir = await hazir_kiralama(db, ist, seri_adet=1, on_ek="GS2")
        k = hazir["k"]
        r = await op.post(f"{URL}/{k['id']}/sil", json={"gerekce": "Yanlış müşteri"})
        assert r.status_code == 403, r.text
        r = await ist.post(f"{URL}/{k['id']}/sil", json={"gerekce": "Yanlış müşteri"})
        assert r.status_code == 200, r.text
        assert (await ist.get(f"{URL}/{k['id']}")).status_code == 404
        assert await cihaz_durumlari(db, hazir["seri"]) == {"HAZIR": 1}
        kayit = await db.get(Rental, k["id"])
        await db.refresh(kayit)
        assert kayit.is_deleted and kayit.status == "IPTAL"
        assert k["id"] not in [x["id"] for x in (await ist.get(URL)).json()]

        # Teslim edilmiş kiralama silinemez.
        sevkli = await hazir_kiralama(db, ist, seri_adet=1, on_ek="GS3", sevk=True)
        r = await ist.post(f"{URL}/{sevkli['k']['id']}/sil", json={"gerekce": "Deneme"})
        assert r.status_code == 409, r.text
    finally:
        await op.aclose()
