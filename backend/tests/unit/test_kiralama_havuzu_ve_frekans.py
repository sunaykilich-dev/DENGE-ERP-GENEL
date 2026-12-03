"""Kiralama stok havuzu ve Frekans Ayarlama iş türü (2026-12-02 sahip kararları) — DB'siz.

- Haberleşme + POC (TELEKOM) ve Set Bariyer + Güvenlik (ELEKTRONİK) kiralama
  kataloğunu, envanterini ve depolarını ortak kullanır; havuz yalnız
  `havuz=True` çağrılarında devrededir (servis işleri birime göre kalır).
- FREKANS_AYARLAMA yalnız Telekom birimlerinde açılır.
"""

from app.models import Role, User, UserUnit
from app.models.teknik_servis import SERVIS_TURLERI
from app.permissions import kiralama_havuzu
from app.services.teknik_servis import is_emirleri, kapsam, onay


def _kisi(*birimler: str, scope: str = "KENDI_BIRIMI") -> User:
    return User(
        full_name="X",
        username="x",
        password_hash="-",
        role=Role(code="OZEL", name="OZEL", scope=scope, permissions=[]),
        is_active=True,
        giris_acik=True,
        birimler=[UserUnit(birim=b, is_primary=i == 0) for i, b in enumerate(birimler)],
        izin_istisnalari=[],
    )


def test_havuzlar_sirket_ici_iki_birim():
    assert kiralama_havuzu("POC") == {"POC", "HABERLESME"}
    assert kiralama_havuzu("HABERLESME") == {"POC", "HABERLESME"}
    assert kiralama_havuzu("BARIYER") == {"BARIYER", "GUVENLIK"}
    assert kiralama_havuzu("GUVENLIK") == {"BARIYER", "GUVENLIK"}
    assert kiralama_havuzu("MOBILITE") == {"MOBILITE"}
    assert kiralama_havuzu(None) == frozenset()


def test_poc_uyesi_haberlesme_kiralik_stokunu_gorur_ama_servis_kapsami_degismez():
    poc = _kisi("POC")
    assert kapsam.kullanici_birimleri(poc, havuz=True) == {"POC", "HABERLESME"}
    assert not kapsam.katalog_birim_yasak_mi(poc, "HABERLESME", havuz=True)
    assert not kapsam.birim_disinda_mi(poc, "HABERLESME", birimsiz_gorunur=False, havuz=True)
    # Havuz şirket sınırını aşmaz.
    assert kapsam.katalog_birim_yasak_mi(poc, "BARIYER", havuz=True)
    assert kapsam.katalog_birim_yasak_mi(poc, "GUVENLIK", havuz=True)
    # Havuzsuz çağrı (servis işleri vb.) eskisi gibi birime bağlı.
    assert kapsam.katalog_birim_yasak_mi(poc, "HABERLESME")
    assert kapsam.birim_disinda_mi(poc, "HABERLESME", birimsiz_gorunur=False)


def test_bariyer_uyesi_guvenlik_kiralik_stokunu_gorur():
    bariyer = _kisi("BARIYER")
    assert kapsam.kullanici_birimleri(bariyer, havuz=True) == {"BARIYER", "GUVENLIK"}
    assert not kapsam.katalog_birim_yasak_mi(bariyer, "GUVENLIK", havuz=True)
    assert kapsam.katalog_birim_yasak_mi(bariyer, "POC", havuz=True)


def test_frekans_ayarlama_yalniz_telekom_birimlerinde():
    assert "FREKANS_AYARLAMA" in SERVIS_TURLERI
    kural = is_emirleri.TUR_KURALLARI["FREKANS_AYARLAMA"]
    assert kural.birim_kisiti == {"HABERLESME", "POC"}
    assert kural.kategori == "GUNLUK_SERVIS"
    assert not kural.yalniz_sistem
    assert is_emirleri.TUR_ADLARI["FREKANS_AYARLAMA"] == "Frekans Ayarlama"
    assert "FREKANS_AYARLAMA" in onay.SERVIS_TURU_ADLARI
