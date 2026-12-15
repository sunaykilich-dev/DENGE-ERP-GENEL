"""Kiralık P.O.C. betiğinin gömülü verisi (app/migration/kiralik_poc.py)."""

from app.migration.kiralik_poc import GRUPLAR, ISLEMLER


def test_her_cihaz_tek_grupta_ve_islem_tanimli() -> None:
    seriler = [s for g in GRUPLAR for s, _ in g["cihazlar"]]
    assert len(seriler) == len(set(seriler)) == 236
    assert {g["islem"] for g in GRUPLAR} <= set(ISLEMLER)


def test_kiralama_ve_satis_gruplarinin_carisi_var() -> None:
    for g in GRUPLAR:
        if g["islem"] in ("KIRALAMA", "SATIS"):
            assert g["cari"], g["ad"]
        if g["islem"] == "KIRALAMA":
            assert g["baslangic"], g["ad"]
