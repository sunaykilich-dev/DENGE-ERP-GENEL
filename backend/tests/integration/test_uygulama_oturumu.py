"""Android mesai uygulamasının oturumu: 90 gün, yalnız mesai uçları (30 Ara 2026)."""

from datetime import timedelta

import httpx
from sqlalchemy import select

from app.api.deps import UYGULAMA_YOLLARI
from app.models import Session as OturumModel
from app.models import Setting

DIS_IP = "203.0.113.7"


def _istemci(ip: str = DIS_IP) -> httpx.AsyncClient:
    from app.main import app

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(ip, 51000)),
        base_url="http://test",
        headers={"X-Requested-With": "fetch"},
    )


async def _giris(ist: httpx.AsyncClient, ad: str, istemci: str | None = "uygulama"):
    return await ist.post(
        "/api/auth/login", json={"username": ad, "password": "parola1234", "istemci": istemci}
    )


async def test_oturum_90_gun_yasar_sonra_duser(client, kullanici_ac, db) -> None:
    await kullanici_ac("ali", "SATIS")
    async with _istemci() as ist:
        assert (await _giris(ist, "ali")).status_code == 200
        oturum = (await db.scalars(select(OturumModel))).one()
        assert oturum.istemci == "UYGULAMA"
        assert oturum.expires_at - oturum.created_at == timedelta(days=90)
        client.clock.advance(days=89)
        assert (await ist.get("/api/pdks/bugun")).status_code == 200
        client.clock.advance(days=1, minutes=1)
        assert (await ist.get("/api/pdks/bugun")).status_code == 401


async def test_yalniz_mesai_uclari_acik(client, kullanici_ac) -> None:
    ik = await kullanici_ac("ik", "IK")
    async with _istemci() as ist:
        assert (await _giris(ist, "ik")).status_code == 200
        for yol in ("/api/auth/me", "/api/pdks/bugun", "/api/pdks/aydinlatma", "/api/pdks/ay"):
            assert (await ist.get(yol)).status_code == 200, yol
        # İK yetkisi olsa da uygulamadan başkasına ve yönetim uçlarına bakılamaz
        for yol in (
            "/api/kullanicilar",
            "/api/pdks/kisiler",
            "/api/pdks/gun",
            "/api/pdks/kapilar",
            f"/api/pdks/ay?kisi_id={ik.id}",
        ):
            y = await ist.get(yol)
            assert y.status_code == 403, yol
            assert y.json()["detail"]["kod"] == "UYGULAMA_KAPSAMI"
        y = await ist.post("/api/pdks/kapilar/yeni-qr", json={"ad": "Sahte"})
        assert y.status_code == 403
        y = await ist.post("/api/auth/parola", json={"mevcut": "parola1234", "yeni": "x"})
        assert y.status_code == 403
        assert (await ist.post("/api/auth/logout")).status_code == 200
        assert (await ist.get("/api/auth/me")).status_code == 401


async def test_ofise_bagli_rol_mobil_veriyle_yalniz_uygulamadan_girer(
    client, kullanici_ac, db
) -> None:
    await kullanici_ac("muhasebe", "MUHASEBE_DESTEK")
    db.add(Setting(key="ofis_ag_listesi", value=["10.0.0.0/8"]))
    await db.commit()
    async with _istemci() as ist:
        assert (await _giris(ist, "muhasebe", "mobil")).status_code == 403
        assert (await _giris(ist, "muhasebe")).status_code == 200
        assert (await ist.get("/api/pdks/bugun")).status_code == 200
        assert (await ist.get("/api/kullanicilar")).status_code == 403


async def test_acik_uclar_uygulamada_gercekten_var() -> None:
    from app.main import app

    yollar = app.openapi()["paths"]
    for metot, yol in UYGULAMA_YOLLARI:
        assert metot.lower() in yollar.get(yol, {}), (metot, yol)


async def test_uygulamadan_qrsiz_kayit_yazilamaz(client, kullanici_ac, db) -> None:
    await kullanici_ac("ali", "SATIS")
    async with _istemci() as ist:
        assert (await _giris(ist, "ali")).status_code == 200
        assert (await ist.post("/api/pdks/aydinlatma/okudum")).status_code == 200
        konum = {"enlem": 39.92, "boylam": 32.85, "dogruluk_m": 10}
        for govde in ({"yon": "GIRIS"}, {"yon": "GIRIS", "konum": konum}):
            y = await ist.post("/api/pdks/basis", json=govde)
            assert y.status_code == 422
            assert y.json()["detail"]["neden"] == "QR_GEREKLI"
        # Boş QR metni de kapı sayılmaz.
        y = await ist.post("/api/pdks/basis", json={"yon": "GIRIS", "qr_metni": "", "konum": konum})
        assert y.status_code == 400
        assert (await ist.get("/api/pdks/bugun")).json()["kayitlar"] == []
