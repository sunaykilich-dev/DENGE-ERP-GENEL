"""Elektronik ürün modelleri migration'ı (fcw000000001, 2026-12-03 sahip listesi)."""

import importlib.util
from pathlib import Path

from app.models.servis_atolye import ATOLYE_MARKALARI
from app.services.normalize import tr_normkey

YOL = next((Path(__file__).parents[2] / "alembic" / "versions").glob("fcw000000001_*.py"))


def _modul():
    spec = importlib.util.spec_from_file_location(YOL.stem, YOL)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def test_liste_tam_ve_tekrarsiz():
    m = _modul()
    assert len(m.MODELLER["POWERGUARD"]) == 24
    assert len(m.MODELLER["DAHUA"]) == 14
    for marka, liste in m.MODELLER.items():
        anahtarlar = [tr_normkey(x) for x in liste]
        assert len(anahtarlar) == len(set(anahtarlar)), marka
        assert all(x == x.strip() and "  " not in x for x in liste), marka


def test_markalar_telsiz_degil_elektronikte_gorunur():
    """Seçici telsiz markalarını yalnız Telekom'da gösterir; bu markalar
    telsiz listesinde olsaydı Elektronik formunda hiç çıkmazdı."""
    telsiz = {tr_normkey(x) for x in ATOLYE_MARKALARI}
    assert not {tr_normkey(x) for x in _modul().MODELLER} & telsiz
