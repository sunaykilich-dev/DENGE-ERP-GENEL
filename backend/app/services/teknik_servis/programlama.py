"""Telsiz frekans programlama kaydı (2026-12-15 kullanıcı kararı).

Model ve kurallar: `app/models/servis_programlama.py`. Kayıt yalnız Frekans
Ayarlama işinde olur. Maliyet (`birim_maliyet_usd`) `maliyet.gor` olmayan
kullanıcıdan gelirse SESSİZCE yok sayılır ve çıktıya anahtar olarak hiç
girmez (atölye tutarıyla aynı ilke, TS-092/TS-216).
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Order, OrderLine, Product, ServiceOrder, User
from app.models.servis_programlama import (
    PROGRAMLAMA_TURLERI,
    PROGRAMLAMA_TURU_ADLARI,
    ServiceProgramlama,
)
from app.services.teknik_servis.is_emirleri import IsEmriHatasi, ServisGirdiHatasi

PROGRAMLAMA_TURU = "FREKANS_AYARLAMA"
ALANLAR = (
    "siparis_id",
    "siparis_no",
    "irsaliye_no",
    "satis_temsilcisi_id",
    "cikis_tarihi",
    "teslim_alan",
    "programlama_turu",
    "programlama_tarihi",
    "birim_maliyet_usd",
    "notlar",
)
MALIYET_IZNI = "maliyet.gor"
EXCEL_SERI_UST = 1000


def _bos(v: Any) -> Any:
    if isinstance(v, str):
        v = v.strip()
        return v or None
    return v


async def kayit(db: AsyncSession, so_id: int) -> ServiceProgramlama | None:
    return await db.scalar(
        select(ServiceProgramlama).where(ServiceProgramlama.service_order_id == so_id)
    )


async def yaz(
    db: AsyncSession, so: ServiceOrder, girdi: dict[str, Any], *, user: User
) -> ServiceProgramlama:
    """Kaydı açar ya da yalnız verilen alanları günceller."""
    if so.tur != PROGRAMLAMA_TURU:
        raise IsEmriHatasi("Programlama kaydı yalnız Frekans Ayarlama işinde tutulur")
    veri = {k: _bos(v) for k, v in girdi.items() if k in ALANLAR}
    if "birim_maliyet_usd" in veri and not user.has(MALIYET_IZNI):
        del veri["birim_maliyet_usd"]
    if veri.get("birim_maliyet_usd") is not None:
        try:
            tutar = Decimal(str(veri["birim_maliyet_usd"])).quantize(Decimal("0.01"))
        except InvalidOperation as exc:
            raise ServisGirdiHatasi("Telsiz başı maliyet sayı olmalı") from exc
        if tutar < 0:
            raise ServisGirdiHatasi("Telsiz başı maliyet eksi olamaz")
        veri["birim_maliyet_usd"] = tutar
    if "programlama_turu" in veri and veri["programlama_turu"] not in PROGRAMLAMA_TURLERI:
        raise ServisGirdiHatasi(f"Bilinmeyen programlama türü: {veri['programlama_turu']}")
    if veri.get("siparis_id") is not None:
        siparis = await db.get(Order, veri["siparis_id"])
        if siparis is None or siparis.is_deleted:
            raise ServisGirdiHatasi("Sipariş bulunamadı")
        if siparis.customer_id != so.customer_id:
            raise ServisGirdiHatasi("Sipariş bu işin müşterisine ait değil")
        veri.setdefault("siparis_no", None)
    if veri.get("satis_temsilcisi_id") is not None:
        temsilci = await db.get(User, veri["satis_temsilcisi_id"])
        if temsilci is None:
            raise ServisGirdiHatasi("Satış temsilcisi bulunamadı")

    mevcut = await kayit(db, so.id)
    if mevcut is None:
        mevcut = ServiceProgramlama(
            service_order_id=so.id,
            programlama_turu=veri.pop("programlama_turu", None) or "YENI",
            created_by=user.id,
        )
        db.add(mevcut)
    for k, v in veri.items():
        setattr(mevcut, k, v)
    mevcut.updated_by = user.id
    await db.flush()
    return mevcut


async def cikti(
    db: AsyncSession, so: ServiceOrder, user: User, cihaz_adedi: int
) -> dict[str, Any] | None:
    k = await kayit(db, so.id)
    if k is None:
        return None
    siparis = await db.get(Order, k.siparis_id) if k.siparis_id else None
    temsilci = await db.get(User, k.satis_temsilcisi_id) if k.satis_temsilcisi_id else None
    out: dict[str, Any] = {
        "version": k.version,
        "siparis": {"id": siparis.id, "no": siparis.order_no} if siparis else None,
        "siparis_no": siparis.order_no if siparis else k.siparis_no,
        "irsaliye_no": k.irsaliye_no,
        "satis_temsilcisi": {"id": temsilci.id, "ad": temsilci.full_name} if temsilci else None,
        "cikis_tarihi": k.cikis_tarihi,
        "teslim_alan": k.teslim_alan,
        "programlama_turu": k.programlama_turu,
        "programlama_turu_ad": PROGRAMLAMA_TURU_ADLARI.get(k.programlama_turu, k.programlama_turu),
        "programlama_tarihi": k.programlama_tarihi,
        "notlar": k.notlar,
        "cihaz_adedi": cihaz_adedi,
    }
    if user.has(MALIYET_IZNI):
        out["programlama_maliyeti_usd"] = k.birim_maliyet_usd
        out["programlama_maliyet_toplam_usd"] = (
            k.birim_maliyet_usd * cihaz_adedi if k.birim_maliyet_usd is not None else None
        )
    return out


async def siparis_ara(
    db: AsyncSession, *, musteri_id: int | None, q: str | None, limit: int = 20
) -> list[dict[str, Any]]:
    """Programlama formu için satış siparişi seçimi: no, müşteri, temsilci ve
    ürün kalemleri (marka/model/adet; cihaz satırlarını doldurmak için)."""
    stmt = (
        select(Order, Account.title)
        .join(Account, Account.id == Order.customer_id)
        .where(Order.is_deleted.is_(False), Order.status != "IPTAL")
        .order_by(Order.order_date.desc(), Order.id.desc())
        .limit(limit)
    )
    if musteri_id is not None:
        stmt = stmt.where(Order.customer_id == musteri_id)
    if q:
        desen = f"%{q.strip()}%"
        stmt = stmt.where(or_(Order.order_no.ilike(desen), Account.title.ilike(desen)))
    satirlar = (await db.execute(stmt)).all()
    if not satirlar:
        return []
    ids = [o.id for o, _ in satirlar]
    kalemler: dict[int, list[dict[str, Any]]] = {}
    for line, urun in (
        await db.execute(
            select(OrderLine, Product)
            .outerjoin(Product, Product.id == OrderLine.product_id)
            .where(OrderLine.order_id.in_(ids), OrderLine.item_type == "URUN")
            .order_by(OrderLine.order_id, OrderLine.sort_order, OrderLine.id)
        )
    ).all():
        kalemler.setdefault(line.order_id, []).append(
            {
                "aciklama": line.description,
                "marka": urun.brand if urun else None,
                "model": urun.model if urun else None,
                "adet": int(line.qty),
            }
        )
    sahipler = {
        u.id: u.full_name
        for u in (
            await db.scalars(
                select(User).where(User.id.in_({o.owner_id for o, _ in satirlar if o.owner_id}))
            )
        ).all()
    }
    return [
        {
            "id": o.id,
            "no": o.order_no,
            "tarih": o.order_date,
            "musteri": {"id": o.customer_id, "title": baslik},
            "temsilci": {"id": o.owner_id, "ad": sahipler.get(o.owner_id)} if o.owner_id else None,
            "kalemler": kalemler.get(o.id, []),
        }
        for o, baslik in satirlar
    ]


SATIS_ROLLERI = ("SATIS", "SATIS_MUDURU", "SATIS_DESTEK")


async def temsilciler(db: AsyncSession) -> list[dict[str, Any]]:
    """Satış temsilcisi seçimi: satış rollerindeki etkin kullanıcılar."""
    from app.models import Role

    satirlar = (
        await db.execute(
            select(User.id, User.full_name)
            .join(Role, Role.id == User.role_id)
            .where(User.is_active.is_(True), Role.code.in_(SATIS_ROLLERI))
            .order_by(User.full_name)
        )
    ).all()
    return [{"id": i, "ad": ad} for i, ad in satirlar]


def excel_serileri(icerik: bytes) -> list[str]:
    """Excel'in ilk sayfasının ilk sütunundaki seriler (başlık satırı ve boşlar
    atlanır, tekrarlar teke iner, sıra korunur)."""
    from openpyxl import load_workbook

    try:
        kitap = load_workbook(BytesIO(icerik), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 — bozuk/yanlış dosya kullanıcıya söylenir
        raise ServisGirdiHatasi("Excel dosyası okunamadı (.xlsx bekleniyor)") from exc
    sayfa = kitap.worksheets[0]
    seriler: list[str] = []
    gorulen: set[str] = set()
    for deger, *_ in sayfa.iter_rows(min_col=1, max_col=1, values_only=True):
        if deger is None:
            continue
        metin = (
            str(int(deger)) if isinstance(deger, float) and deger.is_integer() else str(deger)
        ).strip()
        if not metin or metin.casefold() in {"seri", "seri no", "seri no / imei", "imei", "serial"}:
            continue
        if metin not in gorulen:
            gorulen.add(metin)
            seriler.append(metin)
        if len(seriler) > EXCEL_SERI_UST:
            raise ServisGirdiHatasi(f"Excel'de en çok {EXCEL_SERI_UST} seri olabilir")
    kitap.close()
    return seriler


__all__ = ["ALANLAR", "cikti", "excel_serileri", "kayit", "siparis_ara", "temsilciler", "yaz"]
