"""Teklif PDF'inde her tutarın yanında para birimi işareti (2026-12-22 bildirimi).

`tl()` yalnız sayıyı biçimler; şablon işareti basmıyordu. Ekrandaki önizleme
işareti kendisi eklediği için eksik yalnız PDF'te görünüyordu ve USD/EUR
teklifin hangi para biriminde olduğu belgeden anlaşılmıyordu.
"""

import re
from pathlib import Path

import pytest

from app.services.pdf import PARA_ISARETI, para_isareti

SABLON = Path(__file__).parents[2] / "app" / "templates" / "teklif.html"


def test_isaretler_ve_taninmayan_kod():
    assert [para_isareti(k) for k in ("TRY", "USD", "EUR", "GBP")] == ["₺", "$", "€", "£"]
    assert para_isareti(None) == "₺"
    assert para_isareti("chf") == "CHF"


@pytest.mark.parametrize(
    "ifade",
    [
        "k.unit_price",
        "k.line_total",
        "toplam.ara",
        "toplam.iskonto",
        "toplam.kdv",
        "toplam.genel",
        "d.matrah",
        "d.kdv",
    ],
)
def test_sablonda_her_tutarin_yaninda_isaret_var(ifade):
    metin = SABLON.read_text(encoding="utf-8")
    basimlar = re.findall(r"\{\{ " + re.escape(ifade) + r" \}\}(.{0,20})", metin)
    assert basimlar and all(s.startswith("&nbsp;{{ para }}") for s in basimlar)


def test_isaretlerin_glifi_gomulu_fontta_var():
    """İşaret fontta yoksa yedek fonta düşer (ya da kutu basılır)."""
    TTFont = pytest.importorskip("fontTools.ttLib").TTFont
    pytest.importorskip("brotli")
    fontlar = SABLON.parents[1] / "static_assets" / "fonts"
    var = set()
    for f in fontlar.glob("archivo-*.woff2"):
        var |= set(TTFont(f).getBestCmap())
    assert all(ord(i) in var for i in PARA_ISARETI.values())
