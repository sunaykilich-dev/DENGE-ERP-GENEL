"""Liste ekranlarının Excel çıktısı (2026-12-16, `services/liste_excel`).

Kilitlenen riskler:

- Excel, ekrandaki listeyle AYNI satırları verir: liste fonksiyonu ekran
  süzgeçleriyle çağrılır (arama süzgeci Excel'e de uygulanır).
- Listeyi gören ama dışa aktarma izni (`rapor.disaaktar` /
  `servis_rapor.disaaktar`) olmayan 403 alır; liste ucunun izni de korunur.
- Her çıktı denetime yazılır; kişisel veri içerenler `is_personal_data`.
- Rota sırası: `/liste.xlsx`, `/{kimlik}` gibi dinamik rotalara düşmez.
"""

from io import BytesIO

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.models import Account, AuditLog

pytestmark = pytest.mark.integration

UCLAR = [
    ("/api/hesaplar/liste.xlsx", "accounts.disa_aktar", "Unvan"),
    ("/api/cihazlar/liste.xlsx", "devices.disa_aktar", "Kimlik"),
    ("/api/hatlar/liste.xlsx", "sim_cards.disa_aktar", "Numara"),
    ("/api/araclar/liste.xlsx", "vehicles.disa_aktar", "Plaka"),
    ("/api/rma/liste.xlsx", "rma_cases.disa_aktar", "RMA no"),
    ("/api/is-emirleri/liste.xlsx", "work_orders.disa_aktar", "İş no"),
    ("/api/tahsilat/liste.xlsx", "payments.disa_aktar", "Tarih"),
    ("/api/alt-stoklar/liste.xlsx", "warehouses.disa_aktar", "Kod"),
    ("/api/denetim/liste.xlsx", "audit_logs.disa_aktar", "Zaman"),
    ("/api/izin/liste.xlsx?kapsam=tum", "izin_talepleri.disa_aktar", "Personel"),
    ("/api/izin/liste.xlsx?kapsam=benim", "izin_talepleri.disa_aktar", "Personel"),
    (
        "/api/kiralama/envanter/bakiyeler.xlsx?sinif=HEPSI",
        "rental_assets.disa_aktar",
        "Ürün kodu",
    ),
]


async def _giris(client, username: str) -> None:
    cevap = await client.post(
        "/api/auth/login", json={"username": username, "password": "parola1234"}
    )
    assert cevap.status_code == 200, cevap.text


def _tablo(icerik: bytes) -> list[list]:
    sayfa = load_workbook(BytesIO(icerik)).active
    return [[h.value for h in satir] for satir in sayfa.iter_rows()]


async def test_butun_uclar_excel_verir_ve_denetime_yazar(client, db, kullanici_ac):
    await kullanici_ac("yonetici", "ADMIN")
    await _giris(client, "yonetici")
    for yol, eylem, ilk_baslik in UCLAR:
        cevap = await client.get(yol)
        assert cevap.status_code == 200, (yol, cevap.text)
        assert cevap.headers["content-type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )
        assert "attachment" in cevap.headers["content-disposition"]
        assert _tablo(cevap.content)[0][0] == ilk_baslik, yol
        kayit = await db.scalar(
            select(AuditLog).where(AuditLog.action == eylem).order_by(AuditLog.id.desc())
        )
        assert kayit is not None, eylem


async def test_excel_ekran_suzgecini_uygular(client, db, kullanici_ac):
    db.add_all(
        [
            Account(title="Excel Elma Ltd", is_musteri=True),
            Account(title="Excel Armut AŞ", is_musteri=True),
        ]
    )
    await db.commit()
    await kullanici_ac("yonetici", "ADMIN")
    await _giris(client, "yonetici")

    cevap = await client.get("/api/hesaplar/liste.xlsx", params={"q": "Elma"})
    assert cevap.status_code == 200
    unvanlar = [s[0] for s in _tablo(cevap.content)[1:]]
    assert unvanlar == ["Excel Elma Ltd"]

    kayit = await db.scalar(
        select(AuditLog)
        .where(AuditLog.action == "accounts.disa_aktar")
        .order_by(AuditLog.id.desc())
    )
    assert kayit.new_value == {"satir": 1, "suzgec": {"q": "Elma"}}
    assert kayit.is_personal_data is True


async def test_disa_aktarma_izni_olmayan_403_alir(client, rol_ac, kullanici_ac, db):
    from app.models import Role, User

    # Listeyi görür, dışa aktaramaz.
    await rol_ac("T_OKUR", ["hesap.gor", "cihaz.gor"])
    await kullanici_ac("okur", "ADMIN")
    okur = await db.scalar(select(User).where(User.username == "okur"))
    okur.role_id = (await db.scalar(select(Role).where(Role.code == "T_OKUR"))).id
    await db.commit()
    await _giris(client, "okur")

    assert (await client.get("/api/hesaplar")).status_code == 200
    assert (await client.get("/api/hesaplar/liste.xlsx")).status_code == 403
    assert (await client.get("/api/cihazlar/liste.xlsx")).status_code == 403
    # Görme izni olmayan liste de kapalı kalır.
    assert (await client.get("/api/hatlar/liste.xlsx")).status_code == 403


async def test_dis_aktarma_izni_tek_basina_listeyi_acmaz(client, rol_ac, kullanici_ac, db):
    from app.models import Role, User

    await rol_ac("T_AKTAR", ["rapor.disaaktar"])
    await kullanici_ac("aktarici", "ADMIN")
    kisi = await db.scalar(select(User).where(User.username == "aktarici"))
    kisi.role_id = (await db.scalar(select(Role).where(Role.code == "T_AKTAR"))).id
    await db.commit()
    await _giris(client, "aktarici")

    assert (await client.get("/api/hesaplar/liste.xlsx")).status_code == 403
    assert (await client.get("/api/denetim/liste.xlsx")).status_code == 403
    # Kendi izin talepleri herkese açık; tümü yalnız izin yöneticisine.
    assert (await client.get("/api/izin/liste.xlsx?kapsam=benim")).status_code == 200
    assert (await client.get("/api/izin/liste.xlsx?kapsam=tum")).status_code == 403


async def test_satir_siniri_asilinca_400(client, db, kullanici_ac, monkeypatch):
    """Sınırı aşan liste sessizce kesilmez: 400 ve süzgeç uyarısı."""
    from app.services import liste_excel

    db.add_all(
        [Account(title="Sınır Bir", is_musteri=True), Account(title="Sınır İki", is_musteri=True)]
    )
    await db.commit()
    monkeypatch.setattr(liste_excel, "AZAMI_SATIR", 1)
    await kullanici_ac("yonetici", "ADMIN")
    await _giris(client, "yonetici")
    cevap = await client.get("/api/hesaplar/liste.xlsx", params={"q": "Sınır"})
    assert cevap.status_code == 400
    assert "süzgeci daraltın" in cevap.text
