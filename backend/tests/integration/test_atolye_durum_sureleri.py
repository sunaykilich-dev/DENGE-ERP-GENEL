"""Atölye durum süreleri (kullanıcı kararı 2026-12-11).

"Sayaç teknisyenin inisiyatifinde olmasın; durum değiştikçe geçen süreler
kayıt altına alınsın." Süre, değiştirilemez durum olaylarından (kullanıcı +
sunucu saati) hesaplanır; müşteri kaynaklı bekleyiş (onay, teslim alınmayı
bekleme, kargo) net atölye süresine katılmaz. Teslimde "süre eksik" onayı
artık sorulmaz.
"""

import pytest
from atolye_yardimci import detay, duzelt, gec, kabul_et, sef, teshis_et, teslim_govdesi
from servis_yardimci import giris, musteri

pytestmark = pytest.mark.integration


async def test_her_durumun_suresi_ve_musteri_beklemesi(client, db, birimli_kullanici_ac) -> None:
    await sef(birimli_kullanici_ac)
    hesap = await musteri(db)
    await giris(client, "atl_sef")
    so_id = (await kabul_et(client, hesap.id))["so_id"]

    client.clock.advance(hours=1)
    await teshis_et(client, db, so_id, onay=False)  # KABUL_EDILDI 60 dk
    client.clock.advance(hours=2)
    await gec(client, so_id, "ONAY_BEKLIYOR")  # TESHISTE 120 dk
    client.clock.advance(days=1)
    await giris(client, "atl_sef")
    await duzelt(
        client, so_id, approval_decision="ONAYLANDI", approval_channel="TELEFON",
        approved_by_name="Onaylayan Kişi",
    )
    await gec(client, so_id, "ONARIMDA")  # ONAY_BEKLIYOR 1440 dk (müşteri)
    client.clock.advance(hours=3)
    await duzelt(client, so_id, repair_category="PARCA_DEGISIMI", repair_note="Hoparlör")
    await gec(client, so_id, "TEST_KONTROL")  # ONARIMDA 180 dk
    await duzelt(client, so_id, test_result="GECTI")
    client.clock.advance(minutes=30)
    await gec(client, so_id, "ONARIM_BITTI")  # TEST_KONTROL 30 dk
    await gec(client, so_id, "TESLIME_HAZIR")  # ONARIM_BITTI 0 dk
    client.clock.advance(days=2)
    await giris(client, "atl_sef")

    s = (await detay(client, so_id))["durum_sureleri"]
    assert not s["bitti"]
    son = s["dilimler"][-1]
    assert son["durum"] == "TESLIME_HAZIR" and son["bitis"] is None and son["sure_dk"] == 2880
    assert son["musteri_kaynakli"] is True

    # Sayaç hiç açılmadı: teslim "süre eksik" onayı istemeden geçer.
    d = await detay(client, so_id)
    await gec(client, so_id, "TESLIM_EDILDI", teslim=teslim_govdesi(d))

    s = (await detay(client, so_id))["durum_sureleri"]
    assert s["bitti"]
    assert [(x["durum"], x["sure_dk"]) for x in s["dilimler"]] == [
        ("KABUL_EDILDI", 60),
        ("TESHISTE", 120),
        ("ONAY_BEKLIYOR", 1440),
        ("ONARIMDA", 180),
        ("TEST_KONTROL", 30),
        ("ONARIM_BITTI", 0),
        ("TESLIME_HAZIR", 2880),
    ]
    assert all(x["baslatan"] for x in s["dilimler"])
    assert s["toplam_dk"] == 4710
    assert s["musteri_bekleme_dk"] == 1440 + 2880
    assert s["net_atolye_dk"] == 60 + 120 + 180 + 30
    # Süreler sonradan değişmez (teslimden sonra saat ilerlese de).
    client.clock.advance(days=5)
    await giris(client, "atl_sef")
    assert (await detay(client, so_id))["durum_sureleri"]["toplam_dk"] == 4710
