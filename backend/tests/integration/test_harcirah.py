"""Saha personeli yol harcırahı (2026-12-16 kullanıcı kararı).

Kilitlenen kurallar (`.yerel_notlar/HARCIRAH_KARARLAR_2026-12-16.md`):

- gün = gece + 1; aynı gün dönüş 1 gün / 0 gece (konaklama yok).
- Kişi başı günlük + konaklama (il grubu × kademe); şirket aracı km araç
  başına bir kez; bilet kişi başı; diğer masraf açıklamasız kabul edilmez.
- Tarife eksikse hesap 409 TARIFE_EKSIK ve eksikler listelenir.
- Gidiş tarihinde geçerli tarife kullanılır; yeni tarife eski satırı kapatır.
- Kayıt o günkü tutarla durur, tarife değişince kendiliğinden değişmez.
- Tahmini harcırah işin maliyet özetine ve farkına girer.
- Yazma `servis.planla`; kapsam dışı iş 404; tarife yazma `maliyet.yaz`.
- Onay ve kapanış (2026-12-21): müdür → finans onayı; onaydan önce avans ve
  masraf yok, onaya gidince düzenleme yok; red gerekçesiz olmaz ve Taslak'a
  döner. Personel yalnız kendi satırını görür, fişli masraf girer, gönderince
  değiştiremez (şef iade eder). Herkes göndermeden kapanış yok; şef gün
  sayısını düzeltir; finans kapatır. Hak = gün × gündelik + onaylı masraf,
  net = hak − avans; kapanınca iş maliyetine gerçekleşen girer.
"""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import AuditLog, HarcirahIlEslesmesi, HarcirahIlGrubu

pytestmark = pytest.mark.integration

ON = "/api/teknik-servis/harcirah"
AK = "/api/harcirah"


async def _giris(client, username: str) -> None:
    r = await client.post("/api/auth/login", json={"username": username, "password": "parola1234"})
    assert r.status_code == 200, r.text


async def _grup(db, kod: str) -> int:
    return (await db.scalar(select(HarcirahIlGrubu).where(HarcirahIlGrubu.kod == kod))).id


async def _tarife(client, kalem, tutar, *, grup=None, kademe=None, gecerlilik="2026-01-01"):
    r = await client.post(
        f"{ON}/tarifeler",
        json={
            "kalem": kalem,
            "il_grubu_id": grup,
            "kademe": kademe,
            "tutar": str(tutar),
            "gecerlilik": gecerlilik,
        },
    )
    assert r.status_code == 201, r.text


@pytest.fixture
async def ortam(client, db, kullanici_ac, servis_isi_ac, lokasyon_ac):
    """Yönetici girişli istemci, Ankara'daki bir iş, iki personel ve tam tarife."""
    yonetici = await kullanici_ac("yonetici", "ADMIN")
    tek = await kullanici_ac("teknisyen1", "SERVIS_TEKNISYEN")
    sef = await kullanici_ac("sef1", "SERVIS_TEKNISYEN")
    sef.harcirah_kademesi = "SEF"
    await db.commit()
    so = await servis_isi_ac(lokasyon=await lokasyon_ac(il="Ankara", ad="Ankara Tesisi"))
    await _giris(client, "yonetici")
    buyuk, diger = await _grup(db, "BUYUK"), await _grup(db, "DIGER")
    for grup, carpan in ((buyuk, 1), (diger, Decimal("0.8"))):
        for kademe, gun, gece in (("TEKNISYEN", 1000, 2000), ("SEF", 1200, 2400)):
            await _tarife(client, "GUNLUK", Decimal(gun) * carpan, grup=grup, kademe=kademe)
            await _tarife(client, "KONAKLAMA", Decimal(gece) * carpan, grup=grup, kademe=kademe)
        await _tarife(client, "GUNLUK", 1500, grup=grup, kademe="MUHENDIS")
        await _tarife(client, "KONAKLAMA", 3000, grup=grup, kademe="MUHENDIS")
    await _tarife(client, "KM", "8.50")
    return {"so": so, "tek": tek, "sef": sef, "yonetici": yonetici}


def _girdi(o, **kw) -> dict:
    g = {
        "personel_idler": [o["tek"].id, o["sef"].id],
        "il": "ankara",
        "gidis_tarihi": "2026-12-20",
        "donus_tarihi": "2026-12-22",
        "ulasim_turu": "SIRKET_ARACI",
        "arac_km": 900,
    }
    g.update(kw)
    return g


async def test_cok_gunlu_sirket_araci_hesabi(client, ortam):
    r = await client.post(f"{ON}/isler/{ortam['so'].id}/hesapla", json=_girdi(ortam))
    assert r.status_code == 200, r.text
    h = r.json()
    assert (h["il"], h["il_grubu"], h["gun"], h["gece"]) == ("Ankara", "Büyük iller", 3, 2)
    kisiler = {k["kademe"]: k for k in h["kisiler"]}
    assert Decimal(str(kisiler["TEKNISYEN"]["toplam"])) == Decimal("7000")  # 3×1000 + 2×2000
    assert Decimal(str(kisiler["SEF"]["toplam"])) == Decimal("8400")  # 3×1200 + 2×2400
    # Araç km başına bir kez: 900 × 8,50 = 7650 (kişiye bölünmez).
    assert Decimal(str(h["ozet"]["arac"])) == Decimal("7650")
    assert Decimal(str(h["ozet"]["toplam"])) == Decimal("23050")


async def test_ayni_gun_donus_konaklamasiz_ve_bilet_kisi_basi(client, ortam):
    r = await client.post(
        f"{ON}/isler/{ortam['so'].id}/hesapla",
        json=_girdi(
            ortam,
            il="Konya",
            donus_tarihi="2026-12-20",
            ulasim_turu="OTOBUS",
            arac_km=None,
            bilet_tutari="450",
            diger_tutar="120",
            diger_notu="Taksi",
        ),
    )
    assert r.status_code == 200, r.text
    h = r.json()
    assert (h["il_grubu"], h["gun"], h["gece"]) == ("Diğer iller", 1, 0)
    # Teknisyen 800 + Şef 960 günlük, konaklama yok; bilet 2 × 450; diğer 120.
    assert Decimal(str(h["ozet"]["konaklama"])) == 0
    assert Decimal(str(h["ozet"]["bilet"])) == Decimal("900")
    assert Decimal(str(h["ozet"]["toplam"])) == Decimal("800") + Decimal("960") + 900 + 120


async def test_girdi_kurallari(client, ortam):
    yol = f"{ON}/isler/{ortam['so'].id}/hesapla"
    for hatali, parca in (
        ({"donus_tarihi": "2026-12-19"}, "Dönüş tarihi"),
        ({"arac_km": None}, "km"),
        ({"ulasim_turu": "UCAK", "arac_km": None}, "bilet"),
        ({"diger_tutar": "50"}, "açıklama"),
        ({"il": "Atlantis"}, "Bilinmeyen il"),
        ({"donus_tarihi": "2027-06-01"}, "en çok"),
    ):
        r = await client.post(yol, json=_girdi(ortam, **hatali))
        assert r.status_code == 400, (hatali, r.text)
        assert parca.casefold() in r.json()["detail"].casefold(), (hatali, r.text)


async def test_tarife_eksikse_409_ve_eksikler(client, db, ortam, kullanici_ac):
    muh = await kullanici_ac("muhendis1", "SERVIS_TEKNISYEN")
    muh.harcirah_kademesi = "MUHENDIS"
    await db.commit()
    r = await client.post(
        f"{ON}/isler/{ortam['so'].id}/hesapla",
        json=_girdi(ortam, personel_idler=[muh.id], il="Almanya", gidis_tarihi="2026-12-20"),
    )
    # "Almanya" il değil; yurt dışı "Yurt dışı (Almanya)" biçimiyle gelir.
    assert r.status_code == 400
    r = await client.post(
        f"{ON}/isler/{ortam['so'].id}/hesapla",
        json=_girdi(ortam, personel_idler=[muh.id], il="Yurt dışı - Almanya"),
    )
    assert r.status_code == 409, r.text
    govde = r.json()
    assert govde["kod"] == "TARIFE_EKSIK"
    assert any("Yurt dışı" in e and "Mühendis" in e for e in govde["eksikler"])


async def test_kayit_tarife_degisince_degismez_ve_maliyete_girer(client, db, ortam):
    so = ortam["so"]
    r = await client.put(f"{ON}/isler/{so.id}", json=_girdi(ortam))
    assert r.status_code == 200, r.text
    assert Decimal(str(r.json()["ozet"]["toplam"])) == Decimal("23050")
    version = r.json()["version"]

    # Yeni km tarifesi: eski kapanır, kayıt eski tutarla kalır.
    await _tarife(client, "KM", "10", gecerlilik="2026-12-01")
    tarifeler = (await client.get(f"{ON}/tarifeler")).json()
    km = sorted((t for t in tarifeler if t["kalem"] == "KM"), key=lambda t: t["valid_from"])
    assert km[0]["valid_to"] == "2026-11-30" and km[1]["valid_to"] is None
    g = (await client.get(f"{ON}/isler/{so.id}")).json()["gorevlendirme"]
    assert Decimal(str(g["ozet"]["toplam"])) == Decimal("23050")

    # İşin maliyet özetinde harcırah.
    fin = (await client.get(f"/api/teknik-servis/maliyet/isler/{so.id}")).json()
    assert Decimal(str(fin["harcirah"])) == Decimal("23050")

    # Yeniden kaydetmek yeni tarifeyle hesaplar (900 × 10).
    r = await client.put(f"{ON}/isler/{so.id}", json=_girdi(ortam, version=version))
    assert Decimal(str(r.json()["ozet"]["arac"])) == Decimal("9000")
    # Eski sürümle yazmak reddedilir.
    r = await client.put(f"{ON}/isler/{so.id}", json=_girdi(ortam, version=version))
    assert r.status_code == 409

    eylemler = (
        await db.scalars(
            select(AuditLog.action).where(AuditLog.action.like("servis.gorevlendirme_%"))
        )
    ).all()
    assert eylemler.count("servis.gorevlendirme_yaz") == 2

    r = await client.delete(f"{ON}/isler/{so.id}")
    assert r.status_code == 204
    assert (await client.get(f"{ON}/isler/{so.id}")).json()["gorevlendirme"] is None


async def test_oneri_isin_lokasyonundan(client, ortam):
    o = (await client.get(f"{ON}/isler/{ortam['so'].id}")).json()["oneri"]
    assert o["il"] == "Ankara"
    assert o["lokasyon_metni"] == "Ankara Tesisi"


async def test_gecmise_donuk_tarife_sonrakiyle_cakisamaz(client, ortam):
    r = await client.post(
        f"{ON}/tarifeler", json={"kalem": "KM", "tutar": "9", "gecerlilik": "2025-06-01"}
    )
    assert r.status_code == 409


async def test_yetki_ve_kapsam(client, db, ortam, kullanici_ac, birimli_kullanici_ac):
    so = ortam["so"]  # GUVENLIK birimi
    await client.post("/api/auth/logout")

    # Teknisyen planlayamaz.
    await _giris(client, "teknisyen1")
    assert (await client.put(f"{ON}/isler/{so.id}", json=_girdi(ortam))).status_code == 403
    await client.post("/api/auth/logout")

    # Başka birimin şefi işi göremez (404); tarife yazamaz (403).
    await birimli_kullanici_ac("haber_sef", "SERVIS_SEF", ["HABERLESME"])
    await _giris(client, "haber_sef")
    assert (await client.get(f"{ON}/isler/{so.id}")).status_code == 404
    assert (await client.put(f"{ON}/isler/{so.id}", json=_girdi(ortam))).status_code == 404
    r = await client.post(
        f"{ON}/tarifeler", json={"kalem": "KM", "tutar": "1", "gecerlilik": "2027-01-01"}
    )
    assert r.status_code == 403
    await client.post("/api/auth/logout")

    # Kendi biriminin şefi planlar.
    await birimli_kullanici_ac("guv_sef", "SERVIS_SEF", ["GUVENLIK"])
    await _giris(client, "guv_sef")
    r = await client.put(f"{ON}/isler/{so.id}", json=_girdi(ortam))
    assert r.status_code == 200, r.text


async def test_il_grubu_duzenleme(client, db, ortam):
    buyuk = await _grup(db, "BUYUK")
    onceki = sorted(
        (
            await db.scalars(
                select(HarcirahIlEslesmesi.il).where(HarcirahIlEslesmesi.grup_id == buyuk)
            )
        ).all()
    )
    try:
        r = await client.put(
            f"{ON}/il-gruplari", json={"grup_id": buyuk, "iller": ["İstanbul", "ankara", "Antalya"]}
        )
        assert r.status_code == 200, r.text
        g = next(x for x in r.json() if x["kod"] == "BUYUK")
        assert g["iller"] == ["Ankara", "Antalya", "İstanbul"]
        # İzmir artık varsayılan gruba düşer.
        h = (
            await client.post(
                f"{ON}/isler/{ortam['so'].id}/hesapla", json=_girdi(ortam, il="İzmir")
            )
        ).json()
        assert h["il_grubu"] == "Diğer iller"
        # Varsayılan gruba il eklenmez.
        r = await client.put(
            f"{ON}/il-gruplari", json={"grup_id": await _grup(db, "DIGER"), "iller": ["Van"]}
        )
        assert r.status_code == 400
    finally:
        await client.put(f"{ON}/il-gruplari", json={"grup_id": buyuk, "iller": onceki})


async def test_personel_kartinda_kademe(client, db, ortam):
    tek = ortam["tek"]
    r = await client.patch(
        f"/api/personel/{tek.id}", json={"harcirah_kademesi": "MUHENDIS", "version": tek.version}
    )
    assert r.status_code == 200, r.text
    assert r.json()["harcirah_kademesi"] == "MUHENDIS"
    r = await client.patch(
        f"/api/personel/{tek.id}",
        json={"harcirah_kademesi": "PATRON", "version": r.json()["version"]},
    )
    assert r.status_code == 400


def test_gun_gece():
    from app.services.teknik_servis.harcirah import gun_gece

    assert gun_gece(date(2026, 1, 1), date(2026, 1, 1)) == (1, 0)
    assert gun_gece(date(2026, 1, 31), date(2026, 2, 2)) == (3, 2)


# --- Onay, avans, masraf ve kapanış (2026-12-21) ---------------------------------

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


async def _gorevlendirme_ac(client, o) -> int:
    r = await client.put(f"{ON}/isler/{o['so'].id}", json=_girdi(o))
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _masraf(client, gid, kalem, tutar, tarih="2026-12-20", aciklama=None):
    data = {"kalem": kalem, "tarih": tarih, "tutar": str(tutar)}
    if aciklama:
        data["aciklama"] = aciklama
    return await client.post(
        f"{AK}/gorevlendirmeler/{gid}/masraflar",
        data=data,
        files={"fis": ("fis.png", PNG, "image/png")},
    )


async def _uyarilar(client) -> dict[str, int]:
    r = await client.get("/api/raporlar/uyarilar")
    assert r.status_code == 200, r.text
    return {u["kod"]: u["adet"] for u in r.json()["uyarilar"] if u["kod"].startswith("harcirah.")}


def _kisi(detay, uid) -> dict:
    return next(k for k in detay["kisiler"] if k["user_id"] == uid)


async def test_onay_avans_masraf_kapanis(client, db, ortam, kullanici_ac):
    from datetime import UTC, datetime

    from app.services.teknik_servis import harcirah as svc

    o = ortam
    tek, sef = o["tek"], o["sef"]
    await kullanici_ac("mudur1", "SERVIS_YONETICI")
    await kullanici_ac("finans1", "FINANS_YONETICI")
    gid = await _gorevlendirme_ac(client, o)

    # Onaydan önce: masraf girilmez, avans verilmez.
    await _giris(client, "teknisyen1")
    r = await _masraf(client, gid, "KONAKLAMA", 2500)
    assert r.status_code == 409 and "onaylanmış" in r.json()["detail"], r.text
    await _giris(client, "finans1")
    r = await client.put(f"{AK}/gorevlendirmeler/{gid}/kisiler/{tek.id}/avans", json={"tutar": "1"})
    assert r.status_code == 409, r.text

    # Onaya gönder; artık düzenlenmez, müdürden önce finans onaylayamaz.
    await _giris(client, "yonetici")
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/onaya-gonder")
    assert r.status_code == 200 and r.json()["durum"] == "MUDUR_ONAYINDA", r.text
    r = await client.put(f"{ON}/isler/{o['so'].id}", json=_girdi(o, version=2))
    assert r.status_code == 409 and "geri alın" in r.json()["detail"], r.text
    assert (await client.delete(f"{ON}/isler/{o['so'].id}")).status_code == 409
    await _giris(client, "finans1")
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/finans-karari", json={"onay": True})
    assert r.status_code == 409, r.text
    await _giris(client, "teknisyen1")
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/mudur-karari", json={"onay": True})
    assert r.status_code == 403

    # Müdür gerekçesiz geri çeviremez; gerekçeyle Taslak'a döner.
    await _giris(client, "mudur1")
    yol = f"{AK}/gorevlendirmeler/{gid}/mudur-karari"
    assert (await client.post(yol, json={"onay": False})).status_code == 400
    r = await client.post(yol, json={"onay": False, "gerekce": "Otel pahalı"})
    assert r.json()["durum"] == "TASLAK" and r.json()["red_gerekcesi"] == "Otel pahalı"

    await _giris(client, "yonetici")
    await client.post(f"{AK}/gorevlendirmeler/{gid}/onaya-gonder")
    await _giris(client, "mudur1")
    assert await _uyarilar(client) == {"harcirah.mudur": 1}
    r = await client.post(yol, json={"onay": True})
    assert r.json()["durum"] == "FINANS_ONAYINDA" and r.json()["red_gerekcesi"] is None
    await _giris(client, "finans1")
    assert await _uyarilar(client) == {"harcirah.finans_onayinda": 1}
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/finans-karari", json={"onay": True})
    assert r.json()["durum"] == "ONAYLANDI", r.text
    r = await client.put(
        f"{AK}/gorevlendirmeler/{gid}/kisiler/{tek.id}/avans", json={"tutar": "3000"}
    )
    assert Decimal(str(_kisi(r.json(), tek.id)["avans"])) == 3000

    # Avans ödendikten sonra şef geri alamaz.
    await _giris(client, "yonetici")
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/geri-al")
    assert r.status_code == 409 and "Avans" in r.json()["detail"]

    # Personel: kendi satırı, fişli masraf; ileri tarih ve açıklamasız "Diğer" yok.
    client.clock.set(datetime(2026, 12, 23, 12, tzinfo=UTC))
    await _giris(client, "teknisyen1")
    assert await _uyarilar(client) == {"harcirah.masrafim": 1}  # dönüş geçti, girilmedi
    assert (await _masraf(client, gid, "KONAKLAMA", 2500)).status_code == 200
    r = await _masraf(client, gid, "YAKIT", 800, tarih="2026-12-21")
    assert r.status_code == 200, r.text
    assert (await _masraf(client, gid, "DIGER", 50)).status_code == 400
    assert (await _masraf(client, gid, "ULASIM", 50, tarih="2026-12-25")).status_code == 400
    d = r.json()
    assert not d["tam"] and d["tahmini_toplam"] is None and len(d["kisiler"]) == 1
    yakit = next(m for m in _kisi(d, tek.id)["masraflar"] if m["kalem"] == "YAKIT")
    r = await client.get(f"{AK}/masraflar/{yakit['id']}/fis")
    assert r.status_code == 200 and r.content == PNG
    liste = (await client.get(f"{AK}/gorevlendirmeler", params={"kapsam_": "benim"})).json()
    assert [g["id"] for g in liste] == [gid]
    assert Decimal(str(liste[0]["benim"]["masraf"])) == 3300
    assert (
        await client.get(f"{AK}/gorevlendirmeler", params={"kapsam_": "tum"})
    ).status_code == 403
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/masraf-gonder")
    assert r.status_code == 200
    assert (await _masraf(client, gid, "ULASIM", 50)).status_code == 409

    # Başkası fişi göremez; herkes göndermeden kapanış yok.
    await _giris(client, "sef1")
    assert (await client.get(f"{AK}/masraflar/{yakit['id']}/fis")).status_code == 404
    await _giris(client, "yonetici")
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/kapanisa-gonder", json={})
    assert r.status_code == 409 and "göndermedi" in r.json()["detail"]
    await _giris(client, "sef1")
    assert (await client.post(f"{AK}/gorevlendirmeler/{gid}/masraf-gonder")).status_code == 200

    # Şef: yakıtı reddeder, teknisyene iade eder; teknisyen ekleyip yeniden gönderir.
    await _giris(client, "yonetici")
    assert (await _uyarilar(client)).get("harcirah.kapanisa_hazir") == 1
    r = await client.post(f"{AK}/masraflar/{yakit['id']}/red", json={"gerekce": "Fiş okunmuyor"})
    assert r.status_code == 200, r.text
    r = await client.post(
        f"{AK}/gorevlendirmeler/{gid}/kisiler/{tek.id}/iade", json={"notu": "Taksi fişi eksik"}
    )
    assert _kisi(r.json(), tek.id)["iade_notu"] == "Taksi fişi eksik"
    await _giris(client, "teknisyen1")
    assert (await _masraf(client, gid, "ULASIM", 300, tarih="2026-12-21")).status_code == 200
    await client.post(f"{AK}/gorevlendirmeler/{gid}/masraf-gonder")

    # Şef gün sayısını düzeltip kapanışa gönderir; finans kapatır.
    await _giris(client, "yonetici")
    r = await client.post(
        f"{AK}/gorevlendirmeler/{gid}/kapanisa-gonder",
        json={"gercek_gunler": {str(tek.id): 4}},
    )
    assert r.json()["durum"] == "MASRAF_FINANSTA", r.text
    await _giris(client, "finans1")
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/kapanis-karari", json={"onay": True})
    d = r.json()
    assert d["durum"] == "KAPANDI", r.text
    t, s_ = _kisi(d, tek.id), _kisi(d, sef.id)
    # Teknisyen: 4 gün × 1000 + konaklama 2500 + ulaşım 300 (yakıt reddedildi) − avans 3000.
    assert (t["gun"], Decimal(str(t["hak"])), Decimal(str(t["net"]))) == (
        4,
        Decimal("6800"),
        Decimal("3800"),
    )
    assert Decimal(str(t["reddedilen"])) == 800
    # Şef: 3 gün × 1200, masraf ve avans yok.
    assert Decimal(str(s_["net"])) == Decimal("3600")

    # İş maliyetine artık gerçekleşen girer (tahmini 23 050 yerine).
    assert (await svc.toplamlar(db, [o["so"].id]))[o["so"].id] == Decimal("10400")

    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/kisiler/{tek.id}/odeme", json={})
    assert _kisi(r.json(), tek.id)["odeme_at"] is not None
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/kisiler/{tek.id}/odeme", json={})
    assert r.status_code == 409
    liste = (await client.get(f"{AK}/gorevlendirmeler", params={"kapsam_": "tum"})).json()
    assert liste[0]["odenmeyen_sayisi"] == 1
    assert Decimal(str(liste[0]["gerceklesen_toplam"])) == Decimal("10400")

    eylemler = set(
        (
            await db.scalars(
                select(AuditLog.action).where(AuditLog.action.like("servis.harcirah_%"))
            )
        ).all()
    )
    assert {
        "servis.harcirah_mudur_red",
        "servis.harcirah_finans_onay",
        "servis.harcirah_avans",
        "servis.harcirah_masraf_red",
        "servis.harcirah_kapandi",
        "servis.harcirah_odeme",
    } <= eylemler


async def test_gorunurluk_ve_geri_alma(client, ortam, kullanici_ac):
    gid = await _gorevlendirme_ac(client, ortam)
    await kullanici_ac("yabanci", "SERVIS_TEKNISYEN")
    await _giris(client, "yabanci")
    assert (await client.get(f"{AK}/gorevlendirmeler/{gid}")).status_code == 404
    assert (await client.get(f"{AK}/gorevlendirmeler")).json() == []
    # Üye yalnız kendi satırını görür.
    await _giris(client, "teknisyen1")
    d = (await client.get(f"{AK}/gorevlendirmeler/{gid}")).json()
    assert [k["user_id"] for k in d["kisiler"]] == [ortam["tek"].id]
    assert not d["yetkiler"]["masraf_girer"]
    assert (await client.post(f"{AK}/gorevlendirmeler/{gid}/onaya-gonder")).status_code == 404
    # Şef onaya gönderdiğini avans/masraf yokken geri alır, yeniden düzenler.
    await _giris(client, "yonetici")
    await client.post(f"{AK}/gorevlendirmeler/{gid}/onaya-gonder")
    r = await client.post(f"{AK}/gorevlendirmeler/{gid}/geri-al")
    assert r.status_code == 200 and r.json()["durum"] == "TASLAK"
    r = await client.put(f"{ON}/isler/{ortam['so'].id}", json=_girdi(ortam, arac_km=1000))
    assert r.status_code == 200, r.text
