"""Alt stok görünürlüğü — tek kural (KARARLAR 2026-12-11 K4, K5).

Alt stok = depo satırı (`warehouses`): lokasyon × şirket (deponun biriminden)
× amaç. Bir kullanıcının görebildiği alt stoklar TEK ifadede toplanır:

- **Satış / Demo** (genel stok defteri): `cihaz.gor` + şirket süzgeci
  (`sirket_kapsami.depo_kosulu`: birimsiz ortak depo + etkin şirketin birimleri).
- **Kiralık / İkinci el** (kiralık envanter): `kiralama.gor` + birim kapsamı
  (kiralama havuzu dahil) + bariyer kuralı (K5).
- **Servis parça** (yedek parça defteri): `parca.gor` + `parca.depo_kosulu`
  (birim depoları + kendi araç deposu).

Görünürlük şirket bazlıdır, istisna yoktur (K4): Telekom'daki Haberleşme şefi
bariyer stoğunu ancak Elektronik şirketine üye olup onu seçince görür.

**Bariyer kuralı (K5):** bariyer kiralık stoğunu (birim BARIYER) şef ve üstü
ile kiralama ekibi görür. Yetki karşılığı: kapsamı TÜMÜ olan rol ya da
kiralamada yalnız görmenin ötesinde bir yetki (`kiralama.yaz/envanter/asama/
kapanis_onay`). Yalnız `kiralama.gor` taşıyan birim rolü (ATÖLYE) görmez.
Modüller kendi koşullarını bu dosyadan alır; liste, tek kayıt ve depo seçici
aynı ifadeyi kullanır (sayı = sızıntı).
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, and_, false, or_, select, true
from sqlalchemy.orm import aliased

from app.models import User, Warehouse
from app.permissions import SCOPE_ALL

BARIYER_BIRIMI = "BARIYER"
# Kiralamada "görmenin ötesi": kiralama ekibi ve şefler bunlardan birini taşır.
BARIYER_YETKILERI = ("kiralama.yaz", "kiralama.envanter", "kiralama.asama", "kiralama.kapanis_onay")

SATIS_AMACLARI = ("SATIS", "DEMO")
KIRALIK_AMACLARI = ("KIRALIK", "IKINCI_EL")


def bariyer_gorur_mu(user: User) -> bool:
    if user.role is not None and user.role.scope == SCOPE_ALL:
        return True
    return any(user.has(i) for i in BARIYER_YETKILERI)


def bariyer_kosulu(user: User, birim_sutunu) -> ColumnElement[bool] | None:
    """Bariyer stoğunu göremeyen kullanıcı için birim süzgeci; görebilene None."""
    if bariyer_gorur_mu(user):
        return None
    return birim_sutunu.is_distinct_from(BARIYER_BIRIMI)


def _satis_kosulu(user: User) -> ColumnElement[bool]:
    from app.services import sirket_kapsami

    if not user.has("cihaz.gor"):
        return false()
    kosul = sirket_kapsami.depo_kosulu(user)
    return and_(Warehouse.amac.in_(SATIS_AMACLARI), true() if kosul is None else kosul)


def _kiralik_kosulu(user: User) -> ColumnElement[bool]:
    from app.services.teknik_servis.kapsam import kapsam_birim

    if not user.has("kiralama.gor"):
        return false()
    # Birim kapsamı select üzerinden kurulu; iç sorgu takma adla (dış Warehouse'a
    # kendiliğinden bağlanmasın).
    w = aliased(Warehouse)
    ic = kapsam_birim(select(w.id), user, w.birim, birimsiz_gorunur=True, havuz=True)
    kosullar = [Warehouse.amac.in_(KIRALIK_AMACLARI), Warehouse.id.in_(ic)]
    if (b := bariyer_kosulu(user, Warehouse.birim)) is not None:
        kosullar.append(b)
    return and_(*kosullar)


def _servis_kosulu(user: User) -> ColumnElement[bool]:
    from app.services.teknik_servis import parca

    if not user.has("parca.gor"):
        return false()
    return and_(Warehouse.amac == "SERVIS_PARCA", parca.depo_kosulu(user))


def alt_stok_kosulu(user: User) -> ColumnElement[bool]:
    """Kullanıcının görebildiği alt stoklar (pasifler dahil) — tek ifade."""
    return or_(_satis_kosulu(user), _kiralik_kosulu(user), _servis_kosulu(user))


def gorunur_mu_sorgusu(user: User, depo_id: int):
    return select(Warehouse.id).where(Warehouse.id == depo_id, alt_stok_kosulu(user))
