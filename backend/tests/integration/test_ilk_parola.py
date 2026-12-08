"""Tek seferlik ortak ilk parola (`app.seeds.ilk_parola`, 2026-12-08)."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.clock import FakeClock
from app.models import AuditLog
from app.seeds.ilk_parola import ilk_parola_ata
from app.services import auth as auth_service

pytestmark = pytest.mark.integration

PAROLA = "Ortak-ilk-2026"


async def test_yalniz_hic_girmemis_admin_olmayanlara_gecici_parola(seeded, db, kullanici_ac):
    an = datetime(2026, 12, 8, 9, 0, tzinfo=UTC)
    clock = FakeClock(an)
    yeni = await kullanici_ac("yeni.kisi", "SAHA_TEKNISYEN", password="eski-parola-123")
    giren = await kullanici_ac("giren.kisi", "SAHA_TEKNISYEN", password="kendi-parolam-1")
    giren.son_giris_at = an - timedelta(days=1)
    admin = await kullanici_ac("yonetici", "ADMIN", password="admin-parola-12")
    girissiz = await kullanici_ac("girissiz", "SAHA_TEKNISYEN", password="girissiz-par-1")
    girissiz.giris_acik = False
    await db.commit()

    # Önizleme hiçbir şey yazmaz.
    rapor = await ilk_parola_ata(db, None, clock=clock)
    assert rapor == ["ATANACAK Yeni.Kisi (yeni.kisi)"]
    await db.refresh(yeni)
    assert auth_service.verify_password("eski-parola-123", yeni.password_hash)

    # Kısa parola reddedilir.
    assert (await ilk_parola_ata(db, "kisa", clock=clock))[0].startswith("HATA")

    rapor = await ilk_parola_ata(db, PAROLA, clock=clock, gun=7)
    assert rapor == ["ATANDI   Yeni.Kisi (yeni.kisi)"]
    for k in (yeni, giren, admin, girissiz):
        await db.refresh(k)
    assert auth_service.verify_password(PAROLA, yeni.password_hash)
    assert yeni.parola_degismeli is True
    assert yeni.gecici_parola_bitis == an + timedelta(days=7)
    # Kendi parolasını kullanan, ADMIN ve girişi kapalı kişi değişmez.
    assert auth_service.verify_password("kendi-parolam-1", giren.password_hash)
    assert auth_service.verify_password("admin-parola-12", admin.password_hash)
    assert auth_service.verify_password("girissiz-par-1", girissiz.password_hash)

    kayit = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "kullanici.ilk_parola"))
    ).all()
    assert len(kayit) == 1 and PAROLA not in str(kayit[0].new_value)


async def test_ilk_parola_ile_giris_parola_degistirmeye_zorlar(client, db, kullanici_ac):
    yeni = await kullanici_ac("ilk.giris", "SAHA_TEKNISYEN", password="eski-parola-123")
    await ilk_parola_ata(db, PAROLA, clock=client.clock)
    await db.refresh(yeni)
    r = await client.post("/api/auth/login", json={"username": "ilk.giris", "password": PAROLA})
    assert r.status_code == 200, r.text
    assert r.json()["user"]["parola_degismeli"] is True
