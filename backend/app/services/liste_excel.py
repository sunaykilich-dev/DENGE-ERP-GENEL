"""Liste ekranlarının Excel çıktısı (2026-12-16).

Her liste ucu (Cari Hesaplar, Cihazlar, Hatlar ...) kendi sorgusunu, kapsamını
ve süzgeçlerini zaten bilir; Excel ucu o liste fonksiyonunu ekrandaki
süzgeçlerle çağırır ve satırları burada tipli sütunlara çevirir. Böylece Excel
ile ekran aynı satırları, aynı yetki kapsamında verir; sorgu iki yerde yazılmaz.

Sınır: en çok `AZAMI_SATIR` satır. Fazlası sessizce kesilmez, 400 döner
(kullanıcı süzgeci daraltır). Her çıktı denetime yazılır; kişisel veri
içeren listeler `is_personal_data=True` ile (KVKK dışa aktarım izi).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.services import audit
from app.services import export as export_svc

AZAMI_SATIR = 10_000
XLSX_TIPI = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@dataclass(frozen=True)
class Kolon:
    """Excel sütunu: başlık, alan (noktalı yol ya da fonksiyon), hücre tipi."""

    baslik: str
    alan: str | Callable[[dict[str, Any]], Any]
    tip: str = "metin"


def satira_cevir(kayit: Any, model: type[BaseModel] | None = None) -> dict[str, Any]:
    """ORM nesnesi / Pydantic modeli / sözlük -> sözlük (liste ucunun gördüğü biçim)."""
    if isinstance(kayit, dict):
        return kayit
    if isinstance(kayit, BaseModel):
        return kayit.model_dump()
    if model is not None:
        return model.model_validate(kayit, from_attributes=True).model_dump()
    raise TypeError(f"Satır sözlüğe çevrilemedi: {type(kayit).__name__}")


def _deger(satir: dict[str, Any], alan: str | Callable[[dict[str, Any]], Any]) -> Any:
    if callable(alan):
        return alan(satir)
    deger: Any = satir
    for parca in alan.split("."):
        if deger is None:
            return None
        deger = deger.get(parca) if isinstance(deger, dict) else getattr(deger, parca, None)
    if isinstance(deger, bool):
        return "Evet" if deger else "Hayır"
    if isinstance(deger, (list, tuple, set)):
        return ", ".join(str(x) for x in deger if x not in (None, ""))
    return deger


def sinir_denetle(satirlar: list[Any]) -> None:
    """Liste fonksiyonu `AZAMI_SATIR + 1` ile çağrılır; fazlası 400."""
    if len(satirlar) > AZAMI_SATIR:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Liste {AZAMI_SATIR} satırdan uzun; Excel için süzgeci daraltın.",
        )


async def yanit(
    request: Request,
    db: AsyncSession,
    user: User,
    *,
    varlik: str,
    dosya_adi: str,
    sayfa_adi: str,
    kolonlar: list[Kolon],
    satirlar: Iterable[dict[str, Any]],
    suzgec: dict[str, Any] | None = None,
    kisisel: bool = False,
) -> Response:
    """Satırları Excel yanıtına çevirir ve dışa aktarımı denetime yazar."""
    from app.api.deps import client_ip

    tablo = [[_deger(s, k.alan) for k in kolonlar] for s in satirlar]
    sinir_denetle(tablo)
    icerik = await export_svc.sayfalari_xlsx_async(
        [
            export_svc.Sayfa(
                sayfa_adi[:31],
                [export_svc.Sutun(k.baslik, k.tip) for k in kolonlar],
                tablo,
                otomatik_filtre=True,
            )
        ]
    )
    await audit.log(
        db,
        varlik,
        f"{varlik}.disa_aktar",
        new_value={
            "satir": len(tablo),
            "suzgec": {k: v for k, v in (suzgec or {}).items() if v not in (None, False, "")},
        },
        user_id=user.id,
        ip=client_ip(request),
        is_personal_data=kisisel,
    )
    await db.commit()
    kodlu = quote(dosya_adi)
    baslik = f"attachment; filename=\"{dosya_adi}\"; filename*=UTF-8''{kodlu}"
    return Response(
        content=icerik,
        media_type=XLSX_TIPI,
        headers={"Content-Disposition": baslik},
    )


__all__ = ["AZAMI_SATIR", "Kolon", "XLSX_TIPI", "satira_cevir", "sinir_denetle", "yanit"]
