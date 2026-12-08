"""Kurumsal İletişim rolü ve şirketler arası görev ataması (2026-12-08).

Görev panosu şirkete aittir ve yalnız o şirket etkinken görünür. Kurumsal
İletişim üç şirkete üye olur; kartı atanan kişinin şirketindeki panoda açar.
Karta, panonun şirketinde olmayan biri eklenemez (kartı hiç göremezdi). Kişi
listesi görev yazarına açıktır (eskiden yalnız sistem yöneticisi seçebiliyordu).
"""

import pytest

from app.models import KullaniciSirketi
from app.permissions import ROLES

pytestmark = [pytest.mark.integration, pytest.mark.sirket_ayrimi]

GOREV = "/api/gorevler"


async def _giris(client, username: str) -> None:
    client.cookies.clear()
    r = await client.post("/api/auth/login", json={"username": username, "password": "parola1234"})
    assert r.status_code == 200, r.text


async def _uyelik(db, user, *kodlar: str) -> None:
    for kod in kodlar:
        db.add(KullaniciSirketi(user_id=user.id, sirket_kod=kod))
    await db.commit()


async def _pano(client, sirket: str) -> dict:
    r = await client.put("/api/oturum/aktif-sirket", json={"kod": sirket})
    assert r.status_code == 200, r.text
    r = await client.post(f"{GOREV}/panolar", json={"title": f"{sirket} duyuruları"})
    assert r.status_code == 201, r.text
    return r.json()


def test_rol_gorev_yazar_ve_sirket_genelidir():
    ad, izinler, kapsam = ROLES["KURUMSAL_ILETISIM"]
    assert ad == "Kurumsal İletişim"
    assert set(izinler) == {"gorev.gor", "gorev.yaz"}
    assert kapsam == "TUMU"


async def test_uc_sirkete_gorev_atar_sirket_disina_atayamaz(client, db, kullanici_ac):
    ki = await kullanici_ac("kurumsal", "KURUMSAL_ILETISIM")
    await _uyelik(db, ki, "TELEKOM", "ELEKTRONIK", "MOBILITE")
    telekomcu = await kullanici_ac("telekomcu", "DEPO")
    await _uyelik(db, telekomcu, "TELEKOM")
    elektronikci = await kullanici_ac("elektronikci", "DEPO")
    await _uyelik(db, elektronikci, "ELEKTRONIK")
    await _giris(client, "kurumsal")

    # Telekom panosu: kişi listesi yalnız Telekom'dakiler (ve atayanın kendisi).
    pano = await _pano(client, "TELEKOM")
    r = await client.get(f"{GOREV}/panolar/{pano['id']}/kisiler")
    assert r.status_code == 200, r.text
    adlar = {k["id"] for k in r.json()}
    assert telekomcu.id in adlar and ki.id in adlar
    assert elektronikci.id not in adlar

    kolon = pano["kolonlar"][0]["id"]
    r = await client.post(
        f"{GOREV}/panolar/{pano['id']}/kartlar",
        json={"column_id": kolon, "title": "Bayram mesajı", "uyeler": [telekomcu.id]},
    )
    assert r.status_code == 201, r.text
    kart = r.json()
    assert [u["id"] for u in kart["uyeler"]] == [telekomcu.id]

    # Başka şirketin kişisi bu panodaki karta eklenemez.
    r = await client.patch(
        f"{GOREV}/kartlar/{kart['id']}",
        json={"uyeler": [telekomcu.id, elektronikci.id], "version": kart["version"]},
    )
    assert r.status_code == 400
    assert "şirketinde değil" in r.json()["detail"]

    # Elektronik panosunda Elektronik kişisine atanır.
    pano2 = await _pano(client, "ELEKTRONIK")
    r = await client.post(
        f"{GOREV}/panolar/{pano2['id']}/kartlar",
        json={
            "column_id": pano2["kolonlar"][0]["id"],
            "title": "Fuar duyurusu",
            "uyeler": [elektronikci.id],
        },
    )
    assert r.status_code == 201, r.text

    # Atanan kişi kendi şirketinde kartı görür.
    await _giris(client, "elektronikci")
    await client.put("/api/oturum/aktif-sirket", json={"kod": "ELEKTRONIK"})
    r = await client.get(f"{GOREV}/panolar/{pano2['id']}/kartlar")
    assert r.status_code == 200, r.text
    assert [k["title"] for k in r.json()] == ["Fuar duyurusu"]
