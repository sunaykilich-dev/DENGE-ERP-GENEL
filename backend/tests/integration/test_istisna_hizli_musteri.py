"""İstisnayla verilen hesap yetkisi servis "Hızlı ekle"yi açar (2026-12-02 bildirimi).

Bildirim: Servis Şefi'ne (Hakan Erdal) Hesaplar yetkileri kullanıcı
istisnası olarak verildi; servis işi formunda "Hızlı ekle" ile yeni hesap
açamadı. Akış yönetici ekranındaki gibi uçtan uca sınanır: yönetici
`PUT /kullanicilar/{id}/izinler` ile verir, şef yeniden girer, giriş
yanıtındaki izin listesi (ön yüz düğmeyi buna göre çizer) ve sunucu ucu bakılır.
"""

import pytest

pytestmark = pytest.mark.integration

ANA = "/api/teknik-servis/ana-veri"


async def _giris(client, username: str):
    client.cookies.clear()
    r = await client.post("/api/auth/login", json={"username": username, "password": "parola1234"})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("kod", ["hesap.kart_yaz", "hesap.yaz"])
async def test_istisnayla_hesap_yetkisi_alan_sef_hizli_musteri_acar(client, kullanici_ac, kod):
    await kullanici_ac("yonetici", "ADMIN")
    sef = await kullanici_ac("sef", "SERVIS_SEF")

    giris = await _giris(client, "sef")
    assert kod not in giris["user"]["permissions"]
    r = await client.post(f"{ANA}/hizli-musteri", json={"unvan": "Önce Firma", "il": "Ankara"})
    assert r.status_code == 403

    await _giris(client, "yonetici")
    r = await client.put(
        f"/api/kullanicilar/{sef.id}/izinler",
        json=[{"permission_code": kod, "allow": True, "gerekce": "Servisten kart açar"}],
    )
    assert r.status_code == 200, r.text
    r = await client.get(f"/api/kullanicilar/{sef.id}/izinler")
    assert [i["permission_code"] for i in r.json()] == [kod]

    giris = await _giris(client, "sef")
    assert kod in giris["user"]["permissions"], "ön yüz düğmeyi bu listeye göre çizer"
    me = await client.get("/api/auth/me")
    assert kod in me.json()["permissions"]
    r = await client.post(f"{ANA}/hizli-musteri", json={"unvan": "Yeni Firma", "il": "Ankara"})
    assert r.status_code == 201, r.text
