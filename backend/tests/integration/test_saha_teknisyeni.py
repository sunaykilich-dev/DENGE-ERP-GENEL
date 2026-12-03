"""Saha Teknisyeni rolü (2026-12-03 sahip kararı).

Kendisine tayin edilen işi görür, takip eder, formları (not, fotoğraf, seri,
müşteri onayı, durum) doldurur ve TAMAMLANDI yapar. Yeni iş AÇAMAZ, iş
başlığını düzenleyemez, bağlı yeni iş açamaz; kapatma ve iptal şefte kalır.
Tayinsiz iş görünmez (KENDI_ISLERI).
"""

import pytest
from servis_yardimci import acilis, giris, musteri, tazele

from app.permissions import ROLES

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"0" * 64
SONUC = {
    "sonuc": "COZULDU",
    "cozum_kanali": "YERINDE",
    "yapilan_islem": "Kablo yenilendi",
    "sure_eksik_onay": True,
}


def test_rol_is_acmaz_kapatmaz():
    _ad, izinler, kapsam = ROLES["SAHA_TEKNISYEN"]
    assert "servis.saha_yaz" in izinler and "servis.tamamla" in izinler
    assert "servis.yaz" not in izinler and "servis.kapat" not in izinler
    assert "servis.kurulum_ac" not in izinler and "servis.planla" not in izinler
    assert kapsam == "KENDI_ISLERI"


async def test_saha_teknisyeni_tayinli_isi_doldurur_ve_tamamlar(
    client, db, birimli_kullanici_ac, servis_isi_ac
):
    tek = await birimli_kullanici_ac(
        "saha_t", "SAHA_TEKNISYEN", ["GUVENLIK"], saha_rolu="TEKNISYEN"
    )
    so = await servis_isi_ac(atananlar=[tek])
    baska = await servis_isi_ac(konu="Başkasının işi")
    hesap = await musteri(db)
    await giris(client, "saha_t")

    # Yeni iş açamaz; tayinsiz işi göremez.
    r = await client.post(IS, json=acilis(hesap))
    assert r.status_code == 403
    assert (await client.get(f"{IS}/{baska.id}")).status_code == 404

    # Tayinli işi görür; genel durum düğmeleri yetkili gelir.
    r = await client.get(f"{IS}/{so.id}")
    assert r.status_code == 200, r.text
    assert any(g["uc"] == "genel" and g["yetkili"] for g in r.json()["gecisler"])

    # Takip: durum, not, fotoğraf.
    r = await client.post(f"{IS}/{so.id}/durum", json={"hedef": "ISLEMDE"})
    assert r.status_code == 200, r.text
    r = await client.post(f"{IS}/{so.id}/notlar", json={"metin": "Sahaya varıldı"})
    assert r.status_code == 201, r.text
    r = await client.post(
        f"/api/ekler/service_orders/{so.id}",
        params={"kind": "SERVIS_ONCESI"},
        files={"file": ("form.jpg", JPEG, "image/jpeg")},
    )
    assert r.status_code == 201, r.text

    # İş başlığı ve bağlı yeni iş `servis.yaz`'da kalır.
    r = await client.patch(f"{IS}/{so.id}", json={"konu": "Değiştirildi", "version": so.version})
    assert r.status_code == 403
    r = await client.post(f"{IS}/{so.id}/bagli-yeni-is", json={})
    assert r.status_code == 403

    # Tamamlar; kapatamaz/iptal edemez.
    r = await client.post(f"{IS}/{so.id}/sonuc", json=SONUC)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "TAMAMLANDI"
    assert (await client.post(f"{IS}/{so.id}/kapat", json={})).status_code == 403
    r = await client.post(f"{IS}/{so.id}/iptal", json={"gerekce": "deneme iptal"})
    assert r.status_code == 403
    so = await tazele(db, so)
    assert so.status == "TAMAMLANDI"


async def test_tayinsiz_ise_ek_yukleyemez(client, birimli_kullanici_ac, servis_isi_ac):
    await birimli_kullanici_ac("saha_t2", "SAHA_TEKNISYEN", ["GUVENLIK"], saha_rolu="TEKNISYEN")
    so = await servis_isi_ac()
    await giris(client, "saha_t2")
    r = await client.post(
        f"/api/ekler/service_orders/{so.id}",
        params={"kind": "SERVIS_ONCESI"},
        files={"file": ("form.jpg", JPEG, "image/jpeg")},
    )
    assert r.status_code == 404
