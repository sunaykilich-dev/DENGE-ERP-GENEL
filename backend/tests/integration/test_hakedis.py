"""Tarife çözümlemesi, hak ediş hesabı, dönem kapanışı ve ödeme."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.clock import FakeClock
from app.models import (
    Account,
    InstallationPartner,
    PartnerSettlement,
    PartnerTariff,
    SettlementLine,
    WorkOrder,
    WorkOrderItem,
)
from app.services import settlements as svc
from app.services import tariffs
from app.services.settlements import VergiProfili, hesapla, yuvarla

pytestmark = pytest.mark.integration


def _an(yil: int, ay: int, gun: int = 1) -> datetime:
    return datetime(yil, ay, gun, 12, tzinfo=UTC)


@pytest.fixture
async def nokta_ac(db):
    async def _make(ad: str, belge_tipi: str = "FATURA") -> Account:
        h = Account(title=ad, is_montaj_noktasi=True)
        db.add(h)
        await db.flush()
        db.add(InstallationPartner(account_id=h.id, document_type=belge_tipi))
        await db.commit()
        await db.refresh(h)
        return h

    return _make


class TestTarifeCozumlemesi:
    async def test_tarih_gecerli_olan_tarifeyi_secer(self, db, nokta_ac):
        """Fiyat değişince eski işler ESKİ fiyattan hesaplanır (brief §4.7)."""
        n = await nokta_ac("Test Montaj")
        db.add(
            PartnerTariff(
                partner_id=n.id,
                work_type="ATS_MONTAJ",
                product_group="*",
                unit_price=Decimal("250"),
                valid_from=_an(2026, 1),
                valid_to=_an(2026, 4),
            )
        )
        db.add(
            PartnerTariff(
                partner_id=n.id,
                work_type="ATS_MONTAJ",
                product_group="*",
                unit_price=Decimal("350"),
                valid_from=_an(2026, 4),
            )
        )
        await db.commit()

        mart, _ = await tariffs.birim_fiyat(
            db, partner_id=n.id, work_type="ATS_MONTAJ", product_group="*", an=_an(2026, 3, 10)
        )
        nisan, _ = await tariffs.birim_fiyat(
            db, partner_id=n.id, work_type="ATS_MONTAJ", product_group="*", an=_an(2026, 4, 15)
        )
        assert mart == Decimal("250")
        assert nisan == Decimal("350")

    async def test_noktaya_ozel_tarife_geneli_gecer(self, db, nokta_ac):
        n = await nokta_ac("Test Montaj")
        db.add(
            PartnerTariff(
                partner_id=None,
                work_type="ATS_MONTAJ",
                product_group="*",
                unit_price=Decimal("350"),
                valid_from=_an(2026, 1),
            )
        )
        db.add(
            PartnerTariff(
                partner_id=n.id,
                work_type="ATS_MONTAJ",
                product_group="*",
                unit_price=Decimal("400"),
                valid_from=_an(2026, 1),
            )
        )
        await db.commit()
        fiyat, kaynak = await tariffs.birim_fiyat(
            db, partner_id=n.id, work_type="ATS_MONTAJ", product_group="*", an=_an(2026, 6)
        )
        assert fiyat == Decimal("400")
        assert kaynak == "TARIFE"

    async def test_model_fiyati_noktanin_tum_modeller_fiyatindan_once_gelir(
        self, db, nokta_ac, urun_ac
    ):
        """Her model aynı fiyatı alıyordu: tarife yalnız iş tipine bakıyordu.

        Sıra: (nokta, model) → (genel, model) → (nokta, *) → (genel, *).
        """
        n = await nokta_ac("Test Montaj")
        h20p = await urun_ac("H20P")
        cdr = await urun_ac("CDR8213")
        dm20 = await urun_ac("DM20")
        for partner, grup, fiyat in (
            (None, "*", "1000"),
            (n.id, "*", "750"),
            (None, tariffs.urun_anahtari(h20p.id), "1500"),
            (n.id, tariffs.urun_anahtari(dm20.id), "900"),
            (None, tariffs.urun_anahtari(dm20.id), "1200"),
        ):
            db.add(
                PartnerTariff(
                    partner_id=partner,
                    work_type="DASHCAM_MONTAJ",
                    product_group=grup,
                    unit_price=Decimal(fiyat),
                    valid_from=_an(2026, 1),
                )
            )
        await db.commit()

        async def fiyat(urun_id):
            f, _ = await tariffs.birim_fiyat(
                db,
                partner_id=n.id,
                work_type="DASHCAM_MONTAJ",
                product_group=tariffs.urun_anahtari(urun_id),
                an=_an(2026, 6),
            )
            return f

        assert await fiyat(h20p.id) == Decimal("1500"), "genel model fiyatı ezildi"
        assert await fiyat(dm20.id) == Decimal("900"), "noktaya özel model fiyatı uygulanmadı"
        assert await fiyat(cdr.id) == Decimal("750"), "model fiyatı yoksa noktanın fiyatı"
        assert await fiyat(None) == Decimal("750")

    async def test_tarife_yoksa_yok_doner(self, db, nokta_ac):
        n = await nokta_ac("Test Montaj")
        fiyat, kaynak = await tariffs.birim_fiyat(
            db, partner_id=n.id, work_type="ATS_MONTAJ", product_group="*", an=_an(2026, 6)
        )
        assert fiyat is None and kaynak == "YOK"

    async def test_cakisan_tarife_donemi_reddedilir(self, db, nokta_ac):
        from sqlalchemy.exc import IntegrityError

        n = await nokta_ac("Test Montaj")
        db.add(
            PartnerTariff(
                partner_id=n.id,
                work_type="ATS_MONTAJ",
                product_group="*",
                unit_price=Decimal("250"),
                valid_from=_an(2026, 1),
                valid_to=_an(2026, 6),
            )
        )
        await db.commit()
        db.add(
            PartnerTariff(
                partner_id=n.id,
                work_type="ATS_MONTAJ",
                product_group="*",
                unit_price=Decimal("350"),
                valid_from=_an(2026, 3),
            )
        )
        with pytest.raises(IntegrityError, match="ex_tarife_cakisma"):
            await db.commit()


class TestVergiHesabi:
    """DİKKAT: oranlar mali müşavir teyidi bekliyor; test ettiği şey FORMÜL."""

    def test_fatura_stopajsiz_kdv_eklenir(self):
        s = hesapla(
            brut=Decimal("1000"),
            kesinti=Decimal("0"),
            profil=VergiProfili("FATURA", kdv_oran=Decimal("0.20")),
        )
        assert s.kdv == Decimal("200.00")
        assert s.stopaj == Decimal("0")
        assert s.net == Decimal("1200.00")

    def test_serbest_meslek_makbuzu(self):
        s = hesapla(
            brut=Decimal("1000"),
            kesinti=Decimal("0"),
            profil=VergiProfili(
                "SERBEST_MESLEK_MAKBUZU",
                kdv_oran=Decimal("0.20"),
                stopaj_oran=Decimal("0.20"),
                damga_oran=Decimal("0.00759"),
            ),
        )
        assert s.kdv == Decimal("200.00")
        assert s.stopaj == Decimal("200.00")
        assert s.damga == Decimal("7.59")
        assert s.net == Decimal("992.41")

    def test_kesinti_matrahi_dusurur(self):
        s = hesapla(
            brut=Decimal("1000"),
            kesinti=Decimal("250"),
            profil=VergiProfili("FATURA", kdv_oran=Decimal("0.20")),
        )
        assert s.kdv == Decimal("150.00"), "KDV kesinti sonrası matrah üzerinden"
        assert s.net == Decimal("900.00")

    def test_belirsiz_belge_tipinde_kesinti_yok(self):
        s = hesapla(brut=Decimal("1000"), kesinti=Decimal("0"), profil=VergiProfili("BELIRSIZ"))
        assert s.net == Decimal("1000.00")

    def test_yuvarlama_kurusa_half_up(self):
        """Muhasebe 1 kuruşu tartışır; yöntem testle çivilenmiştir."""
        assert yuvarla(Decimal("7.585")) == Decimal("7.59")
        assert yuvarla(Decimal("7.584")) == Decimal("7.58")
        assert yuvarla(Decimal("0.005")) == Decimal("0.01")

    def test_oranlar_dokume_dondurulur(self):
        s = hesapla(
            brut=Decimal("100"),
            kesinti=Decimal("0"),
            profil=VergiProfili("FATURA", kdv_oran=Decimal("0.20")),
        )
        assert s.snapshot["kdv_oran"] == "0.20"
        assert s.snapshot["belge_tipi"] == "FATURA"


class TestDonemKapanisi:
    async def _is_emri(self, db, nokta, *, donem="2026-06", tutar=350, odenebilir=True, yol=None):
        wo = WorkOrder(
            wo_no=f"WO-{donem}-{nokta.id}-{tutar}",
            type="MONTAJ",
            status="ONAYLANDI",
            assigned_type="MONTAJ_NOKTASI",
            assigned_id=nokta.id,
            settlement_period=donem,
            completed_at=_an(2026, 6, 15),
            travel_km=Decimal(str(yol)) if yol else None,
            travel_unit_price=Decimal("10") if yol else None,
        )
        db.add(wo)
        await db.flush()
        db.add(
            WorkOrderItem(
                work_order_id=wo.id,
                action="TAKILDI",
                device_role="BIRINCIL_TAKIP",
                payability="ODENECEK" if odenebilir else "ODENMEYECEK",
                non_payable_reason=None if odenebilir else "KENDI_SATISI",
                unit_price=Decimal(str(tutar)),
                price_source="TARIFE",
            )
        )
        await db.commit()
        return wo

    async def test_dokum_uretilir_ve_toplanir(self, db, seeded, nokta_ac):
        n = await nokta_ac("Test Montaj")
        await self._is_emri(db, n, tutar=350)
        await self._is_emri(db, n, tutar=1000)
        dokumler = (await svc.donem_kapat(db, period="2026-06", clock=FakeClock())).dokumler
        await db.commit()
        assert len(dokumler) == 1
        assert Decimal(str(dokumler[0].gross_amount)) == Decimal("1350.00")

    async def test_odenmeyecek_kalem_dokume_girmez(self, db, seeded, nokta_ac):
        n = await nokta_ac("Test Montaj")
        await self._is_emri(db, n, tutar=350, odenebilir=True)
        await self._is_emri(db, n, tutar=999, odenebilir=False)
        dokumler = (await svc.donem_kapat(db, period="2026-06", clock=FakeClock())).dokumler
        await db.commit()
        assert Decimal(str(dokumler[0].gross_amount)) == Decimal("350.00")

    async def test_yol_ucreti_ziyaret_basina_eklenir(self, db, seeded, nokta_ac):
        n = await nokta_ac("Test Montaj")
        await self._is_emri(db, n, tutar=350, yol=25)
        dokumler = (await svc.donem_kapat(db, period="2026-06", clock=FakeClock())).dokumler
        await db.commit()
        # 350 hizmet + 25 km × 10 TL
        assert Decimal(str(dokumler[0].gross_amount)) == Decimal("600.00")

    async def test_tekrar_kapatma_kopya_satir_uretmez(self, db, seeded, nokta_ac):
        n = await nokta_ac("Test Montaj")
        await self._is_emri(db, n, tutar=350)
        await svc.donem_kapat(db, period="2026-06", clock=FakeClock())
        await db.commit()
        await svc.donem_kapat(db, period="2026-06", clock=FakeClock())
        await db.commit()
        satir = (await db.scalars(select(SettlementLine))).all()
        assert len(satir) == 1

    async def test_odenmis_donem_yeniden_kapatilmaz(self, db, seeded, nokta_ac):
        """Kapanmış dönem DEĞİŞMEZ; düzeltme sonraki döneme devreder."""
        n = await nokta_ac("Test Montaj")
        await self._is_emri(db, n, tutar=350)
        dokumler = (await svc.donem_kapat(db, period="2026-06", clock=FakeClock())).dokumler
        dokumler[0].status = "ODENDI"
        await db.commit()

        await self._is_emri(db, n, tutar=999)
        sonuc = await svc.donem_kapat(db, period="2026-06", clock=FakeClock())
        await db.commit()

        d = await db.scalar(select(PartnerSettlement))
        assert Decimal(str(d.gross_amount)) == Decimal("350.00"), "ödenmiş dönem değişti"
        # ...ama düşen kalem SESSİZCE ATILMAMALI: montaj noktası o işin
        # parasını alamayacak, bunu birinin görmesi gerekiyor.
        assert len(sonuc.kilitli_atlanan) == 1, "kilitli döneme düşen kalem raporlanmadı"
        assert sonuc.kilitli_atlanan[0]["tutar"] == 999.0

    async def test_kilitlenen_satirlar_isaretlenir(self, db, seeded, nokta_ac):
        n = await nokta_ac("Test Montaj")
        await self._is_emri(db, n, tutar=350)
        dokumler = (await svc.donem_kapat(db, period="2026-06", clock=FakeClock())).dokumler
        await svc.kilitle(db, dokumler[0], FakeClock())
        await db.commit()
        satir = await db.scalar(select(SettlementLine))
        assert satir.locked_at is not None


class TestDonemPaneli:
    """Panel, kaydı OLMAYAN dönemde de çalışmalı.

    Boş bir dizinin `sum()`'ı `Decimal` değil `int 0` döndürüyor ve kuruş
    yuvarlaması `int` üzerinde patlıyordu: ekip içinde bulunulan aya bakınca
    (henüz iş girilmemişken) hak ediş paneli 500 veriyordu. Projenin kritik
    yolundaki ekran, en sık açılacağı anda çöküyordu.
    """

    async def test_kayitsiz_donem_sifir_dondurur(self, db):
        panel = await svc.donem_paneli(db, "2099-01")
        assert panel["kalem"] == 0
        assert panel["genel_toplam"] == Decimal("0.00")
        assert panel["tutar"] == Decimal("0.00")
        assert panel["yol_tutari"] == Decimal("0.00")
        assert panel["noktalar"] == []


class TestDokumeGirmemis:
    """Döküme girmesi gerekip girmemiş işler görünür olmalı.

    Canlıda: formdan girilen işler doğru işaretliydi (tamamlandı, montaj
    noktası atanmış, kalem "Ödenecek") ama dökümü üreten `donem_kapat`
    arayüzden hiç çağrılmıyordu. İşler hiçbir dökümde görünmüyor, dönem de
    "Dönem Özeti"nde çıkmıyordu.
    """

    sira = 0

    async def _is(self, db, nokta, *, donem="2026-10", tutar=350, odeme="ODENECEK"):
        TestDokumeGirmemis.sira += 1
        wo = WorkOrder(
            wo_no=f"DG{TestDokumeGirmemis.sira:06d}",
            type="MONTAJ",
            status="TAMAMLANDI",  # formdan girilen işin durumu
            assigned_type="MONTAJ_NOKTASI",
            assigned_id=nokta.id,
            settlement_period=donem,
            completed_at=_an(2026, 10, 20),
        )
        db.add(wo)
        await db.flush()
        db.add(
            WorkOrderItem(
                work_order_id=wo.id,
                action="TAKILDI",
                device_role="BIRINCIL_TAKIP",
                payability=odeme,
                unit_price=Decimal(str(tutar)) if tutar is not None else None,
                price_source="TARIFE",
            )
        )
        await db.commit()
        return wo

    async def test_bekleyen_isler_donem_bazinda_gorunur(self, db, seeded, nokta_ac):
        a = await nokta_ac("AYZ Bilişim")
        b = await nokta_ac("Doğru Oto")
        await self._is(db, a, tutar=750)
        await self._is(db, a, tutar=350)
        await self._is(db, b, tutar=350)
        await self._is(db, b, tutar=None)  # tutarı girilmemiş
        await self._is(db, a, tutar=999, odeme="KARAR_BEKLIYOR")  # sayılmaz

        bekleyen = await svc.dokume_girmemis(db)
        assert len(bekleyen) == 1
        d = bekleyen[0]
        assert d["donem"] == "2026-10"
        assert d["kalem"] == 4
        assert d["montaj_noktasi"] == 2
        assert d["tutar"] == Decimal("1450.00")
        assert d["tutarsiz_kalem"] == 1

    async def test_dokum_olusunca_bekleyenden_duser(self, db, seeded, nokta_ac):
        a = await nokta_ac("AYZ Bilişim")
        await self._is(db, a, tutar=750)
        await self._is(db, a, tutar=350)

        sonuc = await svc.donem_kapat(db, period="2026-10", clock=FakeClock())
        await db.commit()
        assert len(sonuc.dokumler) == 1
        assert Decimal(str(sonuc.dokumler[0].gross_amount)) == Decimal("1100.00")
        assert await svc.dokume_girmemis(db) == []

        # Sonradan girilen iş yeniden görünür ve ikinci çalıştırma onu ekler.
        await self._is(db, a, tutar=200)
        assert (await svc.dokume_girmemis(db))[0]["kalem"] == 1
        await svc.donem_kapat(db, period="2026-10", clock=FakeClock())
        await db.commit()
        dokum = await db.scalar(
            select(PartnerSettlement).where(PartnerSettlement.period == "2026-10")
        )
        await db.refresh(dokum)
        assert Decimal(str(dokum.gross_amount)) == Decimal("1300.00")
        assert await svc.dokume_girmemis(db) == []

    async def test_uc_dogru_yolda_ve_yetkiye_bagli(
        self, client, kullanici_ac, db, seeded, nokta_ac
    ):
        """`/dokume-girmemis`, `/{dokum_id}` tarafından yutulmamalı (422)."""
        a = await nokta_ac("AYZ Bilişim")
        await self._is(db, a, tutar=750)
        await kullanici_ac("muhasebe", "ADMIN")
        await client.post(
            "/api/auth/login", json={"username": "muhasebe", "password": "parola1234"}
        )
        r = await client.get("/api/hakedis/dokume-girmemis")
        assert r.status_code == 200, r.text
        assert r.json()[0]["donem"] == "2026-10"

        await kullanici_ac("satisci", "SATIS")  # hakedis.gor yok
        await client.post("/api/auth/logout")
        await client.post("/api/auth/login", json={"username": "satisci", "password": "parola1234"})
        assert (await client.get("/api/hakedis/dokume-girmemis")).status_code == 403

    async def test_tasinan_dokum_satiri_isi_iki_kez_saydirmaz(self, db, seeded, nokta_ac):
        """Eski uygulamadan taşınan satırlar iş emrine bağlı, KALEME bağlı değil.

        Kontrol yalnız kaleme baksaydı taşınan 83 dökümün işleri "hiçbir
        dökümde değil" görünür, "Dökümleri oluştur" da onları ÖDEME BEKLİYOR
        dökümlerin içine İKİNCİ KEZ yazardı: aynı iş iki kez ödenirdi.
        """
        a = await nokta_ac("AYZ Bilişim")
        wo = await self._is(db, a, donem="2026-06", tutar=350)
        dokum = PartnerSettlement(partner_id=a.id, period="2026-06", status="ODEME_BEKLIYOR")
        db.add(dokum)
        await db.flush()
        db.add(
            SettlementLine(
                settlement_id=dokum.id,
                work_order_id=wo.id,  # kalem bağı YOK — taşınan veri böyle
                work_type="ATS_MONTAJ",
                description="taşınan",
                unit_price=Decimal("350"),
                quantity=1,
                amount=Decimal("350"),
            )
        )
        await db.commit()
        await svc.dokum_tutarlarini_guncelle(db, dokum)
        await db.commit()

        assert await svc.dokume_girmemis(db) == [], "taşınan iş bekliyor görünmemeli"

        await svc.donem_kapat(db, period="2026-06", clock=FakeClock())
        await db.commit()
        await db.refresh(dokum)
        satir = (
            await db.scalars(select(SettlementLine).where(SettlementLine.settlement_id == dokum.id))
        ).all()
        assert len(satir) == 1, "aynı iş döküme ikinci kez yazıldı"
        assert Decimal(str(dokum.gross_amount)) == Decimal("350.00")


class TestNoktaIsleri:
    """Montaj noktasına tıklayınca bütün işleri, plaka plaka görülmeli."""

    sira = 0

    async def _is(self, db, nokta, plaka, kalemler, *, donem="2026-10", gun=10, km=None):
        from app.models import Vehicle

        TestNoktaIsleri.sira += 1
        arac = await db.scalar(select(Vehicle).where(Vehicle.plate == plaka))
        if arac is None:
            arac = Vehicle(plate=plaka)
            db.add(arac)
            await db.flush()
        wo = WorkOrder(
            wo_no=f"NI{TestNoktaIsleri.sira:06d}",
            type="MONTAJ",
            status="TAMAMLANDI",
            assigned_type="MONTAJ_NOKTASI",
            assigned_id=nokta.id,
            vehicle_id=arac.id,
            settlement_period=donem,
            completed_at=_an(2026, int(donem[5:]), gun),
            travel_km=Decimal(km) if km else None,
            travel_unit_price=Decimal("10") if km else None,
        )
        db.add(wo)
        await db.flush()
        for rol, odeme, tutar in kalemler:
            db.add(
                WorkOrderItem(
                    work_order_id=wo.id,
                    action="TAKILDI",
                    device_role=rol,
                    payability=odeme,
                    non_payable_reason="KENDI_SATISI" if odeme == "ODENMEYECEK" else None,
                    unit_price=Decimal(str(tutar)),
                    price_source="TARIFE",
                )
            )
        await db.commit()
        return wo

    async def test_butun_isler_plaka_ve_odeme_kirilimiyla(self, db, seeded, nokta_ac):
        a = await nokta_ac("AYZ Bilişim")
        b = await nokta_ac("Doğru Oto")
        await self._is(
            db,
            a,
            "34ABC123",
            [("BIRINCIL_TAKIP", "ODENECEK", 350), ("KAMERA", "ODENECEK", 400)],
            km=12,
        )
        await self._is(db, a, "34ABC123", [("YARDIMCI_KAMERA", "ODENMEYECEK", 150)], gun=15)
        await self._is(db, a, "06XYZ99", [("BIRINCIL_TAKIP", "KARAR_BEKLIYOR", 350)])
        await self._is(db, a, "35QQ1", [("BIRINCIL_TAKIP", "ODENECEK", 300)], donem="2026-09")
        await self._is(db, b, "34ABC123", [("BIRINCIL_TAKIP", "ODENECEK", 999)])  # başka nokta

        await svc.donem_kapat(db, period="2026-10", clock=FakeClock())
        await db.commit()

        hepsi = await svc.nokta_isleri(db, a.id)
        assert hepsi["donemler"] == ["2026-10", "2026-09"]
        assert hepsi["ozet"]["is_emri"] == 4
        assert hepsi["ozet"]["plaka"] == 3
        assert hepsi["ozet"]["kalem"] == 5
        assert hepsi["ozet"]["odenmeyecek_kalem"] == 1
        assert hepsi["ozet"]["karar_bekleyen"] == 1

        ekim = await svc.nokta_isleri(db, a.id, "2026-10")
        assert ekim["ozet"]["is_emri"] == 3
        assert ekim["ozet"]["tutar"] == Decimal("750.00")  # ödenmeyecek/karar bekleyen hariç
        assert ekim["ozet"]["yol_tutari"] == Decimal("120.00")
        assert ekim["ozet"]["genel_toplam"] == Decimal("870.00")
        assert [d["donem"] for d in ekim["dokumler"]] == ["2026-10"]

        kalemler = {(i["plaka"], k["rol"]): k for i in ekim["isler"] for k in i["kalemler"]}
        assert kalemler[("34ABC123", "BIRINCIL_TAKIP")]["dokum"]["durum"] == "TASLAK"
        assert kalemler[("34ABC123", "YARDIMCI_KAMERA")]["dokum"] is None
        assert kalemler[("34ABC123", "YARDIMCI_KAMERA")]["neden"] == "KENDI_SATISI"
        assert kalemler[("06XYZ99", "BIRINCIL_TAKIP")]["dokum"] is None
        assert all(k["tutar"] != Decimal("999.00") for k in kalemler.values())

    async def test_tasinan_satir_is_emrinin_dokumunu_gosterir(self, db, seeded, nokta_ac):
        a = await nokta_ac("AYZ Bilişim")
        wo = await self._is(
            db, a, "34ABC123", [("BIRINCIL_TAKIP", "ODENECEK", 350)], donem="2026-06"
        )
        dokum = PartnerSettlement(partner_id=a.id, period="2026-06", status="ODENDI")
        db.add(dokum)
        await db.flush()
        db.add(
            SettlementLine(
                settlement_id=dokum.id,
                work_order_id=wo.id,
                work_type="ATS_MONTAJ",
                unit_price=Decimal("350"),
                quantity=1,
                amount=Decimal("350"),
            )
        )
        await db.commit()
        sonuc = await svc.nokta_isleri(db, a.id)
        assert sonuc["isler"][0]["kalemler"][0]["dokum"] == {
            "id": dokum.id,
            "donem": "2026-06",
            "durum": "ODENDI",
        }

    async def test_uc_ve_yetki(self, client, kullanici_ac, db, seeded, nokta_ac):
        a = await nokta_ac("AYZ Bilişim")
        await self._is(db, a, "34ABC123", [("BIRINCIL_TAKIP", "ODENECEK", 350)])
        await kullanici_ac("muhasebe", "ADMIN")
        await client.post(
            "/api/auth/login", json={"username": "muhasebe", "password": "parola1234"}
        )
        r = await client.get(f"/api/hakedis/montaj-noktasi/{a.id}?donem=2026-10")
        assert r.status_code == 200, r.text
        assert r.json()["isler"][0]["plaka"] == "34ABC123"
        assert (await client.get("/api/hakedis/montaj-noktasi/999999")).status_code == 404
        assert (
            await client.get(f"/api/hakedis/montaj-noktasi/{a.id}?donem=bozuk")
        ).status_code in (400, 422)

        await kullanici_ac("satisci", "SATIS")
        await client.post("/api/auth/logout")
        await client.post("/api/auth/login", json={"username": "satisci", "password": "parola1234"})
        assert (await client.get(f"/api/hakedis/montaj-noktasi/{a.id}")).status_code == 403


class TestDokumSatirAyrintisi:
    """Döküm ekranında satırın plakası, cihazı; dökümün Excel'i."""

    async def test_satirda_plaka_ve_excel(self, client, kullanici_ac, db, seeded, nokta_ac):
        from io import BytesIO

        from openpyxl import load_workbook

        a = await nokta_ac("Hopa Elektronik")
        yardimci = TestNoktaIsleri()
        await yardimci._is(db, a, "08ABC123", [("BIRINCIL_TAKIP", "ODENECEK", 350)])
        await yardimci._is(db, a, "08XYZ45", [("KAMERA", "ODENECEK", 750)])
        sonuc = await svc.donem_kapat(db, period="2026-10", clock=FakeClock())
        await db.commit()
        dokum_id = sonuc.dokumler[0].id

        await kullanici_ac("muhasebe", "ADMIN")
        await client.post(
            "/api/auth/login", json={"username": "muhasebe", "password": "parola1234"}
        )
        r = await client.get(f"/api/hakedis/{dokum_id}")
        assert r.status_code == 200, r.text
        assert {s["plaka"] for s in r.json()["satirlar"]} == {"08ABC123", "08XYZ45"}
        assert all(s["is_emri_no"] for s in r.json()["satirlar"])

        r = await client.get(f"/api/hakedis/{dokum_id}/excel")
        assert r.status_code == 200, r.text
        assert "filename*=UTF-8''" in r.headers["content-disposition"]
        ws = load_workbook(BytesIO(r.content)).active
        satirlar = list(ws.iter_rows(values_only=True))
        assert satirlar[0][2] == "Plaka"
        assert {satirlar[1][2], satirlar[2][2]} == {"08ABC123", "08XYZ45"}
        assert satirlar[-6][-2:] == ("Brüt", 1100.0)
        assert satirlar[-1][-2:] == ("Net ödenecek", 1320.0)  # FATURA: +%20 KDV

    async def test_tasinan_satir_kalemle_tutardan_eslenir(self, db, seeded, nokta_ac):
        a = await nokta_ac("Hopa Elektronik")
        wo = await TestNoktaIsleri()._is(
            db, a, "08ABC123", [("BIRINCIL_TAKIP", "ODENECEK", 350), ("KAMERA", "ODENECEK", 750)]
        )
        kalemler = (
            await db.scalars(select(WorkOrderItem).where(WorkOrderItem.work_order_id == wo.id))
        ).all()
        kalemler[1].product_id = None
        dokum = PartnerSettlement(partner_id=a.id, period="2026-10", status="ODENDI")
        db.add(dokum)
        await db.flush()
        satirlar = [
            SettlementLine(
                settlement_id=dokum.id,
                work_order_id=wo.id,
                work_type="X",
                unit_price=Decimal(t),
                quantity=1,
                amount=Decimal(t),
            )
            for t in ("750", "350")
        ]
        db.add_all(satirlar)
        await db.commit()
        ayrinti = await svc.satir_ayrintilari(db, satirlar)
        assert {a["plaka"] for a in ayrinti.values()} == {"08ABC123"}


class TestNoktaDisaAktarim:
    """Montaj noktası ekranı PDF ve Excel — ekrandaki filtreyle aynı içerik."""

    async def _hazirla(self, db, nokta_ac):
        a = await nokta_ac("Hopa Elektronik")
        y = TestNoktaIsleri()
        await y._is(db, a, "34ANS209", [("BIRINCIL_TAKIP", "ODENECEK", 350)], km=10)
        await y._is(db, a, "34RJY660", [("KAMERA", "ODENMEYECEK", 750)])
        return a

    async def test_suzgec_ekranla_ayni(self, db, seeded, nokta_ac):
        a = await self._hazirla(db, nokta_ac)
        veri = await svc.nokta_isleri(db, a.id, "2026-10")
        assert svc.nokta_isleri_suz(veri, ara="34 rjy")["ozet"]["is_emri"] == 1
        sadece = svc.nokta_isleri_suz(veri, odeme="ODENECEK")
        assert sadece["ozet"]["kalem"] == 1
        assert sadece["ozet"]["genel_toplam"] == Decimal("450.00")  # 350 + 10 km × 10

    async def test_excel_ve_pdf(self, client, kullanici_ac, db, seeded, nokta_ac):
        from io import BytesIO

        from openpyxl import load_workbook

        a = await self._hazirla(db, nokta_ac)
        await kullanici_ac("muhasebe", "ADMIN")
        await client.post(
            "/api/auth/login", json={"username": "muhasebe", "password": "parola1234"}
        )
        taban = f"/api/hakedis/montaj-noktasi/{a.id}"

        r = await client.get(f"{taban}/excel?donem=2026-10")
        assert r.status_code == 200, r.text
        satirlar = list(load_workbook(BytesIO(r.content)).active.iter_rows(values_only=True))
        assert satirlar[0][0] == "Plaka"
        plakalar = {s[0] for s in satirlar[1:] if s[0]}
        assert plakalar == {"34ANS209", "34RJY660"}
        assert ("Toplam ödenecek", 450.0) in [s[12:14] for s in satirlar]

        r = await client.get(f"{taban}/excel?donem=2026-10&ara=rjy")
        satirlar = list(load_workbook(BytesIO(r.content)).active.iter_rows(values_only=True))
        assert {s[0] for s in satirlar[1:] if s[0]} == {"34RJY660"}

        assert (await client.get(f"{taban}/excel?odeme=BOZUK")).status_code == 422

        r = await client.get(f"{taban}/pdf?donem=2026-10")
        if r.status_code == 503:  # WeasyPrint sistem kütüphanesi yoksa
            pytest.skip(r.text)
        assert r.status_code == 200, r.text
        assert r.content[:5] == b"%PDF-"
