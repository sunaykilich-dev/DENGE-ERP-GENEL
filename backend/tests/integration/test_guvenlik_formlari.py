"""Güvenlik Sistemleri: Teknik Servis Formu ve Servis Bakım Formu (2026-12-03).

Onarım/bakım fişi ve genel servis formu yerine Denge kâğıt formları
(PR.07-FR.08) sistemde doldurulur, kâğıt düzeninde basılır; sıra no otomatik.
"""

import pytest
from servis_yardimci import giris

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


async def _pdf_ve_html(client, db, so_id: int, beklenen_ad: str, *metinler: str) -> None:
    """PDF ucu (motor yoksa 503 — PDF Docker imajında üretilir) + HTML içeriği."""
    from app.clock import RealClock
    from app.models import ServiceOrder
    from app.services.pdf import html_uret
    from app.services.teknik_servis import guvenlik_formlari as gf

    r = await client.get(f"{IS}/{so_id}/guvenlik-formu.pdf")
    if r.status_code == 200:
        assert r.content[:4] == b"%PDF" and beklenen_ad in r.headers["content-disposition"]
    else:
        assert r.status_code == 503, r.text
    so = await db.get(ServiceOrder, so_id)
    await db.refresh(so)
    if gf.bakim_mi(so):
        html = html_uret("servis_bakim_formu.html", **await gf.bakim_baglam(db, so, RealClock()))
    else:
        html = html_uret("teknik_servis_formu.html", **await gf.teknik_baglam(db, so, RealClock()))
    for m in metinler:
        assert m in html, m
    assert "İŞ AKIŞI" in html and "Açılış" in html  # 2026-12-04 iş akışı
    assert "KİRALAMA" not in html and "NAKLİYE" not in html  # 2026-12-04
    assert "SIRA NO" not in html  # numara = iş emri no


def _govde(hesap_id: int, **kw) -> dict:
    g = {
        "birim": "GUVENLIK",
        "tur": "ARIZA",
        "konu": "X-Ray görüntü vermiyor",
        "customer_id": hesap_id,
        "talep_kanali": "TELEFON",
        "iletisim_ad": "Tesis Sorumlusu",
        "iletisim_telefon": "+905321112233",
        "seriler": ["116672"],
    }
    g.update(kw)
    return g


async def test_teknik_servis_formu_doldurulur_ve_basilir(
    client, db, birimli_kullanici_ac, lokasyon_ac
):
    await birimli_kullanici_ac("gf_op", "SERVIS_OPERASYON", ["GUVENLIK", "HABERLESME"])
    lok = await lokasyon_ac()
    await giris(client, "gf_op")
    r = await client.post(IS, json=_govde(lok.account_id))
    assert r.status_code == 201, r.text
    so_id = r.json()["id"]
    so_no = r.json()["so_no"]
    form = (await client.get(f"{IS}/{so_id}/teknik-servis-formu")).json()
    # 2026-12-04: formda ayrı sıra no yok, iş emri numarası yazar.
    assert form["form_no"] == so_no
    assert form["servis_turleri"] == [] and form["kayitli"] is False

    yol = f"{IS}/{so_id}/teknik-servis-formu"
    assert (await client.put(yol, json={"servis_turleri": ["UYDURMA"]})).status_code == 400
    # Gereksiz kutular kaldırıldı (2026-12-04): KİRALAMA, NAKLİYE yok.
    assert (await client.put(yol, json={"servis_turleri": ["KIRALAMA"]})).status_code == 400
    assert (await client.put(yol, json={"servis_turleri": ["NAKLIYE"]})).status_code == 400
    assert (await client.put(yol, json={"baslangic_saati": "25:00"})).status_code == 400
    r = await client.put(
        yol,
        json={
            "servis_turleri": ["GARANTI_DISI", "YEDEK_PARCA"],
            "baslangic_saati": "9:30",
            "bitis_saati": "11:05",
            "yapilan_islem": "Görüntü kartı değiştirildi, test edildi.",
            "sonuc": "TAMAMLANDI",
            "not": "Cihaz faal teslim edildi.",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["baslangic_saati"] == "09:30" and r.json()["kayitli"] is True

    await _pdf_ve_html(
        client, db, so_id, "teknik-servis-formu",
        "TEKNİK SERVİS FORMU", f'İŞ EMRİ NO: <span class="mono">{so_no}',
        "GARANTİ DIŞI", "Görüntü kartı değiştirildi",
        "116672", "PR.07-FR.08/00",
    )  # fmt: skip

    # Güvenlik dışı işte form yok.
    r = await client.post(
        IS, json=_govde(lok.account_id, birim="HABERLESME", nitelikler=["ARIZA"], seriler=["H-1"])
    )
    assert r.status_code == 201, r.text
    hid = r.json()["id"]
    assert (await client.put(f"{IS}/{hid}/teknik-servis-formu", json={})).status_code == 409
    assert (await client.get(f"{IS}/{hid}/guvenlik-formu.pdf")).status_code == 409


async def test_servis_bakim_formu_basilir(client, db, birimli_kullanici_ac, lokasyon_ac):
    await birimli_kullanici_ac("gf_op2", "SERVIS_OPERASYON", ["GUVENLIK"])
    lok = await lokasyon_ac()
    await giris(client, "gf_op2")
    r = await client.post(
        IS,
        json=_govde(
            lok.account_id,
            tur="PLANSIZ_BAKIM",
            konu="Periyodik bakım",
            seriler=[],
            serisiz_cihazlar=[{"marka": "CEIA", "model": "HI-PE"}],
        ),
    )
    assert r.status_code == 201, r.text
    so_id = r.json()["id"]
    form = (await client.get(f"{IS}/{so_id}/teknik-servis-formu")).json()
    assert form["servis_turleri"] == ["BAKIM"]
    await _pdf_ve_html(
        client, db, so_id, "servis-bakim-formu",
        "SERVİS BAKIM FORMU", "CEIA HI-PE", "13- FAA Testleri", "Kapı tipi metal dedektör",
    )  # fmt: skip
