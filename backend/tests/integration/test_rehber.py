"""Şirket rehberi ve organizasyon şeması (İK ekleri 2026-12-16, O1/R1).

Kilitlenenler:
- Rehberi oturum açmış herkes görür (personel.gor olmayan satışçı da);
  çıktıda yalnız iş iletişimi + şema alanları vardır (sicil, not, rol YOK);
  ayrılmış personel listede yoktur.
- Şema sorunları ve santral yüklemesi `personel.yaz` ister.
- Dahili / iş cep normalleşir; bozuk değer 400.
- Santral yüklemesi önizlemede YAZMAZ; uygulamada yazar; birim kapsamlı
  yönetici kapsamı dışındaki kişiyi güncelleyemez (eşleşmeyen sayılır).
"""

from datetime import date
from io import BytesIO

import pytest
from openpyxl import Workbook

from tests.integration.test_personel import _birim, _giris, _istisna, _personel

pytestmark = pytest.mark.integration


def _excel(*satirlar) -> bytes:
    kitap = Workbook()
    sayfa = kitap.active
    for s in satirlar:
        sayfa.append(list(s))
    tampon = BytesIO()
    kitap.save(tampon)
    return tampon.getvalue()


@pytest.fixture
async def ortam(db, kullanici_ac):
    ik = await kullanici_ac("ik_uzmani", "IK")
    satis = await kullanici_ac("satisci", "SATIS")
    mudur = await _personel(db, "Ali Müdür", "GUVENLIK", sicil_no="G-1", unvan="Teknik Müdür")
    tekn = await _personel(db, "Veli Teknisyen", "GUVENLIK", sicil_no="G-2", yonetici_id=mudur.id)
    poc = await _personel(db, "Ayşe Poc", "POC", sicil_no="P-1", yonetici_id=mudur.id)
    eski = await _personel(
        db,
        "Eski Çalışan",
        "POC",
        sicil_no="P-9",
        is_active=False,
        ayrilis_tarihi=date(2026, 1, 1),
        ayrilis_nedeni="ISTIFA",
    )
    return {"ik": ik, "satis": satis, "mudur": mudur, "tekn": tekn, "poc": poc, "eski": eski}


class TestListe:
    async def test_herkes_gorur_ve_alanlar_sinirli(self, client, db, ortam):
        ortam["tekn"].dahili_no = "214"
        ortam["tekn"].email = "veli@ornek.test"
        await db.commit()
        await _giris(client, "satisci")
        cevap = await client.get("/api/rehber")
        assert cevap.status_code == 200, cevap.text
        satirlar = {s["ad"]: s for s in cevap.json()}
        assert "Eski Çalışan" not in satirlar
        veli = satirlar["Veli Teknisyen"]
        assert veli["dahili_no"] == "214"
        assert veli["email"] == "veli@ornek.test"
        assert veli["yonetici_id"] == ortam["mudur"].id
        assert set(veli) == {
            "id",
            "ad",
            "unvan",
            "birimler",
            "birincil_birim",
            "sirketler",
            "yonetici_id",
            "dahili_no",
            "is_cep",
            "email",
        }

    async def test_oturumsuz_401(self, client):
        assert (await client.get("/api/rehber")).status_code == 401


class TestSorunlar:
    async def test_satis_403(self, client, ortam):
        await _giris(client, "satisci")
        assert (await client.get("/api/rehber/sorunlar")).status_code == 403

    async def test_yoneticisiz_ve_ayrilmis_yonetici(self, client, db, ortam):
        ortam["poc"].yonetici_id = ortam["eski"].id
        await db.commit()
        await _giris(client, "ik_uzmani")
        cevap = await client.get("/api/rehber/sorunlar")
        assert cevap.status_code == 200, cevap.text
        kodlar = {(s["ad"], s["kod"]) for s in cevap.json()}
        assert ("Ali Müdür", "YONETICISIZ") in kodlar
        assert ("Ayşe Poc", "AYRILMIS_YONETICI") in kodlar
        assert not any(ad == "Veli Teknisyen" for ad, _ in kodlar)


class TestKartIletisim:
    async def test_normallesir(self, client, db, ortam):
        await _giris(client, "ik_uzmani")
        kisi = ortam["tekn"]
        cevap = await client.patch(
            f"/api/personel/{kisi.id}",
            json={"dahili_no": " 214 ", "is_cep": "+90 (532) 123 45 67", "version": kisi.version},
        )
        assert cevap.status_code == 200, cevap.text
        assert cevap.json()["dahili_no"] == "214"
        assert cevap.json()["is_cep"] == "05321234567"

    @pytest.mark.parametrize("alan,deger", [("dahili_no", "12a"), ("is_cep", "0212 555 44 33")])
    async def test_bozuk_400(self, client, ortam, alan, deger):
        await _giris(client, "ik_uzmani")
        kisi = ortam["tekn"]
        cevap = await client.patch(
            f"/api/personel/{kisi.id}", json={alan: deger, "version": kisi.version}
        )
        assert cevap.status_code == 400, cevap.text


class TestSantralYukleme:
    async def _yukle(self, client, icerik: bytes, uygula: bool):
        return await client.post(
            f"/api/rehber/ice-aktar?uygula={str(uygula).lower()}",
            files={"file": ("santral.xlsx", icerik, "application/octet-stream")},
        )

    async def test_onizleme_yazmaz_uygula_yazar(self, client, db, ortam):
        icerik = _excel(
            ("Sicil No", "Ad Soyad", "Dahili", "İş Cep"),
            ("G-2", None, 214, "5321234567"),
            (None, "ayşe POC", "215", None),
            ("X-404", "Bilinmeyen Kişi", "999", None),
            ("G-1", None, "1a", None),
        )
        await _giris(client, "ik_uzmani")
        cevap = await self._yukle(client, icerik, uygula=False)
        assert cevap.status_code == 200, cevap.text
        sonuc = cevap.json()
        assert sonuc["uygulandi"] is False
        assert {g["ad"] for g in sonuc["guncellenecek"]} == {"Veli Teknisyen", "Ayşe Poc"}
        assert [e["excel_satiri"] for e in sonuc["eslesmeyen"]] == [4]
        assert [h["excel_satiri"] for h in sonuc["hatali"]] == [5]
        await db.refresh(ortam["tekn"])
        assert ortam["tekn"].dahili_no is None

        cevap = await self._yukle(client, icerik, uygula=True)
        assert cevap.status_code == 200, cevap.text
        await db.refresh(ortam["tekn"])
        await db.refresh(ortam["poc"])
        assert (ortam["tekn"].dahili_no, ortam["tekn"].is_cep) == ("214", "05321234567")
        assert ortam["poc"].dahili_no == "215"

    async def test_mukerrer_dahili_uyarir(self, client, db, ortam):
        ortam["mudur"].dahili_no = "200"
        await db.commit()
        icerik = _excel(("Sicil No", "Dahili"), ("G-2", "200"))
        await _giris(client, "ik_uzmani")
        sonuc = (await self._yukle(client, icerik, uygula=False)).json()
        assert sonuc["mukerrer_dahili"] == [
            {"dahili_no": "200", "kisiler": ["Ali Müdür", "Veli Teknisyen"]}
        ]

    async def test_baslik_yoksa_400(self, client, ortam):
        await _giris(client, "ik_uzmani")
        cevap = await self._yukle(client, _excel(("Bir", "Iki"), ("a", "b")), uygula=False)
        assert cevap.status_code == 400

    async def test_satis_403(self, client, ortam):
        await _giris(client, "satisci")
        cevap = await self._yukle(client, _excel(("Sicil No", "Dahili")), uygula=False)
        assert cevap.status_code == 403

    async def test_kapsamli_yonetici_kapsam_disini_yazamaz(self, client, db, kullanici_ac, ortam):
        sef = await kullanici_ac("guv_sef", "SERVIS_SEF")
        await _birim(db, sef, "GUVENLIK")
        await _istisna(db, sef, "personel.yaz")
        icerik = _excel(("Sicil No", "Dahili"), ("G-2", "214"), ("P-1", "215"))
        await _giris(client, "guv_sef")
        sonuc = (await self._yukle(client, icerik, uygula=True)).json()
        assert [g["ad"] for g in sonuc["guncellenecek"]] == ["Veli Teknisyen"]
        assert [e["kisi"] for e in sonuc["eslesmeyen"]] == ["P-1"]
        await db.refresh(ortam["poc"])
        assert ortam["poc"].dahili_no is None
