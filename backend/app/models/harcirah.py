"""Saha personeli yol harcırahı (2026-12-16 kullanıcı kararı).

Şef servis işini planlarken bir **görevlendirme** girer: hangi personel,
hangi ile, hangi tarihler arasında gidiyor, nasıl ulaşıyor. Hesap motoru
(`services/teknik_servis/harcirah.py`) tarihli tarifeden tahmini masrafı
çıkarır ve kişi satırlarına o günkü tutarlarla yazar; tarife sonradan
değişse kayıt değişmez ("yeniden hesapla" ile güncellenir).

- İl grubu: tarife il başına değil gruba göredir (Büyük iller / Diğer iller /
  Yurt dışı). Eşleşmesi olmayan il `varsayilan` gruba düşer.
- Kademe: personel kartındaki `users.harcirah_kademesi` (boş = Teknisyen).
- Tarife satırı değiştirilmez: kapatılır (valid_to) ve yenisi açılır.
  `KM` kalemi il grubu ve kademe taşımaz (şirket aracı km başı maliyeti).

Kararlar: `.yerel_notlar/HARCIRAH_KARARLAR_2026-12-16.md`.
"""

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import ActorMixin, PkMixin, TimestampMixin, VersionedMixin

KADEMELER = ("TEKNISYEN", "SEF", "MUHENDIS")
KADEME_ADLARI = {
    "TEKNISYEN": "Teknisyen",
    "SEF": "Şef",
    "MUHENDIS": "Mühendis / yönetici",
}
VARSAYILAN_KADEME = "TEKNISYEN"

TARIFE_KALEMLERI = ("GUNLUK", "KONAKLAMA", "KM")
TARIFE_KALEM_ADLARI = {
    "GUNLUK": "Günlük harcırah (kişi/gün)",
    "KONAKLAMA": "Konaklama (kişi/gece)",
    "KM": "Şirket aracı (km başı)",
}

GOREV_ULASIM_TURLERI = ("SIRKET_ARACI", "UCAK", "OTOBUS", "METRO", "YOK")

# Onay ve kapanış akışı (2026-12-21, kararlar 2. adım).
GOREV_DURUMLARI = (
    "TASLAK",
    "MUDUR_ONAYINDA",
    "FINANS_ONAYINDA",
    "ONAYLANDI",
    "MASRAF_FINANSTA",
    "KAPANDI",
)
GOREV_DURUM_ADLARI = {
    "TASLAK": "Taslak",
    "MUDUR_ONAYINDA": "Müdür onayında",
    "FINANS_ONAYINDA": "Finans onayında",
    "ONAYLANDI": "Onaylandı",
    "MASRAF_FINANSTA": "Masraf finansta",
    "KAPANDI": "Kapandı",
}
MASRAF_KALEMLERI = ("KONAKLAMA", "ULASIM", "YAKIT", "DIGER")
MASRAF_KALEM_ADLARI = {
    "KONAKLAMA": "Konaklama",
    "ULASIM": "Ulaşım (bilet, taksi)",
    "YAKIT": "Yakıt, otoyol, otopark",
    "DIGER": "Diğer",
}


def _in(sutun: str, degerler: tuple[str, ...]) -> str:
    return f"{sutun} IN (" + ", ".join(f"'{d}'" for d in degerler) + ")"


class HarcirahIlGrubu(Base, PkMixin, TimestampMixin):
    __tablename__ = "harcirah_il_gruplari"
    __table_args__ = (
        Index(
            "uq_harcirah_il_grubu_varsayilan",
            "varsayilan",
            unique=True,
            postgresql_where=text("varsayilan"),
        ),
    )

    kod: Mapped[str] = mapped_column(String(20), unique=True)
    ad: Mapped[str] = mapped_column(String(60))
    sira: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    # Eşleşmesi olmayan iller bu gruba düşer (tek satır; kısmi tekil indeks).
    varsayilan: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))


class HarcirahIlEslesmesi(Base):
    """İl → grup. İl, `ana_veri.il_dogrula`'nın kanonik yazımıdır; yurt dışı
    "Yurt dışı" anahtarıyla eşlenir (ülke fark etmez)."""

    __tablename__ = "harcirah_il_eslesmeleri"

    il: Mapped[str] = mapped_column(String(60), primary_key=True)
    grup_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("harcirah_il_gruplari.id", ondelete="CASCADE"), index=True
    )


class HarcirahTarifesi(Base, PkMixin, TimestampMixin, ActorMixin):
    __tablename__ = "harcirah_tarifeleri"
    __table_args__ = (
        CheckConstraint(_in("kalem", TARIFE_KALEMLERI), name="ck_harcirah_tarife_kalem"),
        CheckConstraint(
            "kademe IS NULL OR " + _in("kademe", KADEMELER), name="ck_harcirah_tarife_kademe"
        ),
        CheckConstraint("tutar >= 0", name="ck_harcirah_tarife_tutar"),
        CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from", name="ck_harcirah_tarife_aralik"
        ),
        # KM satırı grupsuz/kademesiz; ötekiler ikisini de taşır.
        CheckConstraint(
            "(kalem = 'KM' AND il_grubu_id IS NULL AND kademe IS NULL)"
            " OR (kalem <> 'KM' AND il_grubu_id IS NOT NULL AND kademe IS NOT NULL)",
            name="ck_harcirah_tarife_anahtar",
        ),
        Index("ix_harcirah_tarife_anahtar", "kalem", "il_grubu_id", "kademe", "valid_from"),
    )

    kalem: Mapped[str] = mapped_column(String(12))
    il_grubu_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("harcirah_il_gruplari.id", ondelete="RESTRICT")
    )
    kademe: Mapped[str | None] = mapped_column(String(12))
    tutar: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    valid_from: Mapped[date] = mapped_column(Date)
    valid_to: Mapped[date | None] = mapped_column(Date)
    gerekce: Mapped[str | None] = mapped_column(String(300))


class ServisGorevlendirme(Base, PkMixin, TimestampMixin, ActorMixin, VersionedMixin):
    """Servis işinin yol görevlendirmesi (iş başına bir kayıt)."""

    __tablename__ = "servis_gorevlendirmeleri"
    __table_args__ = (
        CheckConstraint("donus_tarihi >= gidis_tarihi", name="ck_gorev_tarih"),
        CheckConstraint(_in("ulasim_turu", GOREV_ULASIM_TURLERI), name="ck_gorev_ulasim"),
        CheckConstraint("arac_km IS NULL OR arac_km >= 0", name="ck_gorev_km"),
        CheckConstraint("bilet_tutari IS NULL OR bilet_tutari >= 0", name="ck_gorev_bilet"),
        CheckConstraint("diger_tutar IS NULL OR diger_tutar >= 0", name="ck_gorev_diger"),
        CheckConstraint(
            "diger_tutar IS NULL OR diger_tutar = 0 OR diger_notu IS NOT NULL",
            name="ck_gorev_diger_notu",
        ),
        CheckConstraint(_in("durum", GOREV_DURUMLARI), name="ck_gorev_durum"),
    )

    service_order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_orders.id", ondelete="CASCADE"), unique=True
    )
    il: Mapped[str] = mapped_column(String(60))
    lokasyon_metni: Mapped[str | None] = mapped_column(String(300))
    gidis_tarihi: Mapped[date] = mapped_column(Date)
    donus_tarihi: Mapped[date] = mapped_column(Date)
    ulasim_turu: Mapped[str] = mapped_column(String(14))
    arac_km: Mapped[int | None] = mapped_column(Integer)
    bilet_tutari: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    diger_tutar: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    diger_notu: Mapped[str | None] = mapped_column(String(300))
    notlar: Mapped[str | None] = mapped_column(Text)
    # Hesap sonucu (o günkü tarifeyle):
    il_grubu_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("harcirah_il_gruplari.id", ondelete="SET NULL")
    )
    km_birim: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    ulasim_toplam: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    toplam: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    hesaplandi_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Onay ve kapanış (2026-12-21):
    durum: Mapped[str] = mapped_column(
        String(16), default="TASLAK", server_default="TASLAK", index=True
    )
    onaya_gonderildi_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mudur_onaylayan_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    mudur_onay_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finans_onaylayan_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    finans_onay_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Son ret: gerekçe ve hangi adımda (Taslak'a ya da Onaylandı'ya dönüldü).
    red_gerekcesi: Mapped[str | None] = mapped_column(String(300))
    red_adimi: Mapped[str | None] = mapped_column(String(16))
    red_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    kapanisa_gonderildi_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    kapatan_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    kapandi_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ServisGorevlendirmeKisisi(Base, PkMixin):
    """Görevlendirmedeki kişinin hesap satırı (tutarlar o günkü tarifeden)."""

    __tablename__ = "servis_gorevlendirme_kisileri"
    __table_args__ = (
        CheckConstraint(_in("kademe", KADEMELER), name="ck_gorev_kisi_kademe"),
        UniqueConstraint("gorevlendirme_id", "user_id", name="uq_gorev_kisi"),
    )

    gorevlendirme_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("servis_gorevlendirmeleri.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    kademe: Mapped[str] = mapped_column(String(12))
    gun: Mapped[int] = mapped_column(Integer)
    gece: Mapped[int] = mapped_column(Integer)
    gunluk_birim: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    konaklama_birim: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    bilet: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    toplam: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    # Avans (finans onayından sonra; girildiğinde ödendi sayılır):
    avans_tutari: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    avans_odendi_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    avans_odeyen_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    # Gerçekleşen masraf: kişi gönderir, şef iade edebilir.
    masraf_gonderildi_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    iade_notu: Mapped[str | None] = mapped_column(String(300))
    # Şefin kapanışta düzelttiği gün sayısı (boş = planlanan `gun`).
    gercek_gun: Mapped[int | None] = mapped_column(Integer)
    # Kapanış ödemesi / mahsup (finans):
    odeme_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    odeme_yapan_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )


class HarcirahMasrafi(Base, PkMixin, TimestampMixin, ActorMixin):
    """Personelin yolculukta yaptığı fişli masraf (gündelik hariç; o sabittir)."""

    __tablename__ = "harcirah_masraflari"
    __table_args__ = (
        CheckConstraint(_in("kalem", MASRAF_KALEMLERI), name="ck_harcirah_masraf_kalem"),
        CheckConstraint("tutar > 0", name="ck_harcirah_masraf_tutar"),
        Index("ix_harcirah_masraf_gorev_kisi", "gorevlendirme_id", "user_id"),
    )

    gorevlendirme_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("servis_gorevlendirmeleri.id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="RESTRICT"), index=True
    )
    kalem: Mapped[str] = mapped_column(String(12))
    tarih: Mapped[date] = mapped_column(Date)
    tutar: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    aciklama: Mapped[str | None] = mapped_column(String(300))
    # Fiş (fotoğraf ya da PDF); yetim dosya temizliği `storage_path`'i kendiliğinden sayar.
    storage_path: Mapped[str] = mapped_column(String(200))
    mime_type: Mapped[str] = mapped_column(String(100))
    dosya_adi: Mapped[str] = mapped_column(String(255))
    boyut: Mapped[int] = mapped_column(Integer)
    red_gerekcesi: Mapped[str | None] = mapped_column(String(300))
    reddeden_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    reddedildi_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
