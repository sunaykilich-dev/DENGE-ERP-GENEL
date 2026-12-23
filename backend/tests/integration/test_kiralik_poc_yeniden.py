"""Kiralık P.O.C. listesi yalnız bir kez işlenir (göç fdt000000001'in koruması)."""

import pytest
from kiralama_ortak import depo_ac, istemci, kiralik_urun_ac, stok_gir
from sqlalchemy import select

from app.migration.kiralik_poc import KAYNAK, daha_once_islendi
from app.models import RentalAsset

pytestmark = pytest.mark.integration


async def test_listenin_izi_varsa_islenmis_sayilir(client, kullanici_ac, db) -> None:
    await kullanici_ac("poc_yon", "SERVIS_YONETICI")
    ist = await istemci("poc_yon")
    depo = await depo_ac(db, "KRL-POC", birim="GUVENLIK")
    urun = await kiralik_urun_ac(db, "POC-TELSIZ", seri=True)
    await stok_gir(ist, urun, depo, seriler=["POC-1"])
    await ist.aclose()
    assert await daha_once_islendi(db) is False

    cihaz = await db.scalar(select(RentalAsset).where(RentalAsset.product_id == urun.id))
    cihaz.notes = f"önceki not\n{KAYNAK}: Demo"
    await db.flush()
    assert await daha_once_islendi(db) is True
