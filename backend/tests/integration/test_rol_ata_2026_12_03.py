"""Tek seferlik saha ekibi rol ataması (`app.seeds.rol_ata_2026_12_03`)."""

import pytest
from sqlalchemy import select

from app.models import AuditLog, Role
from app.seeds.rol_ata_2026_12_03 import eslesir_mi, rolleri_ata

pytestmark = pytest.mark.integration


def test_ad_eslesmesi_ilk_ve_son_kelime():
    assert eslesir_mi("Burak Şahinbaş", "Burak Mehmet Şahinbaş")
    assert eslesir_mi("arda çiftçi", "ARDA ÇİFTÇİ")
    assert not eslesir_mi("Ali Kaya", "Ali Kayacan")  # tam kelime
    assert not eslesir_mi("Burak Şahinbaş", "Burak Yıldız")


async def _rol(db, user) -> str:
    await db.refresh(user)
    return await db.scalar(select(Role.code).where(Role.id == user.role_id))


async def test_onizleme_yazmaz_uygula_yazar_belirsizi_atlar(seeded, db, kullanici_ac):
    hakan = await kullanici_ac("hakan.erdal", "SERVIS_SEF")
    hakan.full_name = "Hakan Erdal"
    burak = await kullanici_ac("burak.sahinbas", "SERVIS_TEKNISYEN")
    burak.full_name = "Burak Mehmet Şahinbaş"
    ali1 = await kullanici_ac("ali.kaya", "ATOLYE")
    ali1.full_name = "Ali Kaya"
    ali2 = await kullanici_ac("ali.kaya2", "SERVIS_TEKNISYEN")
    ali2.full_name = "Ali Rıza Kaya"  # iki "Ali Kaya" → belirsiz, atlanır
    await db.commit()

    rapor = await rolleri_ata(db, uygula=False)
    assert await _rol(db, hakan) == "SERVIS_SEF"
    assert any(s.startswith("ATANACAK Hakan Erdal") for s in rapor)

    rapor = await rolleri_ata(db, uygula=True)
    assert await _rol(db, hakan) == "SAHA_OPERASYON_LIDERI"
    assert await _rol(db, burak) == "SAHA_TEKNISYEN"
    assert burak.saha_rolu == "TEKNISYEN" and hakan.saha_rolu == "SEF"
    assert await _rol(db, ali1) == "ATOLYE" and await _rol(db, ali2) == "SERVIS_TEKNISYEN"
    assert any(s.startswith("ATLANDI  Ali Kaya: 2 eşleşme") for s in rapor)
    assert any(s.startswith("ATLANDI  Onur Demir: 0") for s in rapor)
    kayitlar = (
        await db.scalars(select(AuditLog).where(AuditLog.action == "kullanici.rol_ata"))
    ).all()
    assert len(kayitlar) == 2

    # Ertuğrul: Haberleşme takım lideri (rol + birim üyeliği).
    ertugrul = await kullanici_ac("ertugrul.t", "SERVIS_OPERASYON")
    ertugrul.full_name = "Ertuğrul Test"
    await db.commit()
    rapor = await rolleri_ata(db, uygula=True)
    assert await _rol(db, ertugrul) == "SAHA_OPERASYON_LIDERI"
    await db.refresh(ertugrul, attribute_names=["birimler"])
    assert ertugrul.birim_kodlari == ["HABERLESME"]

    # Tekrar koşmak bir şey değiştirmez.
    rapor = await rolleri_ata(db, uygula=True)
    assert any(s.startswith("AYNI     Hakan Erdal") for s in rapor)
