"""Personel zimmeti (İK ekleri 2026-12-16, Z1/Z2; migration fdp000000001).

Bir **teslim** = kişiye bir seferde verilenler = bir zimmet formu. Form
"Bordro ve Belgeler" akışıyla ZIMMET türünde kişiye gider (`ik_belge_id`);
onay durumu SAKLANMAZ, belgeden okunur (tek gerçek kaynak: olay zinciri).
Her **kalem** ayrı iade edilir; iade tarihi ve durumu birlikte yazılır.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.mixins import ActorMixin, PkMixin, TimestampMixin, VersionedMixin

IADE_DURUMLARI = ("SAGLAM", "HASARLI", "KAYIP")


def _in(kolon: str, degerler: tuple[str, ...]) -> str:
    return f"{kolon} IN ({', '.join(repr(d) for d in degerler)})"


class ZimmetKategorisi(Base):
    __tablename__ = "zimmet_kategorileri"

    kod: Mapped[str] = mapped_column(String(20), primary_key=True)
    ad: Mapped[str] = mapped_column(String(80))
    sira: Mapped[int] = mapped_column(Integer, server_default=text("50"), default=50)
    aktif: Mapped[bool] = mapped_column(Boolean, server_default=text("true"), default=True)


class ZimmetTeslimi(Base, PkMixin, TimestampMixin, ActorMixin, VersionedMixin):
    __tablename__ = "zimmet_teslimleri"
    __table_args__ = (Index("ix_zimmet_teslim_kisi", "user_id"),)

    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    teslim_tarihi: Mapped[date] = mapped_column(Date)
    aciklama: Mapped[str | None] = mapped_column(Text)
    ik_belge_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("ik_belgeler.id", ondelete="SET NULL")
    )

    kalemler: Mapped[list["Zimmet"]] = relationship(
        back_populates="teslim", lazy="selectin", order_by="Zimmet.id", cascade="all, delete-orphan"
    )


class Zimmet(Base, PkMixin, TimestampMixin, ActorMixin, VersionedMixin):
    __tablename__ = "zimmetler"
    __table_args__ = (
        CheckConstraint("adet >= 1", name="ck_zimmet_adet"),
        CheckConstraint("deger IS NULL OR deger >= 0", name="ck_zimmet_deger"),
        CheckConstraint(
            "iade_durumu IS NULL OR " + _in("iade_durumu", IADE_DURUMLARI),
            name="ck_zimmet_iade_durumu",
        ),
        CheckConstraint(
            "(iade_tarihi IS NULL) = (iade_durumu IS NULL)", name="ck_zimmet_iade_birlikte"
        ),
        Index("ix_zimmet_kisi_acik", "user_id", "iade_tarihi"),
        Index("ix_zimmet_teslim", "teslim_id"),
    )

    teslim_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("zimmet_teslimleri.id", ondelete="CASCADE")
    )
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id", ondelete="RESTRICT"))
    kategori_kod: Mapped[str] = mapped_column(
        String(20), ForeignKey("zimmet_kategorileri.kod", ondelete="RESTRICT")
    )
    tanim: Mapped[str] = mapped_column(String(200))
    seri_no: Mapped[str | None] = mapped_column(String(100))
    adet: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    deger: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    # Seri no / plaka ERP'de kayıtlıysa servis otomatik bağlar (bilgi amaçlı).
    cihaz_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("devices.id", ondelete="SET NULL")
    )
    arac_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("vehicles.id", ondelete="SET NULL")
    )
    iade_tarihi: Mapped[date | None] = mapped_column(Date)
    iade_alan_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    iade_durumu: Mapped[str | None] = mapped_column(String(10))
    iade_notu: Mapped[str | None] = mapped_column(Text)

    teslim: Mapped[ZimmetTeslimi] = relationship(back_populates="kalemler")
