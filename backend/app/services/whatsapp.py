"""WhatsApp giden kutusu (Meta WhatsApp Cloud API) — 2026-12-28.

- Şirketin başlattığı mesaj yalnız Meta'nın onayladığı ŞABLONLA gider. Şablon
  metinleri `SABLONLAR`dadır; Meta'ya aynı ad ve aynı metinle açılmalıdır.
- `whatsapp_acik` kapalıyken mesaj DENEME olarak kaydedilir ve hiçbir yere
  gitmez; açılınca eski denemeler sonradan GÖNDERİLMEZ.
- **En çok bir kez:** satır önce GONDERILIYOR yapılıp commit edilir, sonra
  yollanır. Yanıt belirsizse (zaman aşımı, süreç ölmesi) yeniden denenmez;
  aynı uyarının iki kez gitmesi, bir kez gitmemesinden kötüdür.
- Numara `users.is_cep` (iş cebi). Kişisel cep (özlük) kullanılmaz.
- Erişim anahtarı ve telefon numarası log'a yazılmaz.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import Clock
from app.models import User, WhatsappBildirimi
from app.services import settings as ayar_svc

logger = logging.getLogger("denge.whatsapp")

DIL = "tr"
SAKLAMA_GUN = 365
TUR_SINIRI = 50
AZAMI_DENEME = 4
_BEKLEME = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15))

DURUM_ADLARI = {
    "BEKLIYOR": "Sırada",
    "GONDERILIYOR": "Gönderiliyor",
    "GONDERILDI": "Gönderildi",
    "HATA": "Gönderilemedi",
    "DENEME": "Deneme (gönderilmedi)",
    "NUMARA_YOK": "İş cebi kayıtlı değil",
    "SURESI_GECTI": "Süresi geçti",
}


@dataclass(frozen=True)
class Sablon:
    baslik: str
    metin: str

    @property
    def alan_sayisi(self) -> int:
        return len(set(re.findall(r"\{\{\d+\}\}", self.metin)))


SABLONLAR: dict[str, Sablon] = {
    "denge_mesai_giris_yok": Sablon(
        "Giriş yok (1. ve 2. bildirim)",
        "Merhaba {{1}}, mesai saat {{2}} itibarıyla başladı; {{3}} itibarıyla giriş kaydınız "
        "görünmüyor. İşe başladıysanız lütfen giriş kaydınızı yapın, gecikecekseniz "
        "yöneticinize bilgi verin.",
    ),
    "denge_mesai_gec_giris": Sablon(
        "Geç giriş",
        "Merhaba {{1}}, bugünkü girişiniz {{2}} olarak kaydedildi; mesai başlangıcı {{3}}. "
        "Mesai başlangıç saatine uymanızı rica ederiz.",
    ),
    "denge_savunma_talebi": Sablon(
        "Savunma talebi",
        "Sayın {{1}}, {{2}} dönemindeki {{3}} günlük geç kalmanız hakkında sizden yazılı savunma "
        "isteniyor. Son gün {{4}}. Yazıyı ERP'de Mesai Bildirimleri ekranından okuyup "
        "yanıtlayabilirsiniz: {{5}} adresi.",
    ),
    "denge_savunma_imtina": Sablon(
        "Savunma verilmedi (imtina)",
        "Sayın {{1}}, {{2}} dönemi için istenen savunmanız {{3}} tarihine kadar ulaşmadı. "
        "Savunma vermekten imtina ettiğiniz kabul edildi. Yazıyı ERP'de Mesai Bildirimleri "
        "ekranında görebilirsiniz.",
    ),
    "denge_arac_kullanici": Sablon(
        "Araç kuralı — kullanıcıya",
        "Merhaba {{1}}, üzerinize kayıtlı {{2}} plakalı araç için kural dışı kullanım kaydedildi: "
        "{{3}}. Bilginiz dışındaysa lütfen hemen yöneticinize haber verin.",
    ),
    "denge_arac_yonetici": Sablon(
        "Araç kuralı — yöneticiye",
        "Merhaba {{1}}, {{2}} plakalı araçta kural dışı kullanım kaydedildi: {{3}}. "
        "Aracın kullanıcısı {{4}} olarak kayıtlı.",
    ),
    "denge_arac_cikis": Sablon(
        "Şehir dışı / uzun yol bildirimi — yöneticiye",
        "Merhaba {{1}}, {{2}} tarafından {{3}} plakalı araç için şehir dışı ya da uzun yol "
        "bildirimi yapıldı. Yer: {{4}}, tarih: {{5}}. Bilginize sunarız.",
    ),
    "denge_deneme": Sablon(
        "Bağlantı denemesi",
        "Merhaba {{1}}, bu mesaj Denge ERP WhatsApp bağlantısını denemek için gönderildi.",
    ),
}


def telefon_e164(is_cep: str | None) -> str | None:
    """`05XXXXXXXXX` → `905XXXXXXXXX` (Meta '+' istemez)."""
    return f"9{is_cep}" if is_cep and re.fullmatch(r"05\d{9}", is_cep) else None


def _tek_satir(deger: Any) -> str:
    # Meta alan içinde satır başı, sekme ve ardışık boşluk kabul etmez.
    return re.sub(r"\s+", " ", str(deger)).strip()[:300] or "-"


def metin_uret(sablon: str, parametreler: Sequence[str]) -> str:
    metin = SABLONLAR[sablon].metin
    for i, p in enumerate(parametreler, start=1):
        metin = metin.replace(f"{{{{{i}}}}}", p)
    return metin


async def ekle(
    db: AsyncSession,
    kisi: User,
    *,
    modul: str,
    sablon: str,
    parametreler: Sequence[Any],
    anahtar: str,
    an: datetime,
    gecerlilik: timedelta | None = None,
) -> bool:
    """Mesajı kutuya koyar. Aynı `anahtar` varsa hiçbir şey yapmaz (False)."""
    alanlar = [_tek_satir(p) for p in parametreler]
    if len(alanlar) != SABLONLAR[sablon].alan_sayisi:
        raise ValueError(f"{sablon}: alan sayısı uyuşmuyor")
    telefon = telefon_e164(kisi.is_cep)
    if telefon is None:
        durum = "NUMARA_YOK"
    else:
        durum = "BEKLIYOR" if await ayar_svc.get(db, "whatsapp_acik") else "DENEME"
    eklenen = await db.scalar(
        insert(WhatsappBildirimi)
        .values(
            modul=modul,
            sablon=sablon,
            anahtar=anahtar,
            user_id=kisi.id,
            telefon=telefon,
            parametreler=alanlar,
            metin=metin_uret(sablon, alanlar),
            durum=durum,
            olusturma_at=an,
            son_gecerlilik_at=an + gecerlilik if gecerlilik else None,
        )
        .on_conflict_do_nothing(constraint="uq_wabildirim_anahtar")
        .returning(WhatsappBildirimi.id)
    )
    return eklenen is not None


# ---------------------------------------------------------------- gönderim


class GonderimHatasi(Exception):
    def __init__(self, mesaj: str, *, yeniden: bool) -> None:
        super().__init__(mesaj)
        self.yeniden = yeniden


def istemci() -> httpx.AsyncClient:
    """Testte sahte taşıyıcıyla değiştirilir."""
    return httpx.AsyncClient(timeout=20)


async def _yolla(ist: httpx.AsyncClient, ayarlar: dict[str, Any], b: WhatsappBildirimi) -> str:
    adres = (
        f"https://graph.facebook.com/{ayarlar['whatsapp_api_surumu']}"
        f"/{ayarlar['whatsapp_telefon_kimligi']}/messages"
    )
    govde = {
        "messaging_product": "whatsapp",
        "to": b.telefon,
        "type": "template",
        "template": {
            "name": b.sablon,
            "language": {"code": DIL},
            "components": [
                {
                    "type": "body",
                    "parameters": [{"type": "text", "text": p} for p in b.parametreler],
                }
            ],
        },
    }
    try:
        cevap = await ist.post(
            adres,
            json=govde,
            headers={"Authorization": f"Bearer {ayarlar['whatsapp_erisim_anahtari']}"},
        )
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise GonderimHatasi("WhatsApp sunucusuna bağlanılamadı", yeniden=True) from exc
    except httpx.HTTPError as exc:
        raise GonderimHatasi(
            "Yanıt alınamadı; mesaj gitmiş olabilir, yeniden denenmedi", yeniden=False
        ) from exc
    try:
        veri = cevap.json()
    except ValueError:
        veri = {}
    veri = veri if isinstance(veri, dict) else {}
    if cevap.is_success:
        mesajlar = veri.get("messages") or [{}]
        return str(mesajlar[0].get("id") or "")[:200]
    hata = veri.get("error") if isinstance(veri.get("error"), dict) else {}
    # Yalnız kod: Meta'nın metni alıcı numarasını yansıtabiliyor.
    raise GonderimHatasi(
        f"WhatsApp reddetti (HTTP {cevap.status_code}, kod {hata.get('code', '-')})",
        yeniden=cevap.status_code == 429,
    )


def yapilandirildi_mi(ayarlar: dict[str, Any]) -> bool:
    return bool(ayarlar.get("whatsapp_telefon_kimligi")) and bool(
        ayarlar.get("whatsapp_erisim_anahtari")
    )


async def gonderim_gorevi(db: AsyncSession, clock: Clock) -> str:
    simdi = clock.now()
    # Önceki tur gönderirken ölmüş: gitti mi bilinmiyor, tekrar yollanmaz.
    await db.execute(
        update(WhatsappBildirimi)
        .where(WhatsappBildirimi.durum == "GONDERILIYOR")
        .values(durum="HATA", hata="Gönderim yarıda kaldı; mesaj gitmiş olabilir")
    )
    await db.execute(
        update(WhatsappBildirimi)
        .where(WhatsappBildirimi.durum == "BEKLIYOR", WhatsappBildirimi.son_gecerlilik_at < simdi)
        .values(durum="SURESI_GECTI")
    )
    await db.commit()
    ayarlar = await ayar_svc.get_all(db)
    if not ayarlar["whatsapp_acik"]:
        # Sırada kalanlar bağlantı yeniden açılınca topluca gitmesin.
        await db.execute(
            update(WhatsappBildirimi)
            .where(WhatsappBildirimi.durum == "BEKLIYOR")
            .values(durum="DENEME")
        )
        return "WhatsApp kapalı"
    if not yapilandirildi_mi(ayarlar):
        return "WhatsApp açık ama telefon kimliği / erişim anahtarı girilmemiş"

    idler = (
        await db.scalars(
            select(WhatsappBildirimi.id)
            .where(
                WhatsappBildirimi.durum == "BEKLIYOR",
                (WhatsappBildirimi.sonraki_deneme_at.is_(None))
                | (WhatsappBildirimi.sonraki_deneme_at <= simdi),
            )
            .order_by(WhatsappBildirimi.id)
            .limit(TUR_SINIRI)
        )
    ).all()
    giden = hatali = 0
    async with istemci() as ist:
        for kimlik in idler:
            b = await db.get(WhatsappBildirimi, kimlik)
            if b is None or b.durum != "BEKLIYOR":
                continue
            b.durum, b.deneme = "GONDERILIYOR", b.deneme + 1
            await db.commit()
            try:
                b.saglayici_no = await _yolla(ist, ayarlar, b)
                b.durum, b.gonderildi_at, b.hata = "GONDERILDI", clock.now(), None
                giden += 1
            except GonderimHatasi as exc:
                hatali += 1
                b.hata = str(exc)
                if exc.yeniden and b.deneme < AZAMI_DENEME:
                    b.durum = "BEKLIYOR"
                    b.sonraki_deneme_at = clock.now() + _BEKLEME[b.deneme - 1]
                else:
                    b.durum = "HATA"
                logger.warning("mesaj gönderilemedi id=%s: %s", b.id, exc)
            await db.commit()
    return f"{giden} mesaj gitti, {hatali} hata"


async def temizle(db: AsyncSession, clock: Clock) -> int:
    sonuc = await db.execute(
        delete(WhatsappBildirimi).where(
            WhatsappBildirimi.olusturma_at < clock.now() - timedelta(days=SAKLAMA_GUN)
        )
    )
    return sonuc.rowcount or 0


async def liste(
    db: AsyncSession, modul: tuple[str, ...], *, sinir: int = 200
) -> list[dict[str, Any]]:
    satirlar = await db.execute(
        select(WhatsappBildirimi, User.full_name)
        .join(User, User.id == WhatsappBildirimi.user_id)
        .where(WhatsappBildirimi.modul.in_(modul))
        .order_by(WhatsappBildirimi.id.desc())
        .limit(sinir)
    )
    return [
        {
            "id": b.id,
            "kisi": ad,
            "an": b.olusturma_at.isoformat(),
            "metin": b.metin,
            "durum": b.durum,
            "durum_adi": DURUM_ADLARI[b.durum],
            "hata": b.hata,
        }
        for b, ad in satirlar
    ]
