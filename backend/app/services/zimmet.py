"""Personel zimmeti (İK ekleri 2026-12-16; `.yerel_notlar/IK_EKLER_KARARLAR_2026-12-16.md`).

Kararlar: **Z1** serbest kalem, her şey (telefon, hat, bilgisayar, araç, alet,
ölçü aleti, KKD…); **Z2** teslim ERP'de personelin onayıyla — zimmet formu
"Bordro ve Belgeler" akışıyla ZIMMET türünde kişiye gider, kişi Belgelerim
ekranından onaylar ya da gerekçeyle itiraz eder (değişmez olay zinciri).

**Onay durumu saklanmaz**, belgeden okunur (`onay_durumu`): tek gerçek kaynak
olay zinciridir; iki yerde tutulsaydı biri diğerinden kopabilirdi.

**Kayıt formdan bağımsızdır.** Zimmet her durumda yazılır; form gönderilemezse
(kişinin ERP girişi kapalı, sunucuda PDF üretilemiyor) teslim "form
gönderilmedi" kalır ve `zimmet.yonet` sahibi sonra "Onaya gönder" der. Girişi
olmayan saha personeli için form yazdırılıp ıslak imzayla da alınabilir
(`form_html`).

**İade kalem kalemdir**; tarih ve durum (sağlam/hasarlı/kayıp) birlikte
yazılır, geri alınmaz (yanlış iade denetim izinden izlenir, kalem yeniden
verilir). İşten çıkış açık zimmeti UYARIR, engellemez (`acik_kalemler`).

Görünürlük: `zimmet.yonet` hepsini; yönetici doğrudan bağlılarını
(`users.yonetici_id`); herkes kendisininkini görür.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.models.device import Device
from app.models.ik_belge import IkBelge
from app.models.vehicle import Vehicle
from app.models.zimmet import IADE_DURUMLARI, Zimmet, ZimmetKategorisi, ZimmetTeslimi
from app.services import audit, ik_belge, pdf, storage
from app.services.teknik_servis.yerel_zaman import yerel_gun

log = logging.getLogger(__name__)

IZIN = "zimmet.yonet"
IADE_DURUM_ADLARI = {"SAGLAM": "Sağlam", "HASARLI": "Hasarlı", "KAYIP": "Kayıp"}
ONAY_DURUM_ADLARI = {
    "FORM_YOK": "Form gönderilmedi",
    "ONAY_BEKLIYOR": "Onay bekliyor",
    "ONAYLANDI": "Onaylandı",
    "ITIRAZ": "İtiraz etti",
}


class ZimmetHatasi(ValueError):
    def __init__(self, mesaj: str, kod: int = 400):
        super().__init__(mesaj)
        self.kod = kod


@dataclass(frozen=True)
class KalemGirdisi:
    kategori_kod: str
    tanim: str
    seri_no: str | None = None
    adet: int = 1
    deger: Decimal | None = None


# --- Yardımcılar ---------------------------------------------------------------------


def onay_durumu(belge: IkBelge | None) -> str:
    if belge is None or belge.durum == "GERI_ALINDI":
        return "FORM_YOK"
    if belge.durum in ("GONDERILDI", "GORULDU"):
        return "ONAY_BEKLIYOR"
    return belge.durum  # ONAYLANDI | ITIRAZ


async def kategoriler(db: AsyncSession, *, yalniz_aktif: bool = True) -> list[ZimmetKategorisi]:
    stmt = select(ZimmetKategorisi).order_by(ZimmetKategorisi.sira, ZimmetKategorisi.ad)
    if yalniz_aktif:
        stmt = stmt.where(ZimmetKategorisi.aktif.is_(True))
    return list((await db.scalars(stmt)).all())


async def _bagla(db: AsyncSession, kalem: Zimmet) -> None:
    """Seri no ERP'de kayıtlı bir cihazın IMEI/seri nosu ya da bir aracın
    plakasıysa bağı yazar (bilgi amaçlı; bulunamazsa serbest metin kalır)."""
    seri = (kalem.seri_no or "").strip()
    if not seri:
        return
    kalem.cihaz_id = await db.scalar(
        select(Device.id).where(or_(Device.imei == seri, Device.serial_no == seri)).limit(1)
    )
    if kalem.kategori_kod == "ARAC" or kalem.cihaz_id is None:
        anahtar = "".join(seri.split()).upper()
        kalem.arac_id = await db.scalar(
            select(Vehicle.id).where(Vehicle.plate_key == anahtar).limit(1)
        )


def gorebilir_mi(aktor: User, kisi: User) -> bool:
    return aktor.has(IZIN) or aktor.id == kisi.id or kisi.yonetici_id == aktor.id


# --- Zimmet ver ----------------------------------------------------------------------


async def ver(
    db: AsyncSession,
    *,
    kisi: User,
    teslim_tarihi: date,
    aciklama: str | None,
    kalemler: list[KalemGirdisi],
    aktor: User,
    istek: ik_belge.Istek,
) -> ZimmetTeslimi:
    if not (kisi.is_active and kisi.ayrilis_tarihi is None):
        raise ZimmetHatasi("İşten ayrılmış personele zimmet verilemez.")
    if not kalemler:
        raise ZimmetHatasi("En az bir kalem girin.")
    if teslim_tarihi > yerel_gun(istek.an):
        raise ZimmetHatasi("Teslim tarihi ileri bir gün olamaz.")
    gecerli = {k.kod for k in await kategoriler(db)}
    teslim = ZimmetTeslimi(
        user_id=kisi.id,
        teslim_tarihi=teslim_tarihi,
        aciklama=(aciklama or "").strip() or None,
        created_by=aktor.id,
        updated_by=aktor.id,
    )
    for g in kalemler:
        if g.kategori_kod not in gecerli:
            raise ZimmetHatasi(f"Bilinmeyen zimmet türü: {g.kategori_kod}")
        tanim = (g.tanim or "").strip()
        if len(tanim) < 2:
            raise ZimmetHatasi("Her kalemin tanımı olmalı (ör. 'iPhone 13, siyah').")
        if g.adet < 1:
            raise ZimmetHatasi("Adet en az 1 olmalı.")
        if g.deger is not None and g.deger < 0:
            raise ZimmetHatasi("Değer eksi olamaz.")
        kalem = Zimmet(
            user_id=kisi.id,
            kategori_kod=g.kategori_kod,
            tanim=tanim,
            seri_no=(g.seri_no or "").strip() or None,
            adet=g.adet,
            deger=g.deger,
            created_by=aktor.id,
            updated_by=aktor.id,
        )
        await _bagla(db, kalem)
        teslim.kalemler.append(kalem)
    db.add(teslim)
    await db.flush()
    await audit.log(
        db,
        "zimmet_teslimi",
        "ver",
        entity_id=teslim.id,
        new_value={
            "user_id": kisi.id,
            "kalemler": [
                {"tur": k.kategori_kod, "tanim": k.tanim, "seri_no": k.seri_no, "adet": k.adet}
                for k in teslim.kalemler
            ],
        },
        user_id=aktor.id,
        ip=istek.ip,
    )
    return teslim


# --- Zimmet formu --------------------------------------------------------------------


async def _form_baglami(db: AsyncSession, teslim: ZimmetTeslimi, kisi: User) -> dict[str, Any]:
    adlar = {k.kod: k.ad for k in await kategoriler(db, yalniz_aktif=False)}
    veren = await db.get(User, teslim.created_by) if teslim.created_by else None
    return {
        "teslim_no": f"ZMT-{teslim.id:06d}",
        "teslim_tarihi": teslim.teslim_tarihi.strftime("%d.%m.%Y"),
        "kisi": kisi.full_name,
        "sicil_no": kisi.sicil_no,
        "unvan": kisi.unvan,
        "veren": veren.full_name if veren else "—",
        "aciklama": teslim.aciklama,
        "kalemler": [
            {
                "tur": adlar.get(k.kategori_kod, k.kategori_kod),
                "tanim": k.tanim,
                "seri_no": k.seri_no or "",
                "adet": k.adet,
            }
            for k in teslim.kalemler
        ],
    }


async def form_html(db: AsyncSession, teslim: ZimmetTeslimi) -> str:
    kisi = await db.get(User, teslim.user_id)
    return pdf.html_uret("zimmet_formu.html", **await _form_baglami(db, teslim, kisi))


async def onaya_gonder(
    db: AsyncSession, teslim: ZimmetTeslimi, *, aktor: User, istek: ik_belge.Istek
) -> IkBelge:
    """Zimmet formunu PDF olarak üretir ve kişiye ZIMMET belgesi olarak gönderir.

    Bekleyen ya da yanıtlanmış bir form varsa yeniden gönderilmez (önce Belge
    Gönderimi ekranından geri alınır). Hata durumunda hiçbir şey yazılmaz;
    çağıran SAVEPOINT içinde çağırır.
    """
    if not aktor.has(IZIN):
        raise ZimmetHatasi("Bu işlem için zimmet yönetim yetkisi gerekir.", 403)
    if teslim.ik_belge_id is not None:
        eski = await db.get(IkBelge, teslim.ik_belge_id)
        if eski is not None and eski.durum != "GERI_ALINDI":
            raise ZimmetHatasi("Bu teslimin formu zaten gönderilmiş.", 409)
    kisi = await db.get(User, teslim.user_id)
    if not (kisi.is_active and kisi.giris_acik):
        raise ZimmetHatasi("Personelin ERP girişi kapalı; formu yazdırıp ıslak imzayla alın.", 409)
    try:
        icerik = await pdf.pdf_uret_async(
            "zimmet_formu.html", **await _form_baglami(db, teslim, kisi)
        )
    except pdf.PdfUretilemedi as exc:
        raise ZimmetHatasi(
            "Zimmet formu PDF'i bu sunucuda üretilemedi; kayıt yapıldı, formu sonra gönderin.",
            503,
        ) from exc
    kayit = storage.yaz(icerik, mime_type="application/pdf")
    try:
        g = await ik_belge.gonder(
            db,
            tur="ZIMMET",
            baslik=f"Zimmet formu ZMT-{teslim.id:06d} ({teslim.teslim_tarihi:%d.%m.%Y})",
            donem=None,
            aciklama="Teslim aldığınız demirbaşları kontrol edip onaylayın; eksik ya da "
            "hatalı kalem varsa gerekçe yazarak itiraz edin.",
            son_tarih=None,
            sablon_id=None,
            alicilar=[
                ik_belge.Alici(
                    user_id=kisi.id, dosya=kayit, dosya_adi=f"zimmet-ZMT-{teslim.id:06d}.pdf"
                )
            ],
            gonderen=aktor,
            istek=istek,
        )
    except ik_belge.IkBelgeHatasi as exc:
        raise ZimmetHatasi(str(exc), exc.durum) from exc
    belge = await db.scalar(select(IkBelge).where(IkBelge.gonderim_id == g.id))
    teslim.ik_belge_id = belge.id
    teslim.updated_by = aktor.id
    await db.flush()
    try:
        await ik_belge.bildir(db, [kisi], g=g, hatirlatma=False)
    except Exception as exc:  # noqa: BLE001 — bildirim zimmeti durdurmaz
        log.warning("Zimmet bildirimi gönderilemedi: %s", type(exc).__name__)
    return belge


# --- İade ------------------------------------------------------------------------


async def iade_al(
    db: AsyncSession,
    kalem: Zimmet,
    *,
    durum: str,
    tarih: date,
    notu: str | None,
    aktor: User,
    istek: ik_belge.Istek,
) -> Zimmet:
    if kalem.iade_tarihi is not None:
        raise ZimmetHatasi("Bu kalem zaten iade alınmış.", 409)
    if durum not in IADE_DURUMLARI:
        raise ZimmetHatasi(f"Geçersiz iade durumu: {durum}")
    teslim = await db.get(ZimmetTeslimi, kalem.teslim_id)
    if tarih < teslim.teslim_tarihi:
        raise ZimmetHatasi("İade tarihi teslim tarihinden önce olamaz.")
    if tarih > yerel_gun(istek.an):
        raise ZimmetHatasi("İade tarihi ileri bir gün olamaz.")
    notu = (notu or "").strip() or None
    if durum != "SAGLAM" and not notu:
        raise ZimmetHatasi("Hasarlı ya da kayıp iadede açıklama zorunlu.")
    kalem.iade_tarihi = tarih
    kalem.iade_durumu = durum
    kalem.iade_notu = notu
    kalem.iade_alan_id = aktor.id
    kalem.updated_by = aktor.id
    await audit.log_change(db, kalem, "zimmet.iade", user_id=aktor.id, ip=istek.ip)
    await db.flush()
    return kalem


# --- Listeler ------------------------------------------------------------------------


async def acik_kalemler(db: AsyncSession, user_id: int) -> list[Zimmet]:
    return list(
        (
            await db.scalars(
                select(Zimmet)
                .where(Zimmet.user_id == user_id, Zimmet.iade_tarihi.is_(None))
                .order_by(Zimmet.id)
            )
        ).all()
    )


async def liste(
    db: AsyncSession,
    aktor: User,
    *,
    kapsam: str = "benim",
    kisi_id: int | None = None,
    durum: str | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    """Kalem listesi. kapsam: benim | ekibim | tum (tum = `zimmet.yonet`).
    durum: ACIK | IADE (boş = hepsi)."""
    stmt = (
        select(Zimmet, ZimmetTeslimi, User, IkBelge)
        .join(ZimmetTeslimi, ZimmetTeslimi.id == Zimmet.teslim_id)
        .join(User, User.id == Zimmet.user_id)
        .outerjoin(IkBelge, IkBelge.id == ZimmetTeslimi.ik_belge_id)
        .order_by(User.full_name, ZimmetTeslimi.teslim_tarihi.desc(), Zimmet.id)
    )
    if kapsam == "tum":
        if not aktor.has(IZIN):
            raise ZimmetHatasi("Bütün zimmetleri görmek için yetkiniz yok.", 403)
    elif kapsam == "ekibim":
        stmt = stmt.where(User.yonetici_id == aktor.id)
    elif kapsam == "benim":
        stmt = stmt.where(Zimmet.user_id == aktor.id)
    else:
        raise ZimmetHatasi(f"Bilinmeyen kapsam: {kapsam}")
    if kisi_id is not None:
        stmt = stmt.where(Zimmet.user_id == kisi_id)
    if durum == "ACIK":
        stmt = stmt.where(Zimmet.iade_tarihi.is_(None))
    elif durum == "IADE":
        stmt = stmt.where(Zimmet.iade_tarihi.is_not(None))
    elif durum:
        raise ZimmetHatasi(f"Bilinmeyen durum: {durum}")
    if q and q.strip():
        desen = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Zimmet.tanim.ilike(desen), Zimmet.seri_no.ilike(desen), User.full_name.ilike(desen))
        )
    adlar = {k.kod: k.ad for k in await kategoriler(db, yalniz_aktif=False)}
    satirlar = (await db.execute(stmt)).all()
    iade_alanlar = {
        u.id: u.full_name
        for u in (
            await db.scalars(
                select(User).where(
                    User.id.in_({z.iade_alan_id for z, *_ in satirlar if z.iade_alan_id})
                )
            )
        ).all()
    }
    return [_satir(z, t, u, b, adlar, iade_alanlar) for z, t, u, b in satirlar]


def _satir(
    z: Zimmet,
    t: ZimmetTeslimi,
    u: User,
    b: IkBelge | None,
    adlar: dict[str, str],
    iade_alanlar: dict[int, str],
) -> dict[str, Any]:
    onay = onay_durumu(b)
    return {
        "id": z.id,
        "teslim_id": t.id,
        "teslim_no": f"ZMT-{t.id:06d}",
        "teslim_tarihi": t.teslim_tarihi.isoformat(),
        "kisi_id": u.id,
        "kisi": u.full_name,
        "kisi_calisiyor": bool(u.is_active) and u.ayrilis_tarihi is None,
        "kategori_kod": z.kategori_kod,
        "kategori": adlar.get(z.kategori_kod, z.kategori_kod),
        "tanim": z.tanim,
        "seri_no": z.seri_no,
        "adet": z.adet,
        "deger": str(z.deger) if z.deger is not None else None,
        "cihaz_id": z.cihaz_id,
        "arac_id": z.arac_id,
        "onay_durumu": onay,
        "onay_durumu_adi": ONAY_DURUM_ADLARI[onay],
        "itiraz_gerekcesi": b.itiraz_gerekcesi if b is not None and onay == "ITIRAZ" else None,
        "iade_tarihi": z.iade_tarihi.isoformat() if z.iade_tarihi else None,
        "iade_durumu": z.iade_durumu,
        "iade_durumu_adi": IADE_DURUM_ADLARI.get(z.iade_durumu or ""),
        "iade_notu": z.iade_notu,
        "iade_alan": iade_alanlar.get(z.iade_alan_id) if z.iade_alan_id else None,
    }
