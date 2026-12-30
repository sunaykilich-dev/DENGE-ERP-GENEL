"""PDKS aşama 1 (migration fdq000000001; kararlar PDKS_KARARLAR_2026-12-16.md).

Her basış (`PdksKaydi`) değişmez bir satırdır; düzeltme ayrı satırla gelir
(aşama 2), eskisi `iptal_edildi` olur. Gün özeti saklanmaz, hesaplanır.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import ActorMixin, PkMixin, TimestampMixin

YONLER = ("GIRIS", "CIKIS", "BILINMIYOR")
KAYNAKLAR = ("CIHAZ", "QR", "DUGME", "DUZELTME")
AG_ETIKETLERI = ("OFIS", "DIS", "BILINMIYOR")
YER_ETIKETLERI = ("SIRKET", "DIS", "BILINMIYOR")


def _in(kolon: str, degerler: tuple[str, ...]) -> str:
    return f"{kolon} IN ({', '.join(repr(d) for d in degerler)})"


class PdksKapisi(Base, PkMixin, TimestampMixin, ActorMixin):
    __tablename__ = "pdks_kapilari"
    __table_args__ = (
        UniqueConstraint("qr_ozeti", name="uq_pdks_kapi_qr_ozeti"),
        UniqueConstraint("qr_kodu", name="uq_pdks_kapi_qr_kodu"),
        CheckConstraint(
            "(enlem IS NULL) = (boylam IS NULL)"
            " AND (enlem IS NULL OR (enlem BETWEEN -90 AND 90 AND boylam BETWEEN -180 AND 180))",
            name="ck_pdks_kapi_koordinat",
        ),
        CheckConstraint("yaricap_m BETWEEN 50 AND 2000", name="ck_pdks_kapi_yaricap"),
    )

    ad: Mapped[str] = mapped_column(String(80))
    qr_ozeti: Mapped[str] = mapped_column(String(64))
    # ERP'nin ürettiği QR'da kapı kodu (yeniden yazdırmak için düz); dışarıdan
    # tanıtılan QR'da boş. Bkz. fdr000000001.
    qr_kodu: Mapped[str | None] = mapped_column(String(40))
    aktif: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)
    # Kapının yeri (fdy000000001): QR basışında telefonun uzaklığı buna ölçülür.
    enlem: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    boylam: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    yaricap_m: Mapped[int] = mapped_column(Integer, server_default=text("150"), default=150)


class PdksKaydi(Base, PkMixin, TimestampMixin, ActorMixin):
    __tablename__ = "pdks_kayitlari"
    __table_args__ = (
        CheckConstraint(_in("yon", YONLER), name="ck_pdks_kayit_yon"),
        CheckConstraint(_in("kaynak", KAYNAKLAR), name="ck_pdks_kayit_kaynak"),
        CheckConstraint(_in("ag_etiketi", AG_ETIKETLERI), name="ck_pdks_kayit_ag"),
        CheckConstraint(
            f"yer_etiketi IS NULL OR {_in('yer_etiketi', YER_ETIKETLERI)}", name="ck_pdks_kayit_yer"
        ),
        CheckConstraint(
            "konum_durumu IS NULL OR konum_durumu IN ('ALINDI', 'ALINAMADI')",
            name="ck_pdks_kayit_konum",
        ),
        CheckConstraint(
            "(enlem IS NULL) = (boylam IS NULL) AND (enlem IS NULL OR konum_durumu = 'ALINDI')",
            name="ck_pdks_kayit_koordinat",
        ),
        UniqueConstraint("cihaz_kayit_anahtari", name="uq_pdks_cihaz_kayit"),
        Index("ix_pdks_kayit_kisi_an", "user_id", "an"),
    )

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    yon: Mapped[str] = mapped_column(String(10))
    an: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    kaynak: Mapped[str] = mapped_column(String(10))
    cihaz_kayit_anahtari: Mapped[str | None] = mapped_column(String(200))
    ag_etiketi: Mapped[str] = mapped_column(String(10))
    ip: Mapped[str | None] = mapped_column(String(45))
    kapi_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("pdks_kapilari.id", ondelete="SET NULL")
    )
    konum_durumu: Mapped[str | None] = mapped_column(String(10))
    enlem: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    boylam: Mapped[Decimal | None] = mapped_column(Numeric(9, 6))
    dogruluk_m: Mapped[int | None] = mapped_column(Integer)
    # Yalnız QR kaydında: şirket içi/dışı, kapıya uzaklıktan (ağdan değil).
    yer_etiketi: Mapped[str | None] = mapped_column(String(10))
    uzaklik_m: Mapped[int | None] = mapped_column(Integer)
    iptal_edildi: Mapped[bool] = mapped_column(Boolean, server_default=text("false"), default=False)


class PdksAydinlatmaOkumasi(Base, PkMixin):
    __tablename__ = "pdks_aydinlatma_okumalari"
    __table_args__ = (UniqueConstraint("user_id", "metin_surumu", name="uq_pdks_aydinlatma"),)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="CASCADE"))
    metin_surumu: Mapped[str] = mapped_column(String(20))
    okundu_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(String(45))
