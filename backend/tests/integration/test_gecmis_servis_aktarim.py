"""Geçmiş servis kayıtları aktarımı (KARARLAR 2026-12-29). Adlar uydurmadır."""

import io
from datetime import UTC, date, datetime

import pytest
from openpyxl import Workbook
from sqlalchemy import func, select

from app.clock import FakeClock
from app.models import Account, ServiceOrder, ServiceOrderAssignment, ServiceResult
from app.services.imports import gecmis_servis as gs
from app.services.teknik_servis import guvenlik_formlari, onay, panel

pytestmark = pytest.mark.integration

IS_BASLIK = [
    "Servis No", "Açılış", "Kapanış", "Gidiş Sayısı", "Cari", "Formdaki Müşteri Adı",
    "Adres / Şube", "İlgili Kişi", "İlgili Kişi Telefonu", "İş Türü", "Bildirilen Arıza",
    "Yapılan İşler", "Teknisyenler", "İş Emrini Veren", "Araç Plakası", "Durum",
    "Kalan İş / Açıklama", "Kararınız", "Form No", "Kontrol Edilecek Bilgi", "Birim",
]  # fmt: skip


def is_satiri(no, acilis, **k):
    d = {
        "Servis No": no, "Açılış": acilis, "Cari": "ÖRNEK AVM", "İş Türü": "Arıza / onarım",
        "Yapılan İşler": "Kart değişti", "Durum": "KAPALI", "Kapanış": acilis,
        "Adres / Şube": "Merkez", **k,
    }  # fmt: skip
    return [d.get(b) for b in IS_BASLIK]


def dosya(isler, gidisler=None, cihazlar=(), parcalar=(), ayni=None) -> bytes:
    wb = Workbook()
    wb.active.title = "Özet"
    wb.active.append(["Geçmiş servis işleri"])
    ws = wb.create_sheet("İşler")
    ws.append(IS_BASLIK)
    for s in isler:
        ws.append(s)
    if gidisler is None:
        gidisler = [[s[0], s[1], None, f"foto-{s[0]}.jpg", s[11]] for s in isler]
    ws = wb.create_sheet("Gidişler (Formlar)")
    ws.append(
        ["Servis No", "Tarih", "Form No", "Fotoğraf Adı", "Yapılan İşlem", "Teknisyen",
         "Formu İmzalayan Müşteri"]
    )  # fmt: skip
    for g in gidisler:
        ws.append(g)
    ws = wb.create_sheet("Cihazlar")
    ws.append(["Servis No", "Tarih", "Cari", "Marka / Model", "Seri No", "Emin değil"])
    for c in cihazlar:
        ws.append(c)
    ws = wb.create_sheet("Parçalar")
    ws.append(["Servis No", "Tarih", "Cari", "Parça", "Adet"])
    for p in parcalar:
        ws.append(p)
    if ayni:
        ws = wb.create_sheet("Emin Olunmayan Eşleşme")
        ws.append(["1. İş", "Tarih", "2. İş", "Tarih", "Aynı iş mi?"])
        ws.append(ayni)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


G = datetime


async def _giris(client, kullanici_ac):
    await kullanici_ac("yonetici", "ADMIN")
    await client.post("/api/auth/login", json={"username": "yonetici", "password": "parola1234"})


async def _yukle(client, icerik, ad="aktarim.xlsx"):
    return await client.post("/api/ice-aktarma/gecmis_servis", files={"file": (ad, icerik)})


async def _aktar(client, icerik, kararlar=None):
    r = await _yukle(client, icerik)
    assert r.status_code == 201, r.text
    u = await client.post(
        f"/api/ice-aktarma/partiler/{r.json()['parti']['id']}/uygula",
        json={"kararlar": kararlar or {}},
    )
    assert u.status_code == 200, u.text
    return r.json()["satirlar"], u.json()["sonuc"]


async def _is(db, no) -> ServiceOrder:
    return await db.scalar(
        select(ServiceOrder)
        .where(ServiceOrder.so_no == no)
        .execution_options(populate_existing=True)
    )


class TestCozumleyiciler:
    def test_marka_model(self):
        assert gs.marka_model_ayir("Smiths Heimann HS 6030i (X-Ray)") == {
            "marka": "Smiths Heimann", "model": "HS 6030i", "cihaz_tipi": "X-Ray",
        }  # fmt: skip
        assert gs.marka_model_ayir("HS 6040 (model okunamadı)")["model"].endswith("okunamadı)")

    @pytest.mark.parametrize("ham", ["—", "KMD", "Seri yok", "— (Mescit Girişi)", "12"])
    def test_seri_olmayan(self, ham):
        assert not gs.seri_mi(ham)

    def test_seri_ve_tarih(self):
        assert gs.seri_mi("0012-A")
        assert gs.gun_coz("2025-01-22 00:00:00") == gs.gun_coz("22.01.2025") == date(2025, 1, 22)
        assert gs.gun_coz("belirsiz") is None

    def test_musteri_anahtari(self):
        assert gs.musteri_anahtari("T.C. Örnek Kurumu Md.") == "ornek kurumu"


class TestAktarim:
    async def test_cok_gidisli_kapali_is(self, client, kullanici_ac, db):
        """Tek iş, iki gidiş; numara, kişi, plaka, parça ve seri eksiksiz gelir."""
        tek = await kullanici_ac("deniz örnek", "SERVIS_TEKNISYEN")
        db.add(Account(title="ÖRNEK AVM", is_musteri=True))
        await db.commit()
        await _giris(client, kullanici_ac)
        satirlar, sonuc = await _aktar(client, dosya(
            [is_satiri(
                "2025-0001", G(2025, 1, 22),
                **{
                    "Kapanış": G(2025, 2, 6), "İlgili Kişi": "Ayla Deneme",
                    "İlgili Kişi Telefonu": "0500 000 00 01, 0500 000 00 02",
                    "Bildirilen Arıza": "Görüntü yok", "Teknisyenler": "Deniz Örnek, Ali Yok",
                    "İş Emrini Veren": "Kaya Deneme", "Araç Plakası": "34 ABC 123, 34 ABC 456",
                },
            )],
            gidisler=[
                ["2025-0001", G(2025, 1, 22), "000101", "a.jpg", "Kasa alındı", "Deniz Örnek",
                 "Ece Deneme"],
                ["2025-0001", G(2025, 2, 6), "000102", "b.jpg", "Kasa takıldı", "Ali Yok", None],
            ],
            cihazlar=[
                ["2025-0001", None, None, "Garrett PD 6500i (KMD)", "0042-X", None],
                ["2025-0001", None, None, "PowerGuard PG-6040 (X-Ray)", "PG7731", "Evet"],
                ["2025-0001", None, None, "X-Ray", "Seri yok", None],
                ["2025-0001", None, None, "Garrett PD6500 (KMD)", "0042-X (?)", "Evet"],
            ],
            parcalar=[["2025-0001", None, None, "PC kasası", 1]],
        ))  # fmt: skip
        assert satirlar[0]["hatalar"] == [] and satirlar[0]["cakisma"] is None
        assert sonuc["eklendi"] == 1
        so = await _is(db, "2025-0001")
        assert so.status == "KAPATILDI" and so.customer_id is not None
        assert so.closed_at.date() == date(2025, 2, 6) and so.created_at.date() == date(2025, 1, 22)
        assert so.konu == "Görüntü yok"
        assert so.is_emri_veren == "Kaya Deneme" and so.arac_plaka == "34 ABC 123"
        assert so.iletisim_ad == "Ayla Deneme" and so.iletisim_telefon == "0500 000 00 01"
        assert "0500 000 00 02" in so.gecmis_bilgi["ek_iletisim"]
        assert [g["yapilan"] for g in so.gecmis_bilgi["gidisler"]] == [
            "Kasa alındı", "Kasa takıldı",
        ]  # fmt: skip
        assert so.gecmis_bilgi["parcalar"] == [{"parca": "PC kasası", "adet": "1"}]
        seriler = {s.seri_no: s for s in so.seriler}
        assert set(seriler) == {"0042-X", "PG7731"}
        assert seriler["0042-X"].marka == "Garrett" and seriler["0042-X"].notlar is None
        assert "kesin okunamadı" in seriler["PG7731"].notlar
        ekip = (await db.scalars(select(ServiceOrderAssignment.user_id))).all()
        assert ekip == [tek.id]
        assert await db.scalar(select(ServiceResult.yapilan_islem)) == "Kart değişti"

        d = (await client.get(f"/api/teknik-servis/isler/{so.id}")).json()
        assert d["gecmis_kayit"] and len(d["gecmis_bilgi"]["gidisler"]) == 2
        # İş emri çıktısında iş emrini veren ve kullanılan bütün plakalar yazar.
        form = await guvenlik_formlari.teknik_baglam(
            db, so, FakeClock(datetime(2026, 12, 29, 9, tzinfo=UTC))
        )
        assert form["is_emri_veren"] == "Kaya Deneme"
        assert [p["ad"] for p in form["parcalar"]] == ["PC kasası"]
        assert {u["seri"] for u in form["urunler"]} == {"0042-X", "PG7731 (?)"}
        assert form["arac_plaka"] == "34 ABC 123, 34 ABC 456"

    async def test_durum_ve_karar(self, client, kullanici_ac, db):
        await _giris(client, kullanici_ac)
        k = "KONTROL EDİLECEK"
        satirlar, _ = await _aktar(client, dosya([
            is_satiri("2025-0001", G(2025, 1, 1), Durum=k, Kapanış=None),
            is_satiri("2025-0002", G(2025, 1, 2), Durum=k, Kapanış=None, Kararınız="Kapat"),
            is_satiri("2025-0003", G(2025, 1, 3), Durum="AÇIK", Kapanış=None),
            is_satiri("2025-0004", G(2025, 1, 4), Kararınız="Açık kalsın"),
            is_satiri("2025-0005", G(2025, 1, 5), Kararınız="belki"),
            is_satiri("2024-0006", G(2025, 1, 6)),
            is_satiri("2025-0007", G(2025, 1, 7), **{"İş Türü": "Bilinmez"}),
            is_satiri("2025-0008", G(2025, 1, 8), Kapanış=G(2025, 1, 1)),
        ]))  # fmt: skip
        assert [bool(s["hatalar"]) for s in satirlar] == [False] * 4 + [True] * 4
        durumlar = dict((await db.execute(select(ServiceOrder.so_no, ServiceOrder.status))).all())
        assert durumlar == {
            "2025-0001": "PLANLAMADA", "2025-0002": "KAPATILDI",
            "2025-0003": "PLANLAMADA", "2025-0004": "PLANLAMADA",
        }  # fmt: skip
        assert (await _is(db, "2025-0002")).closed_at.date() == date(2025, 1, 2)

    async def test_ikinci_yukleme_ve_kayan_numara(self, client, kullanici_ac, db):
        """Form eklenince numara kaysa bile aynı form ikinci kez iş açmaz."""
        await _giris(client, kullanici_ac)
        await _aktar(client, dosya([is_satiri("2025-0001", G(2025, 1, 5))]))
        s = (
            await _yukle(
                client,
                dosya(
                    [is_satiri("2025-0001", G(2025, 1, 2)), is_satiri("2025-0002", G(2025, 1, 5))],
                    gidisler=[
                        ["2025-0001", G(2025, 1, 2), None, "yeni.jpg", "x"],
                        ["2025-0002", G(2025, 1, 5), None, "foto-2025-0001.jpg", "x"],
                    ],
                ),
            )
        ).json()["satirlar"]
        assert any("başka bir işte" in h for h in s[0]["hatalar"])
        assert any("daha önce aktarılmış (2025-0001)" in h for h in s[1]["hatalar"])
        assert await db.scalar(select(func.count()).select_from(ServiceOrder)) == 1

    async def test_erpdeki_isle_kiyas(self, client, kullanici_ac, db):
        """Yakın tarihli aynı müşteri/seri çakışmadır; seçilmezse açılmaz."""
        await _giris(client, kullanici_ac)
        erp = ServiceOrder(
            so_no="SRV-202611-000001", birim="GUVENLIK", tur="ARIZA", kategori="GUNLUK_SERVIS",
            konu="x", customer_name_raw="Örnek AVM Yönetimi", source_system="Test", source_ref="1",
            created_at=datetime(2026, 11, 12, 9, tzinfo=UTC),
        )  # fmt: skip
        db.add(erp)
        await db.commit()
        icerik = dosya([
            is_satiri("2026-0001", G(2026, 11, 10)),
            is_satiri("2026-0002", G(2026, 10, 1)),
            is_satiri("2026-0003", G(2026, 11, 10), Cari="BAŞKA FİRMA"),
            is_satiri("2026-0004", G(2026, 12, 3), Cari="BAŞKA FİRMA"),
        ])  # fmt: skip
        s, sonuc = await _aktar(client, icerik)
        assert "SRV-202611-000001 (12.11.2026, aynı müşteri)" in s[0]["cakisma"]["aciklama"]
        assert s[1]["cakisma"] is None and s[2]["cakisma"] is None
        assert "01.12.2026 ve sonrası" in s[3]["cakisma"]["aciklama"]
        assert sonuc["eklendi"] == 2
        _, sonuc = await _aktar(client, icerik, {1: "guncelle"})
        assert sonuc["eklendi"] == 1 and await _is(db, "2026-0001") is not None

    async def test_haberlesme_isleri(self, client, kullanici_ac, db):
        """Haberleşme: ayrı numara serisi, telsiz markası, frekans işi; kıyas birim içinde."""
        await _giris(client, kullanici_ac)
        db.add(ServiceOrder(
            so_no="SRV-202611-000001", birim="GUVENLIK", tur="ARIZA", kategori="GUNLUK_SERVIS",
            konu="x", customer_name_raw="Örnek AVM", source_system="Test", source_ref="1",
            created_at=datetime(2026, 11, 10, 9, tzinfo=UTC),
        ))  # fmt: skip
        await db.commit()
        h = {"Birim": "Haberleşme"}
        s, sonuc = await _aktar(client, dosya(
            [
                is_satiri("H-2026-0001", G(2026, 11, 10), **h, **{"İş Türü": "Programlama"}),
                is_satiri("2026-0001", G(2026, 5, 1)),
                is_satiri("2026-0002", G(2026, 5, 1), **h),
                is_satiri("H-2026-0003", G(2026, 5, 1)),
                is_satiri("2026-0004", G(2026, 5, 1), **{"İş Türü": "Programlama"}),
                is_satiri("2026-0005", G(2026, 5, 1), Birim="Bilinmez"),
            ],
            cihazlar=[["H-2026-0001", None, None, "Hytera HM789", "22X00A0001", None]],
        ))  # fmt: skip
        assert [bool(x["hatalar"]) for x in s] == [False, False, True, True, True, True]
        assert s[0]["cakisma"] is None and sonuc["eklendi"] == 2
        so = await _is(db, "H-2026-0001")
        assert (so.birim, so.tur, so.status) == ("HABERLESME", "FREKANS_AYARLAMA", "KAPATILDI")
        assert (so.seriler[0].marka, so.seriler[0].model) == ("Hytera", "HM789")
        assert (await _is(db, "2026-0001")).birim == "GUVENLIK"
        uc = f"/api/teknik-servis/isler/{so.id}"
        d = (await client.get(uc)).json()
        assert len(d["gecmis_bilgi"]["gidisler"]) == 1 and d["sonuc"]
        r = await client.get(f"{uc}/servis-formu.pdf")
        assert r.status_code == 200 and r.content[:4] == b"%PDF"

    async def test_ayni_is_isareti_ve_eksik_sayfa(self, client, kullanici_ac):
        await _giris(client, kullanici_ac)
        r = await _yukle(client, dosya(
            [is_satiri("2025-0001", G(2025, 1, 1)), is_satiri("2025-0002", G(2025, 1, 2))],
            ayni=["2025-0001", None, "2025-0002", None, "Evet"],
        ))  # fmt: skip
        s = r.json()["satirlar"]
        assert s[0]["hatalar"] == [] and "birleştirilip" in s[1]["hatalar"][0]
        wb = Workbook()
        wb.active.title = "İşler"
        wb.active.append(IS_BASLIK)
        b = io.BytesIO()
        wb.save(b)
        r = await _yukle(client, b.getvalue())
        assert r.status_code == 422 and "Gidişler" in r.json()["detail"]

    @pytest.mark.parametrize("rol", ["SERVIS_TEKNISYEN", "SERVIS_SEF"])
    async def test_izin(self, client, kullanici_ac, rol):
        """Toplu geçmiş yükleme yalnız veri göçü yetkisiyle yapılır."""
        await kullanici_ac("biri", rol)
        await client.post("/api/auth/login", json={"username": "biri", "password": "parola1234"})
        assert (await _yukle(client, b"x")).status_code == 403


class TestGunlukIslereEtkisi:
    async def test_panel_liste_ve_kapatma(self, client, kullanici_ac, db):
        """Açık geçmiş iş panelde sayılmaz, süzgeçle bulunur, normal kapatılabilir."""
        await _giris(client, kullanici_ac)
        await _aktar(client, dosya(
            [is_satiri("2025-0001", G(2025, 1, 1), Durum="AÇIK", Kapanış=None,
                       **{"İş Türü": "Periyodik bakım"}),
             is_satiri("2025-0002", G(2025, 1, 2))],
            cihazlar=[["2025-0001", None, None, "Garrett PD 6500i (KMD)", "0042-X", None]],
        ))  # fmt: skip
        saat = FakeClock(datetime(2026, 12, 29, 9, tzinfo=UTC))
        for kpi in ("acik", "atanmamis"):
            stmt = panel.kpi_suzgeci(kpi).suzgec(select(ServiceOrder.id), None, saat, None)
            assert (await db.scalars(stmt)).all() == [], kpi
        uc = "/api/teknik-servis/isler"
        assert {x["so_no"] for x in (await client.get(uc + "?gecmis=true")).json()} == {
            "2025-0001", "2025-0002",
        }  # fmt: skip
        assert (await client.get(uc + "?gecmis=false&kapali_dahil=true")).json() == []
        so = await _is(db, "2025-0001")
        d = (await client.get(f"{uc}/{so.id}")).json()
        assert {g["hedef"] for g in d["gecisler"]} & {"TAMAMLANDI", "KAPATILDI", "ISLEMDE"}

    async def test_raporlara_girer(self, client, kullanici_ac, db):
        """Geçmiş iş sayılara ve kırılımlara girer; formda olmayan ölçüyü bozmaz."""
        await kullanici_ac("deniz örnek", "SERVIS_TEKNISYEN")
        await _giris(client, kullanici_ac)
        await _aktar(client, dosya(
            [is_satiri("2023-0001", G(2023, 1, 12), Teknisyenler="Deniz Örnek"),
             is_satiri("2025-0001", G(2025, 1, 22), Kapanış=G(2025, 2, 6))],
            gidisler=[
                ["2023-0001", G(2023, 1, 12), "1", "a.jpg", "Kart değişti", "Deniz Örnek", None],
                ["2025-0001", G(2025, 1, 22), "2", "b.jpg", "Kasa alındı", None, None],
                ["2025-0001", G(2025, 2, 6), "3", "c.jpg", "Kasa takıldı", None, None],
            ],
        ))  # fmt: skip
        kok = "/api/teknik-servis/raporlar"
        # 2023'ten bugüne tek rapor (sınır 60 ay).
        q = {"baslangic": "2022-01-01", "bitis": "2026-12-31"}
        r = await client.get(f"{kok}/ozet", params=q)
        assert r.status_code == 200, r.text
        o = r.json()
        k = {x["kod"]: x["deger"] for x in o["kpiler"]}
        assert (k["rapor_gelen"], k["rapor_cozulen"], o["toplamlar"]["cozuldu"]) == (2, 2, 2)
        assert k["rapor_donem_sonu_acik"] == 0
        assert (k["rapor_tekrar_ziyaret"], k["rapor_ziyaret_kaydi_yok"]) == (1, 0)
        for kod in ("rapor_sure_eksik", "rapor_sla_damgasiz", "rapor_tekrar_payda"):
            assert k[kod] == 0, kod
        olcu = {x["kod"]: x["deger"] for x in o["olcumler"]}
        assert olcu["tekrar_ziyaret_orani"] == 50.0
        for kod in ("kisi_saat", "cozum_suresi_ort", "sla_uyum", "tekrar_ariza_orani"):
            assert olcu[kod] is None, kod  # "—", 0 değil
        assert o["gecmis_degisebilir"] is False
        # Sayı = tıklanınca açılan liste.
        for kod in ("rapor_cozulen", "rapor_tekrar_ziyaret"):
            liste = await client.get(f"{kok}/kpi-liste", params={**q, "kpi": kod})
            assert int(liste.headers["X-Toplam-Kayit"]) == k[kod], kod
        r = await client.get(f"{kok}/kirilim", params={**q, "boyut": "teknisyen"})
        satir = {s["ad"].lower(): s for s in r.json()["satirlar"]}["deniz örnek"]
        assert (satir["cozuldu"], satir["sure_eksik"], satir["kisi_saat"]) == (1, 0, None)
        # Panel "Tamamlanan" kutusu da aynı işleri sayar.
        saat = FakeClock(datetime(2026, 12, 29, 9, tzinfo=UTC))
        stmt = panel.kpi_suzgeci("tamamlanan").suzgec(
            select(ServiceOrder.id), None, saat, "20250201-20250228"
        )
        assert len((await db.scalars(stmt)).all()) == 1
        assert (await client.get(f"{kok}/kitap.xlsx", params=q)).status_code == 200

    async def test_bakim_formunda_yapilan_is_ve_saat(self, client, kullanici_ac, db):
        """Tek gidişte saat ve yapılan iş, kâğıt formdaki gibi basılır."""
        await _giris(client, kullanici_ac)
        await _aktar(
            client,
            dosya([is_satiri("2025-0001", G(2025, 1, 1), **{"İş Türü": "Periyodik bakım"})]),
        )
        so = await _is(db, "2025-0001")
        so.gecmis_bilgi = {
            "gidisler": [
                {"yapilan": "x", "baslangic": "10:00", "bitis": "12:30", "imzalayan": "Ece D."}
            ]
        }
        b = await guvenlik_formlari.bakim_baglam(
            db, so, FakeClock(datetime(2026, 12, 29, 9, tzinfo=UTC))
        )
        assert (b["form"]["baslangic_saati"], b["form"]["bitis_saati"]) == ("10:00", "12:30")
        assert b["form"]["yapilan_islem"] == "Kart değişti" and b["imzalayan"] == "Ece D."
        assert b["tarih"] == "01.01.2025"

    async def test_kvkk_temizligi(self):
        b = {"gidisler": [{"yapilan": "x", "imzalayan": "Ece Deneme"}], "ek_iletisim": "Ece"}
        assert onay.gecmis_kisisel_temizle(b) == {"gidisler": [{"yapilan": "x"}]}
