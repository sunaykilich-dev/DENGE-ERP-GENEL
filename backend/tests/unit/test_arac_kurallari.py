"""Araç kuralları ve WhatsApp metni — veritabanısız sınır testleri."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.models import AracKullanimKaydi
from app.services import arac_takip as svc
from app.services import settings as ayar
from app.services import whatsapp

AYAR = {k: v for k, v in ayar.DEFAULTS.items() if k.startswith("arac_")}


def _an(gun: int, saat: int, dakika: int = 0) -> datetime:
    """Ocak 2027, Türkiye saati (UTC+3). 11 Ocak pazartesi."""
    return datetime(2027, 1, gun, saat, dakika, tzinfo=UTC) - timedelta(hours=3)


@pytest.mark.parametrize(
    "an,beklenen",
    [
        (_an(11, 18, 59), None),
        (_an(11, 19, 0), ("MESAI_SONRASI", date(2027, 1, 11))),
        (_an(11, 22, 59), ("MESAI_SONRASI", date(2027, 1, 11))),
        (_an(11, 23, 0), ("GECE", date(2027, 1, 11))),
        # Gece yarısından sonrası önceki güne yazılır: tek gece, tek ihlal.
        (_an(12, 2, 0), ("GECE", date(2027, 1, 11))),
        (_an(12, 5, 59), ("GECE", date(2027, 1, 11))),
        (_an(12, 6, 0), None),
        (_an(16, 12, 59), None),
        (_an(16, 13, 0), ("HAFTA_SONU", date(2027, 1, 16))),
        (_an(17, 10, 0), ("HAFTA_SONU", date(2027, 1, 17))),
        (_an(17, 23, 30), ("GECE", date(2027, 1, 17))),
    ],
)
def test_saat_kurali(an, beklenen):
    assert svc.saat_kurali(an, AYAR) == beklenen


def test_kullanimda():
    assert svc.kullanimda(True, 0)
    assert not svc.kullanimda(False, 40)  # kontak kapalı: çekici ya da GPS hatası
    assert svc.kullanimda(None, 30)
    assert not svc.kullanimda(None, 3) and not svc.kullanimda(None, None)


def _k(dk: int, *, km=None, konum=None, il=None) -> AracKullanimKaydi:
    return AracKullanimKaydi(
        an=_an(11, 9) + timedelta(minutes=dk),
        km_sayaci=None if km is None else Decimal(str(km)),
        enlem=konum[0] if konum else None,
        boylam=konum[1] if konum else None,
        il=il,
    )


def test_gunluk_km_sayactan():
    assert svc.gunluk_km([_k(0, km=1000), _k(30, km=1020), _k(60, km=1051)]) == 51
    # Cihaz değişimi/sıfırlanması ve imkânsız sıçrama km'ye eklenmez.
    assert svc.gunluk_km([_k(0, km=1000), _k(10, km=5), _k(20, km=10)]) == 5
    assert svc.gunluk_km([_k(0, km=1000), _k(1, km=9000), _k(2, km=9001)]) == 1


def test_gunluk_km_gpsten():
    # 0,1 enlem ≈ 11,1 km.
    yol = [_k(0, konum=(41.0, 29.0)), _k(15, konum=(41.1, 29.0)), _k(30, konum=(41.2, 29.0))]
    assert svc.gunluk_km(yol) == pytest.approx(22.2, abs=0.2)
    # Park halinde GPS oynaması toplanmaz.
    assert svc.gunluk_km([_k(i, konum=(41.0 + (i % 2) * 0.0002, 29.0)) for i in range(60)]) == 0
    # Tek hatalı nokta yolu şişirmez.
    sicrama = [_k(0, konum=(41.0, 29.0)), _k(1, konum=(39.0, 32.0)), _k(15, konum=(41.1, 29.0))]
    assert svc.gunluk_km(sicrama) == pytest.approx(11.1, abs=0.2)


def test_sehir_disi():
    ankara = _k(0, konum=(39.92, 32.85))
    assert svc.sehir_disi(ankara, AYAR) is None  # ayar girilmeden kural çalışmaz
    merkezli = AYAR | {"arac_merkez_enlem": 41.0, "arac_merkez_boylam": 29.0}
    assert "km uzakta" in svc.sehir_disi(ankara, merkezli)
    assert svc.sehir_disi(_k(0, konum=(41.1, 29.1)), merkezli) is None
    iller = AYAR | {"arac_izinli_iller": ["İstanbul"]}
    assert svc.sehir_disi(_k(0, il="İSTANBUL"), iller) is None
    assert svc.sehir_disi(_k(0, il="Kocaeli"), iller) == "Kocaeli ilinde"


def test_telefon():
    assert whatsapp.telefon_e164("05321234567") == "905321234567"
    assert whatsapp.telefon_e164(None) is None
    assert whatsapp.telefon_e164("5321234567") is None


def test_sablonlar_meta_kurallarina_uyar():
    """Meta: ad küçük harf/rakam/alt çizgi; metin alanla başlayamaz, bitemez."""
    import re

    for ad, s in whatsapp.SABLONLAR.items():
        assert re.fullmatch(r"[a-z0-9_]+", ad)
        numaralar = [int(n) for n in re.findall(r"\{\{(\d+)\}\}", s.metin)]
        assert numaralar == list(range(1, len(numaralar) + 1)), ad
        assert not s.metin.startswith("{{") and not re.search(r"\}\}\W*$", s.metin), ad
        assert whatsapp.metin_uret(ad, ["x"] * s.alan_sayisi).count("{{") == 0


def test_saat_ve_metin_ayarlari_sinirli():
    with pytest.raises(ayar.AyarHatasi):
        ayar.ayar_dogrula("whatsapp_api_surumu", "../v24.0")
    with pytest.raises(ayar.AyarHatasi):
        ayar.ayar_dogrula("whatsapp_telefon_kimligi", "12/../9")
    with pytest.raises(ayar.AyarHatasi):
        ayar.ayar_dogrula("savunma_talep_metni", "kısa")
    assert ayar.ayar_dogrula("arac_bildirim_yonetici_idleri", [3, 3, 5]) == [3, 5]
