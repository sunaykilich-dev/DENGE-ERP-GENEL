"""Şef tamamlanmış/kapatılmış işi askıya alır ya da geri çeker (2026-12-25 sahip kararı)."""

import pytest
from servis_yardimci import giris, tazele, teknisyen
from sqlalchemy import select

from app.models import AuditLog, ServiceHold, ServiceOrderEvent, ServiceResult
from app.models.servis_maliyet import ServiceOrderFinancial

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


async def _kapali_is(db, client, servis_isi_ac, durum="KAPATILDI", **alanlar):
    so = await servis_isi_ac(durum=durum, **alanlar)
    simdi = client.clock.now()
    so.completed_at = so.first_completed_at = so.kalite_onay_at = simdi
    if durum == "KAPATILDI":
        so.closed_at = simdi
    db.add(
        ServiceResult(
            service_order_id=so.id, sonuc="COZULDU", cozum_kanali="YERINDE", yapilan_islem="İşlem"
        )
    )
    await db.commit()
    return await tazele(db, so)


def _gecisler(detay) -> dict[str, str]:
    return {g["hedef"]: g["uc"] for g in detay["gecisler"] if g["yetkili"]}


async def test_bekleme_nedenleri_dis_servis_secilir(client, birimli_kullanici_ac) -> None:
    await birimli_kullanici_ac("ga_sef0", "SERVIS_SEF", ["GUVENLIK"])
    await giris(client, "ga_sef0")
    r = await client.get("/api/teknik-servis/tanimlar/bekleme-nedenleri")
    assert {"DIS_SERVIS": "Dış servis"}.items() <= {n["kod"]: n["ad"] for n in r.json()}.items()


@pytest.mark.parametrize("rol", ["SERVIS_SEF", "SAHA_OPERASYON_LIDERI"])
@pytest.mark.parametrize("durum", ["TAMAMLANDI", "KAPATILDI"])
async def test_sef_kapanmis_isi_askiya_alir_ve_devam_ettirir(
    client, db, birimli_kullanici_ac, servis_isi_ac, rol, durum
) -> None:
    tek = await teknisyen(birimli_kullanici_ac, "ga_tek")
    await birimli_kullanici_ac("ga_sef", rol, ["GUVENLIK"])
    so = await _kapali_is(db, client, servis_isi_ac, durum, atananlar=[tek])
    ilk = so.first_completed_at
    await giris(client, "ga_sef")
    r = await client.get(f"{IS}/{so.id}")
    gecis = _gecisler(r.json())
    assert gecis["BEKLEMEDE"] == "bekleme"
    assert gecis["ISLEMDE"] == gecis["PLANLAMADA"] == "geri_al"

    # Görülen durum bildirilmezse kapanmış iş yanlışlıkla açılmaz.
    r = await client.post(f"{IS}/{so.id}/bekleme", json={"neden": "DIS_SERVIS"})
    assert r.status_code == 409
    r = await client.post(
        f"{IS}/{so.id}/bekleme", json={"neden": "DIS_SERVIS", "beklenen_durum": durum}
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "BEKLEMEDE"
    assert r.json()["bekleme"]["neden_adi"] == "Dış servis"
    so = await tazele(db, so)
    assert so.completed_at is None and so.closed_at is None and so.kalite_onay_at is None
    assert so.first_completed_at == ilk
    sonuc = await db.scalar(select(ServiceResult).where(ServiceResult.service_order_id == so.id))
    assert sonuc.gecersiz_at is not None
    bekleme = await db.scalar(select(ServiceHold).where(ServiceHold.service_order_id == so.id))
    assert bekleme.onceki_durum == durum
    iz = await db.scalar(
        select(AuditLog).where(AuditLog.action == "durum.geri_al", AuditLog.entity_id == str(so.id))
    )
    assert iz.old_value["status"] == durum and iz.old_value["completed_at"]
    olay = await db.scalar(
        select(ServiceOrderEvent.ozet).where(
            ServiceOrderEvent.service_order_id == so.id, ServiceOrderEvent.olay_turu == "DURUM"
        )
    )
    assert "Dış servis" in olay

    # Bekleme bitince iş kapanmış duruma değil, ekibine geri döner.
    r = await client.post(f"{IS}/{so.id}/bekleme/bitir", json={})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "PLANLANDI"


async def test_ekipsiz_is_bekleme_bitince_planlamaya_doner(
    client, db, birimli_kullanici_ac, servis_isi_ac
) -> None:
    await birimli_kullanici_ac("ga_sef2", "SERVIS_SEF", ["GUVENLIK"])
    so = await _kapali_is(db, client, servis_isi_ac)
    await giris(client, "ga_sef2")
    r = await client.post(
        f"{IS}/{so.id}/bekleme", json={"neden": "MALZEME", "beklenen_durum": "KAPATILDI"}
    )
    assert r.status_code == 200, r.text
    r = await client.post(f"{IS}/{so.id}/bekleme/bitir", json={})
    assert r.json()["status"] == "PLANLAMADA"


@pytest.mark.parametrize("hedef", ["ISLEMDE", "PLANLAMADA"])
async def test_sef_kapanmis_isin_durumunu_degistirir(
    client, db, birimli_kullanici_ac, servis_isi_ac, hedef
) -> None:
    await birimli_kullanici_ac("ga_sef3", "SERVIS_SEF", ["GUVENLIK"])
    so = await _kapali_is(db, client, servis_isi_ac)
    await giris(client, "ga_sef3")
    govde = {"version": so.version, "hedef": hedef, "gerekce": "Arıza sürüyor"}
    r = await client.post(f"{IS}/{so.id}/geri-al", json={**govde, "gerekce": ""})
    assert r.status_code == 422
    r = await client.post(f"{IS}/{so.id}/geri-al", json={**govde, "version": so.version - 1})
    assert r.status_code == 409
    r = await client.post(f"{IS}/{so.id}/durum", json={"hedef": hedef})
    assert r.status_code == 409  # genel uç kapanmış işi açmaz
    r = await client.post(f"{IS}/{so.id}/geri-al", json=govde)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == hedef
    so = await tazele(db, so)
    assert so.closed_at is None and so.kalite_onay_at is None
    # Açık iş geri alınmaz.
    r = await client.post(f"{IS}/{so.id}/geri-al", json={**govde, "version": so.version})
    assert r.status_code == 409


async def test_teknisyen_geri_alamaz(client, db, birimli_kullanici_ac, servis_isi_ac) -> None:
    tek = await teknisyen(birimli_kullanici_ac, "ga_tek4")
    so = await _kapali_is(db, client, servis_isi_ac, "TAMAMLANDI", atananlar=[tek])
    await giris(client, "ga_tek4")
    r = await client.get(f"{IS}/{so.id}")
    assert _gecisler(r.json()) == {}
    r = await client.post(
        f"{IS}/{so.id}/bekleme", json={"neden": "DIS_SERVIS", "beklenen_durum": "TAMAMLANDI"}
    )
    assert r.status_code == 403
    r = await client.post(
        f"{IS}/{so.id}/geri-al",
        json={"version": so.version, "hedef": "ISLEMDE", "gerekce": "Deneme"},
    )
    assert r.status_code == 403
    so = await tazele(db, so)
    assert so.status == "TAMAMLANDI" and so.completed_at is not None


async def test_faturaya_iletilmis_is_geri_alinamaz(
    client, db, birimli_kullanici_ac, servis_isi_ac
) -> None:
    await birimli_kullanici_ac("ga_sef5", "SERVIS_SEF", ["GUVENLIK"])
    so = await _kapali_is(db, client, servis_isi_ac)
    db.add(ServiceOrderFinancial(service_order_id=so.id, fatura_iletildi_at=client.clock.now()))
    await db.commit()
    await giris(client, "ga_sef5")
    r = await client.post(
        f"{IS}/{so.id}/bekleme", json={"neden": "DIS_SERVIS", "beklenen_durum": "KAPATILDI"}
    )
    assert r.status_code == 409 and "fatura" in r.json()["detail"]
    assert (await tazele(db, so)).status == "KAPATILDI"
