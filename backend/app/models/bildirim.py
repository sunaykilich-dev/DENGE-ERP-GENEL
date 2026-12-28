"""Mesai ve araç kuralı bildirimleri (2026-12-28 Genel Müdür talimatı, fdw000000001).

- `whatsapp_bildirimleri`: giden kutusu. `anahtar` tekildir: görev tekrar koşsa
  da aynı uyarı ikinci kez gitmez. Telefon ve metin gönderim anındaki hâliyle durur.
- `resmi_tatiller`: dinî bayram, idari izin (sabit millî bayramlar kodda).
- `mesai_muafiyetleri`: geç kalma takibine girmeyen personel.
- `savunma_surecleri`: kişi + ay başına tek süreç. Yazıların metni gönderildiği
  hâliyle donar; şablon sonradan değişse de eski yazı değişmez.
- `arac_kullanim_kayitlari`: araç takip sisteminden gelen ham veri; kısa
  saklanır (`arac_veri_saklama_gun`), hiçbir ekranda listelenmez.
- `arac_ihlalleri`: araç + kural + gün başına tek satır.
- `arac_cikis_bildirimleri`: önceden haber verilmiş şehir dışı / uzun yol.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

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
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import ActorMixin, PkMixin, TimestampMixin, VersionedMixin

BILDIRIM_DURUMLARI = (
    "BEKLIYOR",
    "GONDERILIYOR",
    "GONDERILDI",
    "HATA",
    "DENEME",
    "NUMARA_YOK",
    "SURESI_GECTI",
)
SAVUNMA_DURUMLARI = (
    "BEKLIYOR",
    "VERILDI",
    "IMTINA",
    "GM_ONAYINDA",
    "FESIH_ONAYLANDI",
    "KAPATILDI",
)
IHLAL_TURLERI = ("MESAI_SONRASI", "GECE", "HAFTA_SONU", "SEHIR_DISI", "GUNLUK_KM")


def _in(kolon: str, degerler: tuple[str, ...]) -> str:
    return f"{kolon} IN ({', '.join(repr(d) for d in degerler)})"


class WhatsappBildirimi(Base, PkMixin, TimestampMixin):
    __tablename__ = "whatsapp_bildirimleri"
    __table_args__ = (
        CheckConstraint(_in("durum", BILDIRIM_DURUMLARI), name="ck_wabildirim_durum"),
        UniqueConstraint("anahtar", name="uq_wabildirim_anahtar"),
        Index("ix_wabildirim_durum", "durum", "id"),
        Index("ix_wabildirim_kisi", "user_id", "id"),
    )

    # MESAI | SAVUNMA | ARAC | TEST — hangi ekranda görüneceğini belirler.
    modul: Mapped[str] = mapped_column(String(10))
    sablon: Mapped[str] = mapped_column(String(40))
    anahtar: Mapped[str] = mapped_column(String(120))
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    telefon: Mapped[str | None] = mapped_column(String(15))
    parametreler: Mapped[list[Any]] = mapped_column(JSONB)
    metin: Mapped[str] = mapped_column(Text)
    durum: Mapped[str] = mapped_column(String(12))
    olusturma_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Bu andan sonra gönderilmez (sabahki uyarının akşam gitmesi anlamsız).
    son_gecerlilik_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deneme: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    sonraki_deneme_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gonderildi_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    saglayici_no: Mapped[str | None] = mapped_column(String(200))
    hata: Mapped[str | None] = mapped_column(String(300))


class ResmiTatil(Base, PkMixin, TimestampMixin, ActorMixin):
    __tablename__ = "resmi_tatiller"
    __table_args__ = (UniqueConstraint("gun", name="uq_resmi_tatil_gun"),)

    gun: Mapped[date] = mapped_column(Date)
    ad: Mapped[str] = mapped_column(String(80))


class MesaiMuafiyeti(Base, PkMixin, TimestampMixin, ActorMixin):
    __tablename__ = "mesai_muafiyetleri"
    __table_args__ = (UniqueConstraint("user_id", name="uq_mesai_muafiyet_kisi"),)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    neden: Mapped[str] = mapped_column(String(200))


class SavunmaSureci(Base, PkMixin, TimestampMixin, ActorMixin, VersionedMixin):
    __tablename__ = "savunma_surecleri"
    __table_args__ = (
        CheckConstraint(_in("durum", SAVUNMA_DURUMLARI), name="ck_savunma_durum"),
        CheckConstraint("donem ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="ck_savunma_donem"),
        CheckConstraint("durum <> 'VERILDI' OR savunma_metni IS NOT NULL", name="ck_savunma_metin"),
        # Resmî tebliğ (imza karşılığı) yazılmadan fesih kararı olamaz.
        CheckConstraint(
            "durum NOT IN ('GM_ONAYINDA', 'FESIH_ONAYLANDI') OR teblig_tarihi IS NOT NULL",
            name="ck_savunma_teblig",
        ),
        UniqueConstraint("user_id", "donem", name="uq_savunma_kisi_donem"),
        Index("ix_savunma_durum", "durum"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    donem: Mapped[str] = mapped_column(String(7))
    gec_gunler: Mapped[list[Any]] = mapped_column(JSONB)
    durum: Mapped[str] = mapped_column(
        String(16), server_default=text("'BEKLIYOR'"), default="BEKLIYOR"
    )
    talep_metni: Mapped[str] = mapped_column(Text)
    gonderildi_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sure_gun: Mapped[int] = mapped_column(Integer)
    son_tarih: Mapped[date] = mapped_column(Date)
    goruldu_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    savunma_metni: Mapped[str | None] = mapped_column(Text)
    savunma_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    savunmayi_giren_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    imtina_metni: Mapped[str | None] = mapped_column(Text)
    imtina_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    teblig_tarihi: Mapped[date | None] = mapped_column(Date)
    ik_notu: Mapped[str | None] = mapped_column(Text)
    gm_karar_veren_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    gm_karar_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gm_notu: Mapped[str | None] = mapped_column(Text)


class AracKullanimKaydi(Base, PkMixin):
    __tablename__ = "arac_kullanim_kayitlari"
    __table_args__ = (
        CheckConstraint("(enlem IS NULL) = (boylam IS NULL)", name="ck_arackul_koordinat"),
        UniqueConstraint("service_vehicle_id", "an", name="uq_arackul_arac_an"),
        Index("ix_arackul_an", "an"),
    )

    service_vehicle_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_vehicles.id", ondelete="CASCADE")
    )
    an: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kontak: Mapped[bool | None] = mapped_column(Boolean)
    hiz: Mapped[int | None] = mapped_column(Integer)
    enlem: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    boylam: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    km_sayaci: Mapped[Decimal | None] = mapped_column(Numeric(10, 1))
    il: Mapped[str | None] = mapped_column(String(60))


class AracIhlali(Base, PkMixin, TimestampMixin):
    __tablename__ = "arac_ihlalleri"
    __table_args__ = (
        CheckConstraint(_in("tur", IHLAL_TURLERI), name="ck_aracihlal_tur"),
        UniqueConstraint("service_vehicle_id", "tur", "gun", name="uq_aracihlal_gun"),
        Index("ix_aracihlal_gun", "gun"),
        Index("ix_aracihlal_kisi", "user_id", "gun"),
    )

    service_vehicle_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_vehicles.id", ondelete="CASCADE")
    )
    # İhlal anında araç kimin üzerineydi (sonradan devredilse de değişmez).
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    tur: Mapped[str] = mapped_column(String(15))
    gun: Mapped[date] = mapped_column(Date)
    an: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ayrinti: Mapped[str] = mapped_column(String(200))


class AracCikisBildirimi(Base, PkMixin, TimestampMixin, ActorMixin):
    __tablename__ = "arac_cikis_bildirimleri"
    __table_args__ = (
        CheckConstraint("bitis >= baslangic", name="ck_araccikis_tarih"),
        Index("ix_araccikis_arac", "service_vehicle_id", "baslangic"),
    )

    service_vehicle_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_vehicles.id", ondelete="CASCADE")
    )
    baslangic: Mapped[date] = mapped_column(Date)
    bitis: Mapped[date] = mapped_column(Date)
    yer: Mapped[str] = mapped_column(String(120))
    neden: Mapped[str] = mapped_column(String(300))
