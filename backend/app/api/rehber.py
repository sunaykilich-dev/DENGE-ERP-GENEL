"""Şirket rehberi ve organizasyon şeması uçları (İK ekleri, 2026-12-16).

- `GET /api/rehber`: oturum açmış HERKES (karar O1/R1). Kapsamsız; çıktı
  yalnız iş iletişimi + şema alanları (`services/rehber.kisi_satiri`).
- `GET /api/rehber/sorunlar`: şema sorunları, `personel.yaz` (İK).
- `POST /api/rehber/ice-aktar`: santral listesi Excel'i, `personel.yaz`;
  `uygula=false` önizler, `true` yazar. Yazma aktörün personel kapsamıyla sınırlı.

Yönetici bağını değiştirmek burada YOK: `PUT /api/personel/{id}/yonetici`.
Tek kişinin dahili/iş cep'i: `PATCH /api/personel/{id}`.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, UploadFile, status

from app.api.deps import CurrentUser, DbDep, client_ip, require_permission
from app.models import User
from app.services import rehber as svc

router = APIRouter(prefix="/api/rehber", tags=["rehber"])

Duzenleyici = Annotated[User, Depends(require_permission("personel.yaz"))]

AZAMI_DOSYA = 5 * 1024 * 1024


@router.get("")
async def listele(db: DbDep, user: CurrentUser) -> list[dict[str, Any]]:
    return await svc.liste(db)


@router.get("/sorunlar")
async def sorunlar(db: DbDep, user: Duzenleyici) -> list[dict[str, Any]]:
    return await svc.sorunlar(db)


@router.post("/ice-aktar")
async def ice_aktar(
    file: UploadFile,
    request: Request,
    db: DbDep,
    user: Duzenleyici,
    uygula: bool = Query(default=False),
) -> dict[str, Any]:
    icerik = await file.read(AZAMI_DOSYA + 1)
    if len(icerik) > AZAMI_DOSYA:
        raise HTTPException(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Dosya 5 MB'tan büyük olamaz."
        )
    try:
        sonuc = await svc.ice_aktar(db, icerik, uygula=uygula, aktor=user, ip=client_ip(request))
    except svc.RehberGirdiHatasi as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if uygula:
        await db.commit()
    return sonuc.sozluk()
