"""Telsiz frekans programlama kaydı (2026-12-15 kullanıcı kararı).

Frekans Ayarlama işinin laboratuvar kaydı: satıştan gelen cihazların
programlanması. 1 iş = 1 kayıt (`service_order_id` tekil); aynı müşterinin
toplu cihazları TEK işte toplanır (seriler işin cihaz satırlarındadır).
Programlayan personel işin tayinidir; codeplug dosyası işin ekidir
(`attachments.kind='KONFIGURASYON'`).

Sipariş ERP'deki satış siparişinden seçilir (`siparis_id`); ERP'de olmayan
sipariş numarası elle yazılır (`siparis_no`).

**Maliyet** (`birim_maliyet_usd`, telsiz başı iç maliyet) yalnız
`maliyet.gor` sahibine döner ve yalnız `maliyet.yaz` / `maliyet.gor` sahibi
yazar; servis işi çıktısında bu anahtar başkasına hiç görünmez (TS-216).
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import ActorMixin, PkMixin, TimestampMixin, VersionedMixin

PROGRAMLAMA_TURLERI = (
    "YENI",
    "YENIDEN",
    "FREKANS_DEGISIKLIGI",
    "ARIZA_SONRASI",
)
PROGRAMLAMA_TURU_ADLARI = {
    "YENI": "Yeni programlama",
    "YENIDEN": "Yeniden programlama",
    "FREKANS_DEGISIKLIGI": "Frekans değişikliği",
    "ARIZA_SONRASI": "Arıza sonrası programlama",
}


class ServiceProgramlama(Base, PkMixin, TimestampMixin, ActorMixin, VersionedMixin):
    __tablename__ = "service_programlama"
    __table_args__ = (
        CheckConstraint(
            "programlama_turu IN (" + ", ".join(f"'{t}'" for t in PROGRAMLAMA_TURLERI) + ")",
            name="ck_programlama_turu",
        ),
        CheckConstraint(
            "birim_maliyet_usd IS NULL OR birim_maliyet_usd >= 0", name="ck_programlama_maliyet"
        ),
    )

    service_order_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("service_orders.id", ondelete="CASCADE"), unique=True
    )
    siparis_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("orders.id", ondelete="SET NULL")
    )
    siparis_no: Mapped[str | None] = mapped_column(String(40))
    irsaliye_no: Mapped[str | None] = mapped_column(String(40))
    satis_temsilcisi_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="SET NULL")
    )
    cikis_tarihi: Mapped[date | None] = mapped_column(Date)
    teslim_alan: Mapped[str | None] = mapped_column(String(120))
    programlama_turu: Mapped[str] = mapped_column(String(30))
    programlama_tarihi: Mapped[date | None] = mapped_column(Date)
    birim_maliyet_usd: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    notlar: Mapped[str | None] = mapped_column(Text)
