package tr.com.denge.mesai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Assume.assumeTrue
import org.junit.Test

/**
 * Çalışan bir deneme ERP'sine karşı uçtan uca akış. Yalnız ortam değişkenleri verilince koşar:
 * ERP_TEST_ADRESI, ERP_TEST_KULLANICI, ERP_TEST_PAROLA, ERP_TEST_QR (konumu 39.92, 32.85 olan kapı).
 * Kullanıcının o gün kaydı olmamalı.
 */
class SunucuTest {
    private fun ort(ad: String) = System.getenv(ad).orEmpty()

    private fun hataBekle(durum: Int, kod: String?, f: () -> Unit) {
        try {
            f()
        } catch (e: ErpHatasi) {
            assertEquals(e.message, durum, e.durum)
            if (kod != null) assertEquals(kod, e.kod)
            return
        }
        fail("hata bekleniyordu")
    }

    @Test
    fun `giris, aydinlatma, basis, ay ve cikis`() {
        val adres = ort("ERP_TEST_ADRESI")
        assumeTrue(adres.isNotEmpty())
        val qr = ort("ERP_TEST_QR")
        val sirkette = Konum(39.9203, 32.85, 20f)

        hataBekle(401, null) { ErpApi(adres, null).giris(ort("ERP_TEST_KULLANICI"), "yanlis") }
        hataBekle(401, null) { ErpApi(adres, "gecersiz").bugun() }
        val g = ErpApi(adres, null).giris(ort("ERP_TEST_KULLANICI"), ort("ERP_TEST_PAROLA"))
        val api = ErpApi(adres, (g as GirisSonucu.Tamam).jeton)

        assertEquals("GIRIS", api.bugun().sonrakiYon)
        if (!api.bugun().aydinlatmaOkundu) {
            hataBekle(409, "AYDINLATMA_GEREKLI") { api.basis("GIRIS", qr, sirkette) }
            assertTrue(api.aydinlatmaMetni().contains("konum"))
            api.aydinlatmaOkudum()
        }
        hataBekle(400, null) { api.basis("GIRIS", "baska bir qr", sirkette) }
        hataBekle(422, "KONUM_KABA") { api.basis("GIRIS", qr, sirkette.copy(dogrulukM = 900f)) }
        val k = api.basis("GIRIS", qr, sirkette)
        assertEquals("Giriş", k.yonAdi)
        assertFalse(k.disarida)
        val c = api.basis("CIKIS", qr, Konum(39.95, 32.85, 20f))
        assertTrue(c.disarida)
        assertEquals(2, api.bugun().kayitlar.size)
        assertTrue(api.buAy().gunler.isNotEmpty())
        api.cikis()
        hataBekle(401, null) { api.bugun() }
    }
}
