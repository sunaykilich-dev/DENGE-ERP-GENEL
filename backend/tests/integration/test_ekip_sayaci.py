"""Ekip sayacı (2026-12-25 sahip kararı): tayinli teknisyenlerden biri durumu
değiştirince ya da işi tamamlayınca süre ekipteki herkese işler.

Kilitlenen riskler: başka işte çalışan arkadaşa dokunulmaz (kişi iki yerde
olamaz); şefin işlemi sahadakilere süre yazmaz; unutulmuş sayaç tamamlamada
sessizce kapanmaz; "Yanlış başlattım" ekibe açılanı da geri alır.
"""

import pytest
from sqlalchemy import select
from zaman_ortam import SABAH, TS, bolum_ac, dk, giris, iso, ortam_kur

from app.models import AuditLog, ServiceTimeEntry
from app.services.teknik_servis import zaman

pytestmark = pytest.mark.integration

SONUC = {"sonuc": "COZULDU", "cozum_kanali": "YERINDE", "yapilan_islem": "Kart değişti"}


@pytest.fixture
async def o(client, db, birimli_kullanici_ac):
    client.clock.set(SABAH)
    return await ortam_kur(db, birimli_kullanici_ac)


async def _baslat(client, so, eylem="YOLA_CIKTIM", kod=201, **kw):
    r = await client.post(f"{TS}/zaman/baslat", json={"is_id": so.id, "eylem": eylem, **kw})
    assert r.status_code == kod, r.text
    return r.json().get("bolum")


async def _eylem(client, so, bolum, eylem, **kw):
    r = await client.post(
        f"{TS}/isler/{so.id}/zaman/bolumler/{bolum['id']}/{eylem}",
        json={"version": bolum["version"], **kw},
    )
    assert r.status_code == 200, r.text
    return r.json().get("yeni_bolum") or r.json()["bolum"]


async def _bolumler(db, kisi_id: int) -> list[ServiceTimeEntry]:
    db.expire_all()
    return list(
        (
            await db.scalars(
                select(ServiceTimeEntry)
                .where(ServiceTimeEntry.user_id == kisi_id)
                .order_by(ServiceTimeEntry.id)
            )
        ).all()
    )


async def test_biri_isletir_ikisine_de_yazilir(client, db, o, servis_isi_ac) -> None:
    ids = (o.tek.id, o.tek2.id)
    so = await servis_isi_ac(durum="PLANLANDI", atananlar=[o.tek, o.tek2])
    so_id = so.id
    await giris(client, "tek1")
    yol = await _baslat(client, so)
    client.clock.advance(minutes=20)
    saha = await _eylem(client, so, yol, "gecis", faaliyet="SAHA")
    client.clock.advance(minutes=60)
    mola = await _eylem(client, so, saha, "mola")
    client.clock.advance(minutes=10)
    devam = await _eylem(client, so, mola, "devam")
    client.clock.advance(minutes=30)
    await _eylem(client, so, devam, "bitir")

    ozet, arkadas = [
        [(x.faaliyet, x.started_at, x.ended_at) for x in await _bolumler(db, i)] for i in ids
    ]
    assert ozet == arkadas
    assert [x[0] for x in ozet] == ["YOL", "SAHA", "MOLA", "SAHA"]
    # Kim adına kimin işlettiği belli; arkadaşa konum yazılmaz.
    b = await _bolumler(db, ids[1])
    assert {x.created_by for x in b} == {ids[0]}
    assert all(x.bas_konum_durumu is None for x in b)
    assert await db.scalar(select(AuditLog.id).where(AuditLog.action == "ekip_baslat").limit(1))
    sure = await zaman.sure_ozeti(db, so_id)
    assert sure.kisi_saat_dk == 220 and sure.mola_dk == 20 and sure.sure_durumu == "TAM"


async def test_tamamlayinca_ikisinin_sayaci_kapanir(client, db, o, servis_isi_ac) -> None:
    ids = (o.tek.id, o.tek2.id)
    so = await servis_isi_ac(durum="SAHADA", atananlar=[o.tek, o.tek2])
    so_id = so.id
    await giris(client, "tek1")
    await _baslat(client, so, "SAHAYA_VARDIM")
    client.clock.advance(minutes=45)
    # Tamamlayan, sayacı başlatmayan arkadaş.
    await giris(client, "tek2")
    r = await client.post(f"{TS}/isler/{so_id}/sonuc", json={**SONUC, "sure_eksik_onay": False})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "TAMAMLANDI"
    for i in ids:
        (b,) = await _bolumler(db, i)
        assert b.ended_at - b.started_at == dk(45) and b.kapanis_turu == "BITIR"


async def test_unutulan_sayac_tamamlamada_sessizce_kapanmaz(client, db, o, servis_isi_ac) -> None:
    tek_id = o.tek.id
    so = await servis_isi_ac(durum="SAHADA", atananlar=[o.tek, o.tek2])
    await bolum_ac(db, so, o.tek, "SAHA", SABAH - dk(60 * 20))
    so_id = so.id
    await giris(client, "tek2")
    r = await client.post(f"{TS}/isler/{so_id}/sonuc", json={**SONUC, "sure_eksik_onay": True})
    assert r.status_code == 409 and "Açık sayaç" in r.json()["detail"]
    (b,) = await _bolumler(db, tek_id)
    assert b.ended_at is None


async def test_baska_isteki_arkadasa_dokunulmaz(client, db, o, servis_isi_ac) -> None:
    tek2_id = o.tek2.id
    ortak = await servis_isi_ac(durum="SAHADA", atananlar=[o.tek, o.tek2])
    diger = await servis_isi_ac(durum="SAHADA", atananlar=[o.tek2])
    diger_id = diger.id
    await bolum_ac(db, diger, o.tek2, "SAHA", SABAH - dk(30))
    await giris(client, "tek1")
    b = await _baslat(client, ortak, "SAHAYA_VARDIM")
    client.clock.advance(minutes=15)
    await _eylem(client, ortak, b, "bitir")
    (kayit,) = await _bolumler(db, tek2_id)
    assert kayit.service_order_id == diger_id and kayit.ended_at is None


async def test_arkadasin_actigi_sayac_kendi_basisini_engellemez(
    client, db, o, servis_isi_ac
) -> None:
    ids = (o.tek.id, o.tek2.id)
    ortak = await servis_isi_ac(durum="PLANLANDI", atananlar=[o.tek, o.tek2])
    diger = await servis_isi_ac(durum="SAHADA", atananlar=[o.tek2])
    ortak_id, diger_id = ortak.id, diger.id
    await giris(client, "tek1")
    await _baslat(client, ortak)
    await giris(client, "tek2")
    await _baslat(client, ortak)  # aynı düğme: ikinci kayıt açılmaz
    assert len(await _bolumler(db, ids[1])) == 1
    client.clock.advance(minutes=20)
    # Aslında başka işe gitti: yalnız onun sayacı taşınır, arkadaşınınki sürer.
    await db.refresh(diger)
    await _baslat(client, diger, "SAHAYA_VARDIM")
    bir, iki = await _bolumler(db, ids[1])
    assert (bir.service_order_id, iki.service_order_id) == (ortak_id, diger_id)
    assert bir.ended_at == iki.started_at and iki.ended_at is None
    (a,) = await _bolumler(db, ids[0])
    assert a.ended_at is None


async def test_geri_al_ve_unuttum_ekibe_de_islenir(client, db, o, servis_isi_ac) -> None:
    ids = (o.tek.id, o.tek2.id)
    so = await servis_isi_ac(durum="PLANLANDI", atananlar=[o.tek, o.tek2])
    await giris(client, "tek1")
    b = await _baslat(client, so)
    client.clock.advance(minutes=2)
    await _eylem(client, so, b, "geri-al")
    assert [x.iptal_turu for x in await _bolumler(db, ids[1])] == ["GERI_ALINDI"]
    await db.refresh(so)
    assert so.status == "PLANLANDI"

    b = await _baslat(client, so, "SAHAYA_VARDIM")
    client.clock.advance(minutes=240)
    await giris(client, "tek1")  # oturum süresi doldu
    bitis = SABAH + dk(62)
    await _eylem(client, so, b, "unuttum", gercek_bitis=iso(bitis), gerekce="Kapatmayı unuttum")
    son = (await _bolumler(db, ids[1]))[-1]
    assert son.ended_at == bitis and son.gerekce == "Kapatmayı unuttum"


async def test_elle_durum_degisince_sure_isler(client, db, o, servis_isi_ac) -> None:
    ids = (o.tek.id, o.tek2.id)
    so = await servis_isi_ac(durum="PLANLANDI", atananlar=[o.tek, o.tek2])
    so_id = so.id
    await giris(client, "tek1")
    for hedef in ("YOLA_CIKILDI", "SAHADA"):
        r = await client.post(f"{TS}/isler/{so_id}/durum", json={"hedef": hedef})
        assert r.status_code == 200, r.text
        client.clock.advance(minutes=15)
    for i in ids:
        assert [x.faaliyet for x in await _bolumler(db, i)] == ["YOL", "SAHA"]


async def test_toplu_durum_degisince_sure_isler(client, db, o, servis_isi_ac) -> None:
    ids = (o.tek.id, o.tek2.id)
    so = await servis_isi_ac(durum="PLANLANDI", atananlar=[o.tek, o.tek2])
    satir = {"id": so.id, "version": so.version}
    await giris(client, "tek1")
    r = await client.post(
        f"{TS}/isler/toplu-durum", json={"isler": [satir], "hedef": "YOLA_CIKILDI"}
    )
    assert r.status_code == 200 and len(r.json()["tasinan"]) == 1, r.text
    for i in ids:
        assert [x.faaliyet for x in await _bolumler(db, i)] == ["YOL"]


async def test_sefin_durum_degisikligi_sure_yazmaz(client, db, o, servis_isi_ac) -> None:
    tek_id = o.tek.id
    so = await servis_isi_ac(durum="PLANLANDI", atananlar=[o.tek, o.tek2])
    so_id = so.id
    await giris(client, "sef_a")
    r = await client.post(f"{TS}/isler/{so_id}/durum", json={"hedef": "SAHADA"})
    assert r.status_code in (200, 409), r.text
    assert await _bolumler(db, tek_id) == []
