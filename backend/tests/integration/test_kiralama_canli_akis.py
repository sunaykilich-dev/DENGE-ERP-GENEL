"""Canlıdaki kullanım biçimiyle kiralama uçtan uca (2026-12-02).

Canlıda fatih.bayindir (MONTAJ_KOORD, kapsam TÜMÜ, birim üyeliği MOBILITE,
kiralama izinleri kişiye özel) Yeni kiralama'da Birim listesini boş gördü.
Bu test aynı profildeki kullanıcıyla bütün zinciri sınar: açılış dosyası
(kiralama_aktarim) → katalog → kiralama → planla → tahsis → sevk → iade →
kontrol → kapanış; bariyer Elektronik'te (toplu), telsiz Telekom'da (seri).
"""

import io

import httpx
import pytest
from kiralama_ortak import URL, musteri_ac
from openpyxl import Workbook
from sqlalchemy import select

from app.models import (
    KullaniciSirketi,
    Product,
    StockMovement,
    UserPermission,
    UserUnit,
    Warehouse,
)

# Şirket süzgeci GERÇEK (conftest varsayılan testlerde kapatır; hata o yüzden kaçtı).
pytestmark = [pytest.mark.integration, pytest.mark.sirket_ayrimi]

BASLIK = [
    "Ürün Kodu",
    "Ürün Adı",
    "Şirket",
    "Kiralama Birimi",
    "Kategori",
    "Kiralama Deposu",
    "Kiralama Deposu Adı",
    "Seri No",
    "Adet",
    "Durum",
    "Kaynak Depo",
]


def _xlsx(satirlar: list[list]) -> bytes:
    wb = Workbook()
    for s in satirlar:
        wb.active.append(s)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


async def _fatih_benzeri(db, kullanici_ac) -> None:
    u = await kullanici_ac("fatih_benzeri", "MONTAJ_KOORD")
    db.add(UserUnit(user_id=u.id, birim="MOBILITE", is_primary=True))
    for s in ("ELEKTRONIK", "TELEKOM", "MOBILITE"):
        db.add(KullaniciSirketi(user_id=u.id, sirket_kod=s))
    for p in ("kiralama.gor", "kiralama.yaz", "kiralama.envanter", "kiralama.asama"):
        db.add(UserPermission(user_id=u.id, permission_code=p, allow=True))
    await db.commit()


async def _istemci() -> httpx.AsyncClient:
    from app.main import app

    ist = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"X-Requested-With": "fetch"},
    )
    r = await ist.post(
        "/api/auth/login", json={"username": "fatih_benzeri", "password": "parola1234"}
    )
    assert r.status_code == 200, r.text
    return ist


async def _sirket(ist, kod: str) -> None:
    r = await ist.put("/api/oturum/aktif-sirket", json={"kod": kod})
    assert r.status_code == 200, r.text


async def _yukle(ist, satirlar: list[list]) -> None:
    r = await ist.post(
        "/api/ice-aktarma/kiralama_aktarim",
        files={"file": ("k.xlsx", _xlsx([BASLIK, *satirlar]), "application/vnd.ms-excel")},
    )
    assert r.status_code == 201, r.text
    hatalar = [x["hatalar"] for x in r.json()["satirlar"] if x["hatalar"]]
    assert not hatalar, hatalar
    u = await ist.post(f"/api/ice-aktarma/partiler/{r.json()['parti']['id']}/uygula", json={})
    assert u.status_code == 200, u.text


async def test_fatih_benzeri_kullanici_bariyer_ve_telsiz_kiralar(client, db, kullanici_ac) -> None:
    await _fatih_benzeri(db, kullanici_ac)
    # Canlıdaki gibi: bariyer Elektronik stok deposunda, seri takipli açılmış.
    bry = Product(
        code="GUV.000444",
        name="BS 220 AKORDİYON BARİYER",
        sirket="ELEKTRONIK",
        type="CIHAZ_SERILI",
        identity_kind="SERI_NO",
    )
    tls = Product(
        code="HYTR.P30.0001",
        name="HYTERA P30 BASİC",
        sirket="TELEKOM",
        type="AKSESUAR",
        identity_kind="YOK",
    )
    elk = Warehouse(code="ELK-STOK", name="Elektronik Stok", birim="GUVENLIK")
    db.add_all([bry, tls, elk])
    await db.flush()
    db.add(
        StockMovement(
            product_id=bry.id, warehouse_id=elk.id, qty=414, reason="GIRIS", document_no="ACILIS"
        )
    )
    await db.commit()
    bry_id, tls_id = bry.id, tls.id
    musteri = await musteri_ac(db, "Fuar Organizasyon A.Ş.")
    ist = await _istemci()
    try:
        # Açılış dosyası Mobilite seçiliyken (girişteki varsayılan) yüklenir;
        # bariyer (Elektronik) ve telsiz (Telekom) aynı dosyada. Canlıda yönetici
        # şirket seçmeden yükleyince "bu birimde katalog yetkiniz yok" almıştı.
        me = (await ist.get("/api/auth/me")).json()
        assert me["aktif_sirket"] == "MOBILITE"
        await _yukle(
            ist,
            [
                [
                    "GUV.000444",
                    "",
                    "",
                    "BARIYER",
                    "Bariyer",
                    "KRL-BAR",
                    "Bariyer Kiralama Deposu",
                    "",
                    50,
                    "",
                    "ELK-STOK",
                ],
                *[
                    [
                        "HYTR.P30.0001",
                        "",
                        "",
                        "HABERLESME",
                        "Telsiz",
                        "KRL-HAB",
                        "Haberleşme Kiralama Deposu",
                        f"24D13A{i:04d}",
                        "",
                        "",
                        "",
                    ]
                    for i in range(3)
                ],
            ],
        )
        # Yükleme oturumun şirketini değiştirmez.
        assert (await ist.get("/api/auth/me")).json()["aktif_sirket"] == "MOBILITE"

        # --- Bariyer kiralaması: Elektronik seçiliyken -----------------------
        await _sirket(ist, "ELEKTRONIK")
        me = (await ist.get("/api/auth/me")).json()
        assert "BARIYER" in me["gorunur_birimler"]  # formun Birim listesi buradan
        katalog = (
            await ist.get(f"{URL}/katalog", params={"birim": "BARIYER", "aktif": "true"})
        ).json()
        assert [k["product_id"] for k in katalog] == [bry_id]
        depo = next(d for d in (await ist.get(f"{URL}/depolar")).json() if d["code"] == "KRL-BAR")

        r = await ist.post(
            URL,
            json={
                "birim": "BARIYER",
                "customer_id": musteri.id,
                "baslangic": "2026-12-17",
                "bitis": "2027-01-06",
                "kalemler": [{"product_id": bry_id, "qty": 10}],
            },
        )
        assert r.status_code == 201, r.text
        k = r.json()
        assert (await ist.post(f"{URL}/{k['id']}/planla")).status_code == 200
        r = await ist.post(
            f"{URL}/{k['id']}/tahsis",
            json={
                "satirlar": [
                    {"kalem_id": k["kalemler"][0]["id"], "depo_id": depo["id"], "adet": 10}
                ]
            },
        )
        assert r.status_code == 200, r.text
        r = await ist.post(f"{URL}/{k['id']}/sevk", json={})
        assert r.status_code == 200, r.text
        t = r.json()["tahsisler"][0]["id"]
        r = await ist.post(
            f"{URL}/{k['id']}/iade",
            json={
                "satirlar": [
                    {"tahsis_id": t, "sonuc": "IADE_ALINDI", "depo_id": depo["id"], "adet": 10}
                ]
            },
        )
        assert r.status_code == 200, r.text
        r = await ist.post(
            f"{URL}/envanter/kontrol",
            json={
                "satirlar": [
                    {"product_id": bry_id, "depo_id": depo["id"], "adet": 10, "sonuc": "UYGUN"}
                ]
            },
        )
        assert r.status_code == 200, r.text
        r = await ist.post(f"{URL}/{k['id']}/kapat")
        assert r.status_code == 200 and r.json()["status"] == "KAPANDI", r.text

        # --- Telsiz: Telekom seçiliyken, POC listesindeki gibi seriyle -------
        await _sirket(ist, "TELEKOM")
        musteri_t = await musteri_ac(db, "Expo Ajans Ltd.")
        r = await ist.post(
            URL,
            json={
                "birim": "HABERLESME",
                "customer_id": musteri_t.id,
                "baslangic": "2026-12-17",
                "bitis": "2026-12-20",
                "kalemler": [{"product_id": tls_id, "qty": 2}],
            },
        )
        assert r.status_code == 201, r.text
        k = r.json()
        assert (await ist.post(f"{URL}/{k['id']}/planla")).status_code == 200
        cihazlar = [
            c["id"]
            for c in (await ist.get(f"{URL}/envanter", params={"durum": "HAZIR"})).json()
            if c["product_id"] == tls_id
        ]
        r = await ist.post(
            f"{URL}/{k['id']}/tahsis",
            json={
                "satirlar": [{"kalem_id": k["kalemler"][0]["id"], "kiralik_idler": cihazlar[:2]}]
            },
        )
        assert r.status_code == 200, r.text
        r = await ist.post(f"{URL}/{k['id']}/sevk", json={})
        assert r.status_code == 200 and r.json()["status"] == "SEVK_EDILDI", r.text
    finally:
        await ist.aclose()
    db.expire_all()
    assert (await db.get(Product, bry_id)).identity_kind == "YOK"
    kalan = await db.scalar(
        select(StockMovement.qty).where(
            StockMovement.product_id == bry_id, StockMovement.document_no == "KIRALAMA-AKTARIM"
        )
    )
    assert kalan == -50


async def test_uye_olunmayan_sirketin_birimi_acik_mesajla_reddedilir(
    client, db, kullanici_ac
) -> None:
    u = await kullanici_ac("fatih_benzeri", "MONTAJ_KOORD")
    db.add(UserUnit(user_id=u.id, birim="MOBILITE", is_primary=True))
    for s in ("ELEKTRONIK", "MOBILITE"):  # Telekom üyeliği YOK
        db.add(KullaniciSirketi(user_id=u.id, sirket_kod=s))
    db.add(UserPermission(user_id=u.id, permission_code="kiralama.envanter", allow=True))
    db.add(
        Product(
            code="TLS.X", name="Telsiz X", sirket="TELEKOM", type="AKSESUAR", identity_kind="YOK"
        )
    )
    await db.commit()
    ist = await _istemci()
    try:
        r = await ist.post(
            "/api/ice-aktarma/kiralama_aktarim",
            files={
                "file": (
                    "k.xlsx",
                    _xlsx(
                        [BASLIK, ["TLS.X", "", "", "HABERLESME", "Telsiz", "", "", "", "", "", ""]]
                    ),
                    "application/vnd.ms-excel",
                )
            },
        )
        u = await ist.post(f"/api/ice-aktarma/partiler/{r.json()['parti']['id']}/uygula", json={})
        assert u.status_code == 409, u.text
        assert "TELEKOM şirketine ait" in u.text and "üyeliğiniz" in u.text
    finally:
        await ist.aclose()
