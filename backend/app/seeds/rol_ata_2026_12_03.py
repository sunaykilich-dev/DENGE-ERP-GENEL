"""Tek seferlik: saha ekibinin rollerini atar (2026-12-03 sahip listesi).

On kişi "Saha Teknisyeni" (`SAHA_TEKNISYEN`), Hakan Erdal "Saha ve Operasyon
Takım Lideri" (`SAHA_OPERASYON_LIDERI`) olur. Aynı gün ek: Ertuğrul Haberleşme
takım lideri olur (rol + Haberleşme birim üyeliği; `BIRIM_EKLE`). Roller seed'le açılır; bu betik
seed'den SONRA koşar:

    docker compose exec api python -m app.seeds.rol_ata_2026_12_03            # önizleme
    docker compose exec api python -m app.seeds.rol_ata_2026_12_03 --uygula   # yazar

Kişi ad-soyaddan bulunur: aktif kullanıcının adı (Türkçe harf ve büyük/küçük
farkı yok sayılarak) listedeki adın İLK ve SON kelimesini içermeli ("Burak
Şahinbaş" → "Burak Mehmet Şahinbaş"). Hiç ya da birden çok eşleşen kişi
ATLANIR ve raporlanır — yanlış kişiye rol verilmez. ADMIN'e dokunulmaz.
Rolü değişenin oturumları düşer (eski yetkiyle açık oturum kalmasın) ve
denetime `kullanici.rol_ata` yazılır. Saha rolü boşsa doldurulur (tayin
listesinde görünsün). Aynı rolde olan kişi değişmez; betik tekrar koşabilir.
"""

from __future__ import annotations

import argparse
import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session_factory
from app.models import Role, User
from app.models.rbac import UserUnit
from app.services import audit
from app.services import auth as auth_service
from app.services.normalize import tr_normkey

LISTE: tuple[tuple[str, str], ...] = (
    ("Serdar Ali Kel", "SAHA_TEKNISYEN"),
    ("Timuçin Sekmen", "SAHA_TEKNISYEN"),
    ("Servet Yaman", "SAHA_TEKNISYEN"),
    ("Özgür Çavdar", "SAHA_TEKNISYEN"),
    ("Arda Çiftçi", "SAHA_TEKNISYEN"),
    ("Burak Şahinbaş", "SAHA_TEKNISYEN"),
    ("Onur Demir", "SAHA_TEKNISYEN"),
    ("Ali Kaya", "SAHA_TEKNISYEN"),
    ("Ali Güler", "SAHA_TEKNISYEN"),
    ("Emirhan Pehlivan", "SAHA_TEKNISYEN"),
    ("Hakan Erdal", "SAHA_OPERASYON_LIDERI"),
    # 2026-12-03 sahip: "Ertuğrul'u (Haberleşme takım lideri) öyle yap."
    ("Ertuğrul", "SAHA_OPERASYON_LIDERI"),
)
# Rolün yanında üyesi yapılacak birim (takım lideri birim üyeliğiyle tanınır).
BIRIM_EKLE: dict[str, str] = {"Ertuğrul": "HABERLESME"}
SAHA_ROLU = {"SAHA_TEKNISYEN": "TEKNISYEN", "SAHA_OPERASYON_LIDERI": "SEF"}


def _kelimeler(ad: str) -> list[str]:
    return tr_normkey(ad).split()


def eslesir_mi(liste_adi: str, kullanici_adi: str) -> bool:
    """Listedeki adın ilk ve son kelimesi kullanıcının adında tam kelime olarak var mı?"""
    aranan = _kelimeler(liste_adi)
    kelimeler = set(_kelimeler(kullanici_adi))
    return bool(aranan) and aranan[0] in kelimeler and aranan[-1] in kelimeler


async def rolleri_ata(db: AsyncSession, *, uygula: bool) -> list[str]:
    """Satır satır rapor döner; `uygula=False` hiçbir şey yazmaz."""
    roller = {r.code: r for r in (await db.scalars(select(Role))).all()}
    eksik = {kod for _, kod in LISTE} - set(roller)
    if eksik:
        return [f"HATA: rol yok ({', '.join(sorted(eksik))}) — önce seed: python -m app.seeds.dev"]

    aktifler = list((await db.scalars(select(User).where(User.is_active.is_(True)))).all())
    rapor: list[str] = []
    for ad, kod in LISTE:
        adaylar = [u for u in aktifler if eslesir_mi(ad, u.full_name)]
        if len(adaylar) != 1:
            bulunan = ", ".join(f"{u.full_name} ({u.username})" for u in adaylar) or "yok"
            rapor.append(f"ATLANDI  {ad}: {len(adaylar)} eşleşme — {bulunan}")
            continue
        kisi = adaylar[0]
        eski = next((r.code for r in roller.values() if r.id == kisi.role_id), None)
        if eski == "ADMIN":
            rapor.append(f"ATLANDI  {ad}: ADMIN rolüne dokunulmaz ({kisi.username})")
            continue
        birim = BIRIM_EKLE.get(ad)
        if birim and birim not in kisi.birim_kodlari:
            rapor.append(
                f"{'BİRİM   ' if uygula else 'BİRİM?  '} {ad} ({kisi.username}): + {birim}"
            )
            if uygula:
                db.add(UserUnit(user_id=kisi.id, birim=birim, is_primary=not kisi.birimler))
        if eski == kod:
            rapor.append(f"AYNI     {ad} ({kisi.username}): zaten {kod}")
            continue
        etiket = "ATANDI  " if uygula else "ATANACAK"
        rapor.append(f"{etiket} {ad} ({kisi.username}): {eski} → {kod}")
        if not uygula:
            continue
        kisi.role_id = roller[kod].id
        if kisi.saha_rolu is None:
            kisi.saha_rolu = SAHA_ROLU[kod]
        await auth_service.revoke_all_sessions(db, kisi.id)
        await audit.log(
            db,
            "users",
            "kullanici.rol_ata",
            entity_id=kisi.id,
            old_value={"rol": eski},
            new_value={"rol": kod, "kaynak": "rol_ata_2026_12_03"},
        )
    if uygula:
        await db.commit()
    return rapor


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Saha ekibi rol ataması (2026-12-03)")
    parser.add_argument("--uygula", action="store_true", help="Yaz (yoksa yalnız önizleme)")
    args = parser.parse_args(argv)
    async with get_session_factory()() as db:
        rapor = await rolleri_ata(db, uygula=args.uygula)
    print("\n".join(rapor))
    if not args.uygula:
        print("\nÖnizleme: hiçbir şey yazılmadı. Yazmak için --uygula ekleyin.")
    return 1 if any(s.startswith("HATA") for s in rapor) else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
