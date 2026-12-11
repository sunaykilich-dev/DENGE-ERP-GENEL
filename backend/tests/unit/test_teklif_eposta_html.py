"""Teklif e-postası HTML'i: yeşil onay / kırmızı red düğmesi (2026-12-11)."""

from datetime import date

from app.services.quotes import teklif_eposta_html


def test_dugmeler_secimi_hazirlar_ve_metin_kacislanir() -> None:
    h = teklif_eposta_html(
        musteri="A&B <Ltd>",
        no="TKF2026-00001",
        mesaj="Merhaba",
        gecerlilik=date(2026, 12, 31),
        toplam="1000.00 TRY",
        link="https://ornek.test/teklif/abc",
    )
    assert 'href="https://ornek.test/teklif/abc?karar=onay"' in h
    assert 'href="https://ornek.test/teklif/abc?karar=red"' in h
    assert "#2e7d32" in h and "#c62828" in h
    assert "A&amp;B &lt;Ltd&gt;" in h and "<Ltd>" not in h
    assert "31.12.2026" in h
