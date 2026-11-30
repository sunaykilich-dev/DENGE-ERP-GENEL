"""2026-11-30: servis listesinde kaydı açan personel (bildirenin yanında)."""

import pytest
from servis_yardimci import giris

from app.models import ServiceOrder

pytestmark = pytest.mark.integration

IS = "/api/teknik-servis/isler"


async def test_listede_kaydi_acan_gorunur(client, db, birimli_kullanici_ac, lokasyon_ac) -> None:
    acan = await birimli_kullanici_ac("op_acan", "SERVIS_OPERASYON", ["GUVENLIK"])
    lok = await lokasyon_ac()
    await giris(client, "op_acan")
    r = await client.post(
        IS,
        json={
            "birim": "GUVENLIK",
            "tur": "DESTEK",
            "konu": "Açan personel denemesi",
            "customer_id": lok.account_id,
            "talep_kanali": "ELDEN",
            "iletisim_ad": "Getiren Kişi",
            "iletisim_telefon": "+905321112233",
        },
    )
    assert r.status_code == 201, r.text
    so_id = r.json()["id"]

    satir = next(x for x in (await client.get(IS)).json() if x["id"] == so_id)
    assert satir["acan"] == {"id": acan.id, "ad": acan.full_name}
    assert satir["iletisim_ad"] == "Getiren Kişi"

    # Açanı bilinmeyen kayıt (ör. sistem) boş döner, hata vermez.
    so = await db.get(ServiceOrder, so_id)
    so.created_by = None
    await db.commit()
    satir = next(x for x in (await client.get(IS)).json() if x["id"] == so_id)
    assert satir["acan"] is None
