"""Personel zimmeti (İK ekleri 2026-12-16, Z1/Z2).

Kilitlenenler:
- Zimmet vermek / iade almak / hepsini görmek `zimmet.yonet` ister; kişi
  kendisininkini, yönetici doğrudan bağlılarınınkini izinsiz görür, başkasının
  zimmetini göremez.
- Form gönderilemese de (girişi kapalı personel, PDF üretilemiyor) zimmet
  KAYDEDİLİR; yanıt nedenini `form_hatasi` ile söyler, onay "Form gönderilmedi".
- Form ZIMMET belgesi olarak gider; kişinin onayı/itirazı listeye yansır
  (onay durumu belgeden okunur).
- İade: hasarlı/kayıpta açıklama zorunlu; ikinci iade 409.
- İşten çıkış önizlemesi açık zimmeti uyarır.
"""

from datetime import date

import pytest
from sqlalchemy import select

from app.models import IkBelge, User
from app.services import pdf as pdf_svc
from tests.integration.test_personel import _giris, _personel

pytestmark = pytest.mark.integration

# conftest FakeClock: 2026-01-01 (UTC) → yerel gün de 2026-01-01.
BUGUN = "2026-01-01"


@pytest.fixture(autouse=True)
def _sahte_pdf(monkeypatch):
    async def _sahte(sablon, **baglam):
        assert sablon == "zimmet_formu.html"
        assert baglam["kalemler"]
        return b"%PDF-1.4 sahte zimmet formu"

    monkeypatch.setattr(pdf_svc, "pdf_uret_async", _sahte)


@pytest.fixture
async def ortam(db, kullanici_ac):
    ik = await kullanici_ac("ik_uzmani", "IK")
    satis = await kullanici_ac("satisci", "SATIS")
    mudur = await kullanici_ac("mudur", "SATIS")
    calisan = await kullanici_ac("calisan", "SATIS")
    calisan.yonetici_id = mudur.id
    sahaci = await _personel(db, "Girissiz Saha", "GUVENLIK", sicil_no="G-7")
    await db.commit()
    return {"ik": ik, "satis": satis, "mudur": mudur, "calisan": calisan, "sahaci": sahaci}


def _teslim(user_id: int, **kw):
    return {
        "user_id": user_id,
        "teslim_tarihi": kw.pop("teslim_tarihi", BUGUN),
        "kalemler": kw.pop(
            "kalemler",
            [
                {"kategori_kod": "TELEFON", "tanim": "iPhone 13", "seri_no": "354000000000001"},
                {"kategori_kod": "KKD", "tanim": "İş ayakkabısı", "adet": 2},
            ],
        ),
        **kw,
    }


async def _ver(client, user_id: int, **kw):
    cevap = await client.post("/api/zimmet/teslimler", json=_teslim(user_id, **kw))
    assert cevap.status_code == 201, cevap.text
    return cevap.json()


class TestYetki:
    async def test_satis_zimmet_veremez(self, client, ortam):
        await _giris(client, "satisci")
        cevap = await client.post("/api/zimmet/teslimler", json=_teslim(ortam["calisan"].id))
        assert cevap.status_code == 403
        assert (await client.get("/api/zimmet?kapsam=tum")).status_code == 403

    async def test_kisi_kendini_yonetici_ekibini_gorur(self, client, ortam):
        await _giris(client, "ik_uzmani")
        await _ver(client, ortam["calisan"].id)
        await client.post("/api/auth/logout")

        await _giris(client, "calisan")
        benim = (await client.get("/api/zimmet?kapsam=benim")).json()
        assert {z["tanim"] for z in benim} == {"iPhone 13", "İş ayakkabısı"}
        await client.post("/api/auth/logout")

        await _giris(client, "mudur")
        assert len((await client.get("/api/zimmet?kapsam=ekibim")).json()) == 2
        assert (await client.get("/api/zimmet?kapsam=benim")).json() == []
        await client.post("/api/auth/logout")

        await _giris(client, "satisci")
        assert (await client.get("/api/zimmet?kapsam=ekibim")).json() == []
        teslim_id = benim[0]["teslim_id"]
        assert (await client.get(f"/api/zimmet/teslimler/{teslim_id}/form")).status_code == 404


class TestVerVeOnay:
    async def test_form_gider_onay_listeye_yansir(self, client, db, ortam):
        await _giris(client, "ik_uzmani")
        sonuc = await _ver(client, ortam["calisan"].id)
        assert sonuc["form_hatasi"] is None
        satirlar = (await client.get("/api/zimmet?kapsam=tum")).json()
        assert {s["onay_durumu"] for s in satirlar} == {"ONAY_BEKLIYOR"}

        belge = await db.scalar(select(IkBelge).where(IkBelge.user_id == ortam["calisan"].id))
        assert belge is not None and belge.mime_type == "application/pdf"
        belge.durum = "ONAYLANDI"
        await db.commit()
        satirlar = (await client.get("/api/zimmet?kapsam=tum")).json()
        assert {s["onay_durumu"] for s in satirlar} == {"ONAYLANDI"}

        # Form ikinci kez gönderilmez.
        cevap = await client.post(f"/api/zimmet/teslimler/{sonuc['teslim_id']}/onaya-gonder")
        assert cevap.status_code == 409

    async def test_girissiz_personelde_kayit_yapilir_form_gitmez(self, client, db, ortam):
        await _giris(client, "ik_uzmani")
        sonuc = await _ver(client, ortam["sahaci"].id)
        assert "girişi kapalı" in sonuc["form_hatasi"]
        satirlar = (await client.get(f"/api/zimmet?kapsam=tum&kisi_id={ortam['sahaci'].id}")).json()
        assert len(satirlar) == 2
        assert {s["onay_durumu"] for s in satirlar} == {"FORM_YOK"}
        form = await client.get(f"/api/zimmet/teslimler/{sonuc['teslim_id']}/form")
        assert form.status_code == 200
        assert "Girissiz Saha" in form.text and "iPhone 13" in form.text

    async def test_pdf_uretilemezse_kayit_kalir(self, client, monkeypatch, ortam):
        async def _bozuk(*a, **k):
            raise pdf_svc.PdfUretilemedi("yok")

        monkeypatch.setattr(pdf_svc, "pdf_uret_async", _bozuk)
        await _giris(client, "ik_uzmani")
        sonuc = await _ver(client, ortam["calisan"].id)
        assert "üretilemedi" in sonuc["form_hatasi"]
        satirlar = (await client.get("/api/zimmet?kapsam=tum")).json()
        assert len(satirlar) == 2 and satirlar[0]["onay_durumu"] == "FORM_YOK"

    @pytest.mark.parametrize(
        "degisiklik,mesaj",
        [
            ({"kalemler": [{"kategori_kod": "UYDURMA", "tanim": "Bir şey"}]}, "Bilinmeyen"),
            ({"teslim_tarihi": "2999-01-01"}, "ileri"),
        ],
    )
    async def test_gecersiz_girdi_400(self, client, ortam, degisiklik, mesaj):
        await _giris(client, "ik_uzmani")
        cevap = await client.post(
            "/api/zimmet/teslimler", json=_teslim(ortam["calisan"].id, **degisiklik)
        )
        assert cevap.status_code == 400, cevap.text
        assert mesaj in cevap.json()["detail"]


class TestIade:
    async def test_iade_ve_kurallari(self, client, ortam):
        await _giris(client, "ik_uzmani")
        await _ver(client, ortam["calisan"].id)
        kalem = (await client.get("/api/zimmet?kapsam=tum")).json()[0]
        bugun = BUGUN

        cevap = await client.post(
            f"/api/zimmet/{kalem['id']}/iade", json={"durum": "HASARLI", "tarih": bugun}
        )
        assert cevap.status_code == 400  # açıklama zorunlu
        cevap = await client.post(
            f"/api/zimmet/{kalem['id']}/iade",
            json={"durum": "HASARLI", "tarih": bugun, "notu": "Ekran kırık"},
        )
        assert cevap.status_code == 200, cevap.text
        cevap = await client.post(
            f"/api/zimmet/{kalem['id']}/iade", json={"durum": "SAGLAM", "tarih": bugun}
        )
        assert cevap.status_code == 409

        acik = (await client.get("/api/zimmet?kapsam=tum&durum=ACIK")).json()
        iade = (await client.get("/api/zimmet?kapsam=tum&durum=IADE")).json()
        assert len(acik) == 1 and len(iade) == 1
        assert iade[0]["iade_durumu"] == "HASARLI" and iade[0]["iade_alan"]


class TestCikis:
    async def test_cikis_onizlemesi_acik_zimmeti_uyarir(self, client, ortam):
        await _giris(client, "ik_uzmani")
        await _ver(client, ortam["sahaci"].id)
        cevap = await client.get(f"/api/personel/{ortam['sahaci'].id}/cikis-onizleme")
        assert cevap.status_code == 200, cevap.text
        assert any("zimmet" in u for u in cevap.json()["uyarilar"])


async def test_ayrilmis_personele_zimmet_verilemez(client, db, ortam):
    kisi: User = ortam["sahaci"]
    kisi.is_active = False
    kisi.ayrilis_tarihi = date(2026, 1, 1)
    kisi.ayrilis_nedeni = "ISTIFA"
    await db.commit()
    await _giris(client, "ik_uzmani")
    cevap = await client.post("/api/zimmet/teslimler", json=_teslim(kisi.id))
    assert cevap.status_code == 400
