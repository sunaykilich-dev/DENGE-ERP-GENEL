"""Teknik servis kayıt kapsamı: birim, kendi işleri, personel, katalog (TS-003).

Canlı `services/accounts.py: kapsam_musteri / kapsam_disinda_mi` kalıbının
teknik servis karşılığı. Canlı yardımcılar DEĞİŞMEZ; yeni kapsamlar
(`KENDI_BIRIMI`, `KENDI_ISLERI`) yalnız burada anlam kazanır, canlı ekranlarda
TUMU gibi davranır (plan §1.2).

**Tek tablo (plan §1.2) — bütün modüller buna uyar:**

- TUMU: servis işleri hepsi; diğer varlıklar ve personel hepsi.
- KENDI_BIRIMI: işler `birim ∈ user_units`; diğer varlıklar `birim ∈ user_units`
  (birimsiz kayıt, ör. ortak depo, görünür; birimsiz personel görünmez).
- KENDI_ISLERI: işler = aktif ataması veya aktif plan üyeliği olanlar; diğer
  varlıklar `birim ∈ user_units`.
- KENDI_MUSTERILERI: işler = kendi müşterisi ∧ (birim üyeliği ya da etkin şirket);
  diğer varlıklar `user_units` kesişimi (genelde boş → hiçbiri).

**Fail-closed (KD-04):** kapsamı TUMU olmayan kullanıcının birim üyeliği
yoksa liste boş, tek kayıt 404. Bilinmeyen kapsam dizesi = red. "Boş = hepsi"
yorumu, birimi girilmemiş yeni bir şefe bütün birimlerin işlerini açardı.

**KENDI_MUSTERILERI kararı (rol testi tur 2 ile güncellendi, KARARLAR
2026-11-04 §7.8):** satış temsilcisi (`servis.gor` artık rolde) yalnız kendi
müşterilerinin işlerini görür; birim sınırı birim üyeliği varsa o, yoksa etkin
şirketin birimleridir (şirket ayrımı sürer). Müşterisiz iş görünmez. Diğer
servis varlıkları (ekipman, sözleşme, personel) için birimsiz satışçı yine
hiçbir şey görmez (fail-closed).

**Sayı = sızıntı:** liste, KPI sayısı, uyarı sayısı, Excel ve arama AYNI
fonksiyonları kullanır. Tek kayıt yardımcıları liste süzgecinden türetilir ki
ikisi ayrışmasın (`is_erisimi_yok_mu` aynı sorguyu tek satıra uygular).

Yanıt kodları: URL'deki kayıt kapsam dışı → 404 ve yazma yok; gövdedeki
referans (iş, kişi) kapsam dışı → 404; gövdedeki katalog öğesi başka birimin
→ 403 (`katalog_birim_yasak_mi`).

**Şirket ayrımı (KARARLAR 2026-11-04 §1):** bütün kurallar etkin şirketin
birimleriyle KESİŞTİRİLİR (`_sirket_birimleri`). KENDI_BIRIMI/KENDI_ISLERI'de
`kullanici_birimleri` zaten kesişimdir; TUMU kapsamı da yalnız etkin şirketin
birimlerini görür (birimsiz ortak kayıt, ör. ortak depo, eskisi gibi görünür).
Kesişim boşsa fail-closed: liste boş, tek kayıt 404. Şirket kümesi
`services/sirketler.etkin_birimler`'den, MODÜL ÖZNİTELİĞİ olarak okunur (tek
nokta; test altyapısı varsayılan kullanıcılar için oradan süzgeçsiz çalıştırır).
"""

from sqlalchemy import ColumnElement, Select, and_, exists, false, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    KullaniciSirketi,
    ServiceOrder,
    ServiceOrderAssignment,
    ServicePlan,
    ServicePlanMember,
    User,
    UserUnit,
)
from app.models.rbac import BIRIM_KODLARI
from app.permissions import (
    SCOPE_ALL,
    SCOPE_OWN_CUSTOMERS,
    SCOPE_OWN_JOBS,
    SCOPE_OWN_UNITS,
    SCOPES,
    kiralama_havuzu,
)
from app.services import sirketler
from app.services.accounts import kendi_hesaplari


def _sirket_birimleri(user: User) -> frozenset[str] | None:
    """Etkin şirketin birimleri; None = şirket süzgeci yok."""
    return sirketler.etkin_birimler(user)


def kullanici_birimleri(user: User, *, havuz: bool = False) -> frozenset[str]:
    """Kullanıcının üyesi olduğu birimler (`user_units`) ∩ etkin şirketin birimleri.

    `havuz=True` (yalnız kiralama stoku): üyesi olduğu birimin kiralama
    havuzundaki kardeş birimler de eklenir (`permissions.kiralama_havuzu`).
    """
    birimler = frozenset(u.birim for u in user.birimler)
    if havuz:
        birimler = frozenset().union(*(kiralama_havuzu(b) for b in birimler))
    sirket = _sirket_birimleri(user)
    return birimler if sirket is None else birimler & sirket


def gorunur_birimler(user: User) -> list[str]:
    """Kullanıcının seçebileceği/görebileceği birim kodları (katalog sırası).

    TUMU: etkin şirketin bütün birimleri; diğer kapsamlar: kendi birimleri
    (kesişim). Form süzgeçleri ve "hangi birimler" listeleri bunu kullanır.
    """
    if _kapsam(user) == SCOPE_ALL:
        sirket = _sirket_birimleri(user)
        return [b for b in BIRIM_KODLARI if sirket is None or b in sirket]
    if _kapsam(user) is None:
        return []
    birimler = kullanici_birimleri(user)
    return [b for b in BIRIM_KODLARI if b in birimler]


def tum_kayitlar_mi(user: User) -> bool:
    """Kullanıcı HİÇBİR süzgeç olmadan bütün kayıtları mı görüyor?

    TUMU kapsamı artık şirketle sınırlıdır; bu yalnız şirket süzgeci olmayan
    (sahte/sistem) kullanıcıda True'dur. "TUMU ise genel sayıyı göster" türü
    kısayollar buna bakmalı, rol kapsamına değil.
    """
    return _kapsam(user) == SCOPE_ALL and _sirket_birimleri(user) is None


def _kapsam(user: User) -> str | None:
    """Rol kapsamı; katalog dışı dize None döner (→ red)."""
    kapsam = user.role.scope if user.role is not None else None
    return kapsam if kapsam in SCOPES else None


def _birim_kosulu(
    user: User, sutun, *, birimsiz_gorunur: bool, havuz: bool = False
) -> ColumnElement[bool]:
    """TUMU dışı kapsamlar için birim koşulu; birimsiz kullanıcıda daima yanlış."""
    birimler = kullanici_birimleri(user, havuz=havuz)
    if not birimler:
        return false()
    kosul = sutun.in_(sorted(birimler))
    return or_(sutun.is_(None), kosul) if birimsiz_gorunur else kosul


def _sirket_kosulu(user: User, sutun) -> ColumnElement[bool] | None:
    """TUMU kapsamı için şirket koşulu; None = süzgeç yok.

    Birimsiz kayıt (ortak) TUMU'ya her şirkette görünür — eski TUMU kuralı.
    """
    sirket = _sirket_birimleri(user)
    if sirket is None:
        return None
    if not sirket:
        return sutun.is_(None)
    return or_(sutun.is_(None), sutun.in_(sorted(sirket)))


# --- Birimli varlıklar (ekipman, sözleşme, kiralama, depo, teklif, eğitim) ------


def kapsam_birim(
    stmt: Select, user: User, sutun, *, birimsiz_gorunur: bool = True, havuz: bool = False
) -> Select:
    """Birim kolonu taşıyan servis varlıklarına liste süzgeci.

    `birimsiz_gorunur`: birimi NULL kayıt (ör. ortak depo) birimli kullanıcıya
    görünür mü. Birim kolonu NOT NULL ise etkisizdir. Birimsiz KULLANICI her
    durumda hiçbir şey görmez (fail-closed). TUMU: etkin şirketin birimleri.
    """
    kapsam = _kapsam(user)
    if kapsam == SCOPE_ALL:
        kosul = _sirket_kosulu(user, sutun)
        return stmt if kosul is None else stmt.where(kosul)
    if kapsam is None:
        return stmt.where(false())
    return stmt.where(_birim_kosulu(user, sutun, birimsiz_gorunur=birimsiz_gorunur, havuz=havuz))


def _sirket_disinda_mi(user: User, birim: str | None) -> bool:
    """TUMU için tek kayıt: birimli kayıt etkin şirketin dışında mı?"""
    sirket = _sirket_birimleri(user)
    if sirket is None or birim is None:
        return False
    return birim not in sirket


def birim_disinda_mi(
    user: User, birim: str | None, *, birimsiz_gorunur: bool = True, havuz: bool = False
) -> bool:
    """Tek kayıt için: bu birim kullanıcının kapsamı dışında mı? (→ 404)

    `kapsam_birim`'in tek kayıt karşılığı; aynı kuralı taşır.
    """
    kapsam = _kapsam(user)
    if kapsam == SCOPE_ALL:
        return _sirket_disinda_mi(user, birim)
    if kapsam is None:
        return True
    birimler = kullanici_birimleri(user, havuz=havuz)
    if not birimler:
        return True
    if birim is None:
        return not birimsiz_gorunur
    return birim not in birimler


def birim_degisimi_yasak_mi(user: User, eski: str | None, yeni: str | None) -> bool:
    """Kaydın birimi değiştiriliyorsa hedef birim de kullanıcının kapsamında mı?

    Kaydı başka birime taşıyıp kapsamı genişletmek (ya da başka birimin
    kaydını kendine çekmek) engellenir (`api/accounts.py` sahip değişimi
    emsali). True → çağıran 404 döner, hiçbir şey yazmaz.
    """
    if eski == yeni:
        return birim_disinda_mi(user, eski)
    return birim_disinda_mi(user, eski) or birim_disinda_mi(user, yeni, birimsiz_gorunur=False)


def katalog_birim_yasak_mi(user: User, birim: str | None, *, havuz: bool = False) -> bool:
    """Gövdedeki katalog öğesi (kurs, yetkinlik, arıza nedeni) başka birimin mi?

    True → 403 (kayıt bilinen bir katalog öğesidir; varlığını gizlemenin
    anlamı yok). Birimsiz (ortak) katalog öğesi herkese açıktır.
    """
    kapsam = _kapsam(user)
    if kapsam == SCOPE_ALL:
        return _sirket_disinda_mi(user, birim)
    if kapsam is None:
        return True
    if birim is None:
        return False
    return birim not in kullanici_birimleri(user, havuz=havuz)


# --- Servis işleri ve bağlıları (plan, zaman, onay, ek, atölye, teklif köprüsü) --


def _kendi_isleri(user: User):
    """Aktif ataması VEYA aktif plan üyeliği olan iş kimlikleri VEYA kişinin
    kendi açtığı BAĞLI iş (rol testi tur 2, 5_teknisyen B8: teknisyen kapanmış
    işten bağlı iş açınca hemen 404 alıyordu; tayin edilene kadar şefin
    kuyruğunda bekleyen işi açan kişi izleyebilir). Yalnız bağlı iş
    (`onceki_is_id` dolu): genel açılış kapsamı değişmez."""
    atanan = select(ServiceOrderAssignment.service_order_id).where(
        ServiceOrderAssignment.user_id == user.id,
        ServiceOrderAssignment.removed_at.is_(None),
    )
    planli = (
        select(ServicePlan.service_order_id)
        .join(ServicePlanMember, ServicePlanMember.plan_id == ServicePlan.id)
        .where(
            ServicePlanMember.user_id == user.id,
            ServicePlan.is_active.is_(True),
            ServicePlan.is_deleted.is_(False),
        )
    )
    acilan_bagli = select(ServiceOrder.id).where(
        ServiceOrder.created_by == user.id, ServiceOrder.onceki_is_id.is_not(None)
    )
    return atanan.union(planli, acilan_bagli)


def kapali_is_gizli_mi(user: User) -> bool:
    """Kapatılan işler bu kullanıcıdan gizli mi? (2026-12-25 sahip kararı)

    KAPATILDI işi saha takım lideri ve üstü görür (`servis.kapali_gor`).
    TAMAMLANDI (onay bekleyen) ve IPTAL işler etkilenmez. `servis.gor`
    taşımayan modül rollerinin (İK, kiralama deposu) kapsamı değişmez.
    """
    return user.has("servis.gor") and not user.has("servis.kapali_gor")


def _is_kosulu(user: User) -> ColumnElement[bool] | None:
    """`service_orders` satırına uygulanacak koşul; None = süzgeç yok."""
    kosul = _erisim_kosulu(user)
    if not kapali_is_gizli_mi(user):
        return kosul
    acik = ServiceOrder.status != "KAPATILDI"
    return acik if kosul is None else and_(kosul, acik)


def _erisim_kosulu(user: User) -> ColumnElement[bool] | None:
    """Rol kapsamı ve şirket koşulu (durumdan bağımsız); None = süzgeç yok."""
    kapsam = _kapsam(user)
    sirket = _sirket_birimleri(user)
    if kapsam == SCOPE_ALL:
        if sirket is None:
            return None
        return ServiceOrder.birim.in_(sorted(sirket)) if sirket else false()
    if kapsam == SCOPE_OWN_CUSTOMERS:
        return _kendi_musteri_kosulu(user, sirket)
    if kapsam is None or not kullanici_birimleri(user):
        return false()
    if kapsam == SCOPE_OWN_UNITS:
        return _birim_kosulu(user, ServiceOrder.birim, birimsiz_gorunur=False)
    if kapsam == SCOPE_OWN_JOBS:
        # Atandığı iş başka birimde olsa da görünür (birimler arası destek) —
        # ama yalnız etkin şirketin birimlerinde (başka şirketin işi o şirket
        # seçiliyken görünür).
        kendi = ServiceOrder.id.in_(_kendi_isleri(user))
        return kendi if sirket is None else and_(kendi, ServiceOrder.birim.in_(sorted(sirket)))
    return false()  # pragma: no cover - SCOPES dışı değer _kapsam'da elendi


def _kendi_musteri_kosulu(user: User, sirket: frozenset[str] | None) -> ColumnElement[bool]:
    """KENDI_MUSTERILERI (satış temsilcisi) iş koşulu — rol testi tur 2 (6_satis
    Y8/O12, KARARLAR 2026-11-04 §7.8).

    İş müşterisi kullanıcının portföyünde (`accounts.sales_rep_id`) olmalı;
    müşterisiz (göç) iş görünmez. Birim sınırı: kullanıcının birim üyeliği varsa
    o birimler, yoksa etkin şirketin birimleri (satış temsilcisinin servis
    birimi yoktur; eski "birim üyeliği şart" kuralı onu her işten kesiyordu).
    Şirket ayrımı her durumda sürer (birim üyeliği zaten şirkete kesişiktir).
    """
    musteri = ServiceOrder.customer_id.in_(kendi_hesaplari(user))
    birimler = kullanici_birimleri(user)
    if birimler:
        return and_(ServiceOrder.birim.in_(sorted(birimler)), musteri)
    if sirket is None:
        return musteri
    if not sirket:
        return false()
    return and_(ServiceOrder.birim.in_(sorted(sirket)), musteri)


def kapsam_isler(stmt: Select, user: User, so_id_sutunu, *, kapali_dahil: bool = False) -> Select:
    """Servis işine bağlı listelere (iş, plan, zaman, onay ...) kapsam süzgeci.

    `so_id_sutunu`: listedeki iş kimliği kolonu — `ServiceOrder.id` ya da bağlı
    tablonun `service_order_id`'si. Süzgeç alt sorgu ile uygulanır; böylece
    çağıranın JOIN yapısına dokunmaz ve sayım (`sayfala`) bozulmaz.

    `kapali_dahil=True` yalnız parça/stok kayıtları içindir: iş kapanınca depo
    hareketi ya da sökülen parça listeden düşerse stok izi kopar.
    """
    kosul = _erisim_kosulu(user) if kapali_dahil else _is_kosulu(user)
    if kosul is None:
        return stmt
    izinli = select(ServiceOrder.id).where(kosul)
    return stmt.where(so_id_sutunu.in_(izinli))


async def is_erisimi_yok_mu(
    db: AsyncSession, user: User, so: ServiceOrder, *, kapali_dahil: bool = False
) -> bool:
    """Tek iş için: kapsam dışı mı? (→ 404, yazma yok)

    Liste koşulunun AYNISI tek satıra uygulanır; iki ayrı kural yazılsaydı
    listede görünmeyen iş kimliğiyle açılabilirdi. `kapali_dahil` parça/stok
    uçları içindir (bkz. `kapsam_isler`): depocu kapanan işin iadesini alabilmeli.
    """
    kosul = _erisim_kosulu(user) if kapali_dahil else _is_kosulu(user)
    if kosul is None:
        return False
    bulunan = await db.scalar(select(ServiceOrder.id).where(ServiceOrder.id == so.id, kosul))
    return bulunan is None


# --- Personel --------------------------------------------------------------------


def sirket_personel_kosulu(user: User, user_id_sutunu) -> ColumnElement[bool] | None:
    """Personelin etkin şirkete göre koşulu; None = süzgeç yok.

    Etkin şirketin bir biriminde üyeliği olan kişi VEYA hiç birimi olmayan ve
    etkin şirketin ÜYESİ olan kişi (`kullanici_sirketleri`). Birimsiz kişi
    eskisi gibi yalnız TUMU'ya görünür; ama artık yalnız üyesi olduğu şirkette
    (rol testi S3/B19): yalnız MOBİLİTE üyesi depo kullanıcısı TELEKOM'un
    personel listesinde görünmez. ADMIN üyelik satırı taşıdığı şirketlerde
    görünür (seed/göç bütün şirketleri yazar).
    """
    sirket = _sirket_birimleri(user)
    if sirket is None:
        return None
    aktif = sirketler.aktif_sirket(user)
    birimsiz = not_(exists().where(UserUnit.user_id == user_id_sutunu))
    if aktif is None:
        return false()
    birimsiz_uye = and_(
        birimsiz,
        exists().where(
            KullaniciSirketi.user_id == user_id_sutunu, KullaniciSirketi.sirket_kod == aktif
        ),
    )
    if not sirket:
        return birimsiz_uye
    return or_(
        exists().where(UserUnit.user_id == user_id_sutunu, UserUnit.birim.in_(sorted(sirket))),
        birimsiz_uye,
    )


def _personel_kosulu(user: User, user_id_sutunu) -> ColumnElement[bool] | None:
    kapsam = _kapsam(user)
    if kapsam == SCOPE_ALL:
        return sirket_personel_kosulu(user, user_id_sutunu)
    birimler = kullanici_birimleri(user)
    if kapsam is None or not birimler:
        return false()
    return exists().where(
        UserUnit.user_id == user_id_sutunu,
        UserUnit.birim.in_(sorted(birimler)),
    )


def kapsam_personel(stmt: Select, user: User, user_id_sutunu) -> Select:
    """Personel listesine kapsam süzgeci: ortak birimi olan kişiler.

    Birimsiz personel yalnız TUMU kapsamına görünür (tablo). Ek birimler
    dikkate alınır: Mobilite + Araç Takip üyesi kişi iki birimin şefine de
    görünür.
    """
    kosul = _personel_kosulu(user, user_id_sutunu)
    return stmt if kosul is None else stmt.where(kosul)


async def personel_disinda_mi(db: AsyncSession, user: User, user_id: int) -> bool:
    """Tek kişi için: kapsam dışı mı? (→ 404). Liste koşulunun aynısı."""
    kosul = _personel_kosulu(user, User.id)
    if kosul is None:
        return False
    bulunan = await db.scalar(select(User.id).where(User.id == user_id, kosul))
    return bulunan is None
