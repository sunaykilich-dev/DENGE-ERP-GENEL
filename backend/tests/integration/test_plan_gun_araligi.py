"""Gün/saat/dakika bazlı plan, tarih aralığı ve "plan tayin değildir" (2026-12-30).

Sahip isteği: (1) ekibe tayin edilmemiş iş planlanınca "Tayin edildi" olmasın;
(2) planlama gün bazlı olsun, bir iş için tarih aralığı seçilebilsin, istenirse
saat ya da dakika bazında planlansın.
"""

import importlib.util
import io
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from openpyxl import load_workbook
from planlama_yardim import aktif_plan_sayisi, ortam_fixture, plan_govdesi  # noqa: F401
from sqlalchemy import select, text

from app.models import ServiceOrderEvent, ServicePlan, ServiceUnavailability, User
from app.services.teknik_servis import mobil, onay

pytestmark = pytest.mark.integration

ON = "/api/teknik-servis/planlama"
YOL = ON + "/isler/{}/plan"
ATAMA = "/api/teknik-servis/isler/{}/atama"


def gunluk(ilk: str = "2026-01-15", son: str | None = None, **kw) -> dict:
    return {"plan_tarihi": ilk, "bitis_tarihi": son, "sure_birimi": "GUN", **kw}


def ekip(*kisiler) -> dict:
    return {"teknisyen_idler": [k.id for k in kisiler]}


async def saate_git(ortam, client, an: datetime) -> None:
    """Saati ilerletir; oturum hareketsizlikten düştüğü için yeniden giriş yapılır."""
    client.clock.set(an)
    for ist in ortam.istemciler.values():
        await ist.aclose()
    ortam.istemciler.clear()


@pytest.fixture
def is_ac(ortam, servis_isi_ac):
    async def _ac(**kw):
        return await servis_isi_ac(musteri=ortam.musteri, lokasyon=ortam.lokasyon, **kw)

    return _ac


# --- Plan tayin değildir ---------------------------------------------------------------


@pytest.mark.parametrize("durum", ["MUSTERI_TALEBI", "PLANLAMADA", "TEKRAR_ACILDI", "PLANLANDI"])
async def test_ekipsiz_plan_tayin_edildi_yapmaz(ortam, is_ac, db, durum) -> None:
    """PLANLANDI ekranda "TAYİN EDİLDİ"dir; ekipsiz iş PLANLAMADA ("PLANLANIYOR") olur."""
    so = await is_ac(durum=durum)
    sef = await ortam.ist("sef_g")
    r = await sef.put(YOL.format(so.id), json=gunluk())
    assert r.status_code == 200, r.text
    assert r.json()["durum"] == "PLANLAMADA"
    await db.refresh(so)
    assert so.status == "PLANLAMADA"
    assert await aktif_plan_sayisi(db, so.id) == 1


async def test_tayin_planli_isi_tayin_edildi_yapar_bosaltilinca_geri_doner(
    ortam, is_ac, db
) -> None:
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    assert (await sef.put(YOL.format(so.id), json=gunluk())).json()["durum"] == "PLANLAMADA"
    uye = {"user_id": ortam.kisi("tek1").id, "rol": "TEKNISYEN", "is_lead": True}
    r = await sef.put(ATAMA.format(so.id), json={"atamalar": [uye]})
    assert r.status_code == 200, r.text
    await db.refresh(so)
    assert so.status == "PLANLANDI"
    # Ekip boşaltılır: plan durur ama iş artık tayinli değildir.
    r = await sef.put(ATAMA.format(so.id), json={"atamalar": []})
    assert r.status_code == 200, r.text
    await db.refresh(so)
    assert so.status == "PLANLAMADA"
    assert await aktif_plan_sayisi(db, so.id) == 1


async def test_ekipli_plan_tayin_edildi_yapar(ortam, is_ac, db) -> None:
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    r = await sef.put(YOL.format(so.id), json=gunluk(ekip=ekip(ortam.kisi("tek1"))))
    assert r.status_code == 200, r.text
    assert r.json()["durum"] == "PLANLANDI"


async def test_migration_ekipsiz_planlandi_isleri_duzeltir(ortam, is_ac, db) -> None:
    yol = Path(__file__).resolve().parents[2] / "alembic/versions/fdy000000001_plan_gun_araligi.py"
    spec = importlib.util.spec_from_file_location("mig_fdy", yol)
    mig = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mig)

    tek = ortam.kisi("tek1")
    ekipsiz = await is_ac(durum="PLANLANDI")
    ekipli = await is_ac(durum="PLANLANDI", atananlar=[tek])
    plansiz = await is_ac(durum="PLANLANDI")
    sahada = await is_ac(durum="SAHADA")
    for so in (ekipsiz, ekipli, sahada):
        db.add(
            ServicePlan(
                service_order_id=so.id,
                plan_date=date(2026, 1, 15),
                duration_min=60,
                change_type="ILK_PLAN",
            )
        )
    await db.commit()
    assert await db.run_sync(lambda s: mig.ekipsizleri_duzelt(s.connection())) == 1
    await db.commit()
    for so, beklenen in (
        (ekipsiz, "PLANLAMADA"),
        (ekipli, "PLANLANDI"),
        (plansiz, "PLANLANDI"),
        (sahada, "SAHADA"),
    ):
        await db.refresh(so)
        assert so.status == beklenen
    olay = await db.scalar(
        select(ServiceOrderEvent).where(
            ServiceOrderEvent.service_order_id == ekipsiz.id,
            ServiceOrderEvent.olay_turu == "DURUM",
        )
    )
    assert (olay.eski_durum, olay.yeni_durum) == ("PLANLANDI", "PLANLAMADA")


# --- Süre birimi ve tarih aralığı -------------------------------------------------------


async def test_tarih_araligi_kapsadigi_her_gunde_gorunur(ortam, is_ac, db) -> None:
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    r = await sef.put(
        YOL.format(so.id), json=gunluk("2026-01-14", "2026-01-20", ekip=ekip(ortam.kisi("tek1")))
    )
    assert r.status_code == 200, r.text
    p = r.json()["plan"]
    assert (p["plan_tarihi"], p["bitis_tarihi"]) == ("2026-01-14", "2026-01-20")
    assert p["sure_birimi"] == "GUN" and p["sure_dk"] is None and p["baslangic_saati"] is None

    async def takvim(bas, bit):
        r = await sef.get(f"{ON}/takvim", params={"baslangic": bas, "bitis": bit})
        return [s["is_id"] for s in r.json()]

    assert await takvim("2026-01-16", "2026-01-16") == [so.id]  # aradaki gün
    assert await takvim("2026-01-19", "2026-01-25") == [so.id]  # sonraki haftaya taşan
    assert await takvim("2026-01-13", "2026-01-13") == []
    assert await takvim("2026-01-21", "2026-01-21") == []

    async def kpi(gun):
        r = await sef.get(f"{ON}/kpi", params={"gun": gun})
        return {k["kod"]: k["deger"] for k in r.json()}

    ara, sonra = await kpi("2026-01-16"), await kpi("2026-01-21")
    assert ara["bugun_planli"] == 1 and ara["hafta_planli"] == 1
    # Günlük planda saat yoktur; "saati belirsiz" (unutulmuş) sayılmaz.
    assert ara["saat_belirsiz"] == 0
    assert sonra["bugun_planli"] == 0 and sonra["hafta_planli"] == 1


async def test_gunluk_saatlik_dakikalik_sure_ve_excel(ortam, is_ac) -> None:
    sef = await ortam.ist("sef_g")
    govdeler = [
        gunluk("2026-01-15", "2026-01-17"),
        gunluk("2026-01-15"),
        plan_govdesi(saat="09:00", sure=90, sure_birimi="SAAT"),
        plan_govdesi(saat="13:00", sure=45),
    ]
    for g in govdeler:
        so = await is_ac()
        r = await sef.put(YOL.format(so.id), json=g)
        assert r.status_code == 200, r.text
    r = await sef.get(
        f"{ON}/takvim.xlsx", params={"baslangic": "2026-01-15", "bitis": "2026-01-15"}
    )
    satirlar = list(load_workbook(io.BytesIO(r.content)).active.iter_rows(values_only=True))
    b = satirlar[0]
    ozet = {
        (s[b.index("Saat")], s[b.index("Planlanan süre")], s[b.index("Plan Bitişi")].day)
        for s in satirlar[1:]
    }
    assert ozet == {
        ("Günlük", "3 gün", 17),
        ("Günlük", "1 gün", 15),
        ("09:00", "1,5 saat", 15),
        ("13:00", "45 dk", 15),
    }


@pytest.mark.parametrize(
    ("govde", "kod"),
    [
        (gunluk("2026-01-15", "2026-01-14"), 400),  # ters aralık
        (gunluk("2026-01-15", "2026-03-20"), 400),  # 60 günü aşar
        (gunluk(baslangic_saati="09:00"), 400),  # günlük planda saat
        (plan_govdesi(bitis_tarihi="2026-01-16"), 400),  # aralık yalnız gün bazlı
        ({"plan_tarihi": "2026-01-15", "sure_birimi": "SAAT"}, 422),  # süresiz
        ({**plan_govdesi(), "sure_birimi": "HAFTA"}, 422),
    ],
)
async def test_gecersiz_zaman_reddedilir(ortam, is_ac, db, govde, kod) -> None:
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    r = await sef.put(YOL.format(so.id), json=govde)
    assert r.status_code == kod, r.text
    assert await aktif_plan_sayisi(db, so.id) == 0


async def test_bitisi_degisen_plan_neden_ister_suren_plan_gecmis_sayilmaz(
    ortam, is_ac, client
) -> None:
    """Süren işi uzatmak erteleme nedeni ister ama "geçmiş tarih" gerekçesi istemez."""
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    p = (await sef.put(YOL.format(so.id), json=gunluk("2026-01-01", "2026-01-03"))).json()["plan"]
    await saate_git(ortam, client, datetime(2026, 1, 2, 8, tzinfo=UTC))
    sef = await ortam.ist("sef_g")
    uzun = gunluk("2026-01-01", "2026-01-05", beklenen_aktif_plan_id=p["id"])
    r = await sef.put(YOL.format(so.id), json=uzun)
    assert r.status_code == 409 and "neden" in r.text
    r = await sef.put(YOL.format(so.id), json={**uzun, "degisim_nedeni": "ONCEKI_IS_UZADI"})
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["degisim"] == "ERTELEME"
    # Başlangıcı geçmişe çekmek hâlâ gerekçe ister.
    gecmis = gunluk(
        "2025-12-30",
        "2026-01-05",
        beklenen_aktif_plan_id=r.json()["plan"]["id"],
        degisim_nedeni="ONCEKI_IS_UZADI",
    )
    r = await sef.put(YOL.format(so.id), json=gecmis)
    assert r.status_code == 409 and r.json()["kod"] == "GECMIS_TARIH"


async def test_ekip_degisince_aralik_korunur(ortam, is_ac, db) -> None:
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    await sef.put(YOL.format(so.id), json=gunluk("2026-01-15", "2026-01-17"))
    uye = {"user_id": ortam.kisi("tek1").id, "rol": "TEKNISYEN", "is_lead": True}
    assert (await sef.put(ATAMA.format(so.id), json={"atamalar": [uye]})).status_code == 200
    plan = await db.scalar(
        select(ServicePlan).where(
            ServicePlan.service_order_id == so.id, ServicePlan.is_active.is_(True)
        )
    )
    assert plan.change_type == "EKIP_DEGISIMI"
    assert (plan.duration_unit, plan.end_date, plan.duration_min) == (
        "GUN",
        date(2026, 1, 17),
        None,
    )


async def test_toplu_ve_yeniden_plan_aralik(ortam, is_ac, db) -> None:
    isler = [await is_ac(), await is_ac()]
    idler = [so.id for so in isler]
    sef = await ortam.ist("sef_g")
    govde = gunluk("2026-01-15", "2026-01-16", ekip=ekip(ortam.kisi("tek1")), is_idler=idler)
    r = await sef.post(f"{ON}/toplu-plan", json=govde)
    assert r.status_code == 201, r.text
    tasi = gunluk("2026-01-15", "2026-01-19", is_idler=idler)
    assert (await sef.post(f"{ON}/yeniden-plan", json=tasi)).status_code == 409  # nedensiz
    r = await sef.post(f"{ON}/yeniden-plan", json={**tasi, "degisim_nedeni": "MUSTERI_TALEBI"})
    assert r.status_code == 200, r.text
    bitisler = await db.scalars(select(ServicePlan.end_date).where(ServicePlan.is_active.is_(True)))
    assert set(bitisler) == {date(2026, 1, 19)}


# --- Çakışma: günlük plan yalnız müsaitliğe bakar ------------------------------------------


async def test_gunluk_plan_cakismasi_yalniz_musaitlik(ortam, is_ac, db) -> None:
    tek = ortam.kisi("tek1")
    sef = await ortam.ist("sef_g")
    # Aynı gün aynı kişiye iki günlük iş: gerekçe sorulmaz.
    for _ in range(2):
        so = await is_ac()
        r = await sef.put(
            YOL.format(so.id), json=gunluk("2026-01-15", "2026-01-17", ekip=ekip(tek))
        )
        assert r.status_code == 200, r.text
    # Kişi aralığın içinde izinli: 409, gerekçeyle geçilir, takvimde işaretli.
    db.add(
        ServiceUnavailability(
            user_id=tek.id,
            tur="IZIN",
            starts_at=datetime(2026, 1, 21, 6, tzinfo=UTC),
            ends_at=datetime(2026, 1, 21, 15, tzinfo=UTC),
        )
    )
    await db.commit()
    so = await is_ac()
    govde = gunluk("2026-01-19", "2026-01-23", ekip=ekip(tek))
    onizleme = await sef.post(
        f"{ON}/kontrol", json={**gunluk("2026-01-19", "2026-01-23"), "kisi_idler": [tek.id]}
    )
    assert [c["tur"] for c in onizleme.json()["cakismalar"]] == ["MUSAITLIK"]
    r = await sef.put(YOL.format(so.id), json=govde)
    assert r.status_code == 409 and r.json()["kod"] == "PLAN_CAKISMA"
    assert await aktif_plan_sayisi(db, so.id) == 0
    r = await sef.put(
        YOL.format(so.id), json={**govde, "cakisma_gerekcesi": "O gün ekip onsuz gidecek"}
    )
    assert r.status_code == 200, r.text
    satirlar = (
        await sef.get(f"{ON}/takvim", params={"baslangic": "2026-01-15", "bitis": "2026-01-23"})
    ).json()
    assert {s["is_id"]: s["cakisma"] for s in satirlar}[so.id] is True
    assert sum(s["cakisma"] for s in satirlar) == 1


async def test_musaitlik_eklenince_gunluk_plan_uyarisi(ortam, is_ac) -> None:
    tek = ortam.kisi("tek1")
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    await sef.put(YOL.format(so.id), json=gunluk("2026-01-15", "2026-01-17", ekip=ekip(tek)))
    r = await sef.post(
        f"{ON}/musaitlik",
        json={
            "kisi_id": tek.id,
            "baslangic": "2026-01-16T06:00:00Z",
            "bitis": "2026-01-16T15:00:00Z",
            "tur": "IZIN",
        },
    )
    assert r.status_code == 201, r.text
    assert [u["so_no"] for u in r.json()["plan_uyarilari"]] == [so.so_no]


# --- Diğer ekranlar aynı günleri görür -------------------------------------------------------


async def test_kaynak_gorunumu_aralikta_her_gun_uydurma_dakika_yok(ortam, is_ac) -> None:
    tek = ortam.kisi("tek1")
    sef = await ortam.ist("sef_g")
    a, b = await is_ac(), await is_ac()
    # Pazar başlar, çarşamba biter; görünen hafta 12–18 Ocak.
    await sef.put(YOL.format(a.id), json=gunluk("2026-01-11", "2026-01-14", ekip=ekip(tek)))
    await sef.put(YOL.format(b.id), json=plan_govdesi("2026-01-14", sure=120, ekip=ekip(tek)))
    r = await sef.get(f"{ON}/kaynak-gorunumu", params={"hafta": "2026-01-12"})
    satir = next(s for s in r.json()["satirlar"] if s["user_id"] == tek.id)
    assert [(h["gunluk_sayisi"], h["plan_dk"], h["is_sayisi"]) for h in satir["hucreler"]] == [
        (1, 0, 1),
        (1, 0, 1),
        (1, 120, 2),
        (0, 0, 0),
        (0, 0, 0),
        (0, 0, 0),
        (0, 0, 0),
    ]
    assert satir["toplam_plan_dk"] == 120 and satir["planli_gun"] == 3


async def test_benim_islerimde_suren_aralik_bugundedir(ortam, is_ac, db, client) -> None:
    tek = await db.scalar(select(User).where(User.username == "tek1"))
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    await sef.put(YOL.format(so.id), json=gunluk("2026-01-15", "2026-01-17", ekip=ekip(tek)))
    beklenen = {14: "YARIN", 15: "BUGUN", 16: "BUGUN", 17: "BUGUN", 18: "GECIKEN"}
    for gun, grup in beklenen.items():
        cikti = await mobil.benim_islerim(db, tek, client.clock, gun=date(2026, 1, gun))
        dolu = [g["kod"] for g in cikti["gruplar"] if g["ziyaretler"]]
        assert dolu == [grup], gun
    client.clock.set(datetime(2026, 1, 16, 9, tzinfo=UTC))
    await db.refresh(so)
    assert await onay._ziyaret_gunu(db, so, client.clock) == date(2026, 1, 16)


async def test_plan_uyumu_suren_aralik_eksik_sayilmaz(ortam, is_ac, client) -> None:
    so = await is_ac()
    sef = await ortam.ist("sef_g")
    await sef.put(YOL.format(so.id), json=gunluk("2026-01-05", "2026-01-07"))
    params = {"baslangic": "2026-01-01", "bitis": "2026-01-31"}
    for gun, eksik in ((6, 0), (8, 1)):  # aralık sürerken / bittikten sonra
        await saate_git(ortam, client, datetime(2026, 1, gun, 9, tzinfo=UTC))
        yon = await ortam.ist("yonetici")
        r = await yon.get(f"{ON}/plan-uyumu", params=params)
        assert r.status_code == 200, r.text
        assert r.json()["ozet"]["eksik"] == eksik, gun


async def test_sema_gunluk_planda_dakika_kabul_etmez(ortam, is_ac, db) -> None:
    so = await is_ac()
    with pytest.raises(Exception, match="ck_svcplan_gunluk"):
        await db.execute(
            text(
                "INSERT INTO service_plans (service_order_id, plan_date, duration_min, "
                "duration_unit, change_type) VALUES (:i, '2026-01-15', 480, 'GUN', 'ILK_PLAN')"
            ),
            {"i": so.id},
        )
    await db.rollback()
