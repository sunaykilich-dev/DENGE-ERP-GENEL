"""Kapatılan işi saha takım lideri ve üstü görür (2026-12-25 sahip kararı;
`servis.kapali_gor`, migration fdu000000001).

Teknisyen kendi işini TAMAMLANDI'da görmeye devam eder; iş KAPATILDI olunca
liste, tek kayıt, geçmiş işler ve sayılardan birlikte çıkar.
"""

import pytest
from servis_yardimci import giris, teknisyen
from sqlalchemy import select

from app.models import Role, ServiceOrder
from app.permissions import KAPALI_IS_GORMEYEN_ROLLER, ROLES, permissions_of
from app.services.teknik_servis import kapsam, parca

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"
IZIN = "servis.kapali_gor"


async def _idler(client, **p) -> set[int]:
    r = await client.get(IS, params=p)
    assert r.status_code == 200, r.text
    return {k["id"] for k in r.json()}


def test_varsayilan_roller() -> None:
    for rol in ("ADMIN", "SERVIS_YONETICI", "SERVIS_SEF", "SAHA_OPERASYON_LIDERI"):
        assert IZIN in permissions_of(rol), rol
    for rol in KAPALI_IS_GORMEYEN_ROLLER:
        assert rol in ROLES and IZIN not in permissions_of(rol), rol


async def test_goc_rolleri_koddakiyle_ayni(db) -> None:
    for rol in (await db.scalars(select(Role).where(Role.code.in_(list(ROLES))))).unique():
        kodlar = {p.permission_code for p in rol.permissions}
        assert (IZIN in kodlar) == (IZIN in permissions_of(rol.code)), rol.code


@pytest.mark.parametrize("rol", ["SERVIS_TEKNISYEN", "SAHA_TEKNISYEN"])
async def test_teknisyen_kapatilan_isi_gormez(
    client, db, birimli_kullanici_ac, servis_isi_ac, rol
) -> None:
    tek = await birimli_kullanici_ac("kg_tek", rol, ["GUVENLIK"], saha_rolu="TEKNISYEN")
    await birimli_kullanici_ac("kg_lider", "SAHA_OPERASYON_LIDERI", ["GUVENLIK"])
    simdi = client.clock.now()
    biten = await servis_isi_ac(durum="TAMAMLANDI", atananlar=[tek], completed_at=simdi)
    kapali = await servis_isi_ac(
        durum="KAPATILDI", atananlar=[tek], completed_at=simdi, closed_at=simdi
    )
    ikisi = {biten.id, kapali.id}

    await giris(client, "kg_tek")
    assert await _idler(client, kapali_dahil=True) & ikisi == {biten.id}
    assert await _idler(client, durum="KAPATILDI") == set()
    assert (await client.get(f"{IS}/{biten.id}")).status_code == 200
    assert (await client.get(f"{IS}/{kapali.id}")).status_code == 404

    await giris(client, "kg_lider")
    assert await _idler(client, kapali_dahil=True) >= ikisi
    assert (await client.get(f"{IS}/{kapali.id}")).status_code == 200


async def test_onceki_islerde_kapatilan_yok(
    client, db, birimli_kullanici_ac, servis_isi_ac, lokasyon_ac
) -> None:
    from app.models import Account

    tek = await teknisyen(birimli_kullanici_ac, "kg_tek2")
    await birimli_kullanici_ac("kg_lider2", "SAHA_OPERASYON_LIDERI", ["GUVENLIK"])
    lok = await lokasyon_ac()
    hesap = await db.get(Account, lok.account_id)
    simdi = client.clock.now()
    eski = await servis_isi_ac(
        musteri=hesap, lokasyon=lok, durum="KAPATILDI", completed_at=simdi, closed_at=simdi
    )
    yeni = await servis_isi_ac(musteri=hesap, lokasyon=lok, durum="PLANLANDI", atananlar=[tek])

    await giris(client, "kg_tek2")
    r = await client.get(f"{IS}/{yeni.id}/onceki-isler")
    assert r.status_code == 200 and r.json() == [], r.text
    await giris(client, "kg_lider2")
    r = await client.get(f"{IS}/{yeni.id}/onceki-isler")
    assert [x["id"] for x in r.json()] == [eski.id], r.text


async def test_parca_kayitlari_kapali_iste_kopmaz(
    client, db, birimli_kullanici_ac, servis_isi_ac
) -> None:
    depo = await birimli_kullanici_ac("kg_depo", "SERVIS_DEPO", ["GUVENLIK"])
    simdi = client.clock.now()
    kapali = await servis_isi_ac(durum="KAPATILDI", completed_at=simdi, closed_at=simdi)
    secim = select(ServiceOrder.id).where(ServiceOrder.id == kapali.id)
    assert await db.scalar(kapsam.kapsam_isler(secim, depo, ServiceOrder.id)) is None
    assert (
        await db.scalar(kapsam.kapsam_isler(secim, depo, ServiceOrder.id, kapali_dahil=True))
        == kapali.id
    )
    # Depocu kapanan işin iadesini alabilmeli: parça uçları işi bulur.
    is_ = await db.get(ServiceOrder, kapali.id)
    assert (await parca.is_getir(db, depo, kapali.id)).id == kapali.id
    assert await kapsam.is_erisimi_yok_mu(db, depo, is_)
