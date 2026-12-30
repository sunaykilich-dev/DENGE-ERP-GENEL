package tr.com.denge.mesai

import com.google.zxing.BarcodeFormat
import com.google.zxing.RGBLuminanceSource
import com.google.zxing.qrcode.QRCodeWriter
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ErpApiTest {
    @Test
    fun `adres duzeltilir ve https zorunludur`() {
        assertEquals("https://erp.ornek.com.tr", adresDuzelt(" erp.ornek.com.tr/ ", false))
        assertEquals("https://erp.ornek.com.tr", adresDuzelt("https://erp.ornek.com.tr/pdks/okut", false))
        assertNull(adresDuzelt("http://erp.ornek.com.tr", false))
        assertEquals("http://192.168.1.5:8000", adresDuzelt("http://192.168.1.5:8000", true))
        assertNull(adresDuzelt("https://a@kotu.com", false))
        assertNull(adresDuzelt("", true))
    }

    @Test
    fun `oturum jetonu cerezden okunur`() {
        assertEquals(
            "abc123",
            cerezdenJeton(listOf("baska=1; Path=/", "dngerp_session=abc123; HttpOnly; Path=/")),
        )
        assertNull(cerezdenJeton(listOf("dngerp_session=\"\"; Max-Age=0")))
        assertNull(cerezdenJeton(emptyList()))
    }

    @Test
    fun `hata metni ve nedeni cozulur`() {
        val a = hataCoz(409, """{"detail":{"mesaj":"Önce okuyun","neden":"AYDINLATMA_GEREKLI"}}""")
        assertEquals("Önce okuyun", a.message)
        assertEquals("AYDINLATMA_GEREKLI", a.kod)
        assertEquals("Hatalı", hataCoz(401, """{"detail":"Hatalı"}""").message)
        assertTrue(hataCoz(502, "<html>").message!!.contains("yanıt vermiyor"))
        // FastAPI doğrulama hatası liste döner; ham metin kullanıcıya gösterilmez
        assertEquals("İşlem yapılamadı (422).", hataCoz(422, """{"detail":[{"msg":"x"}]}""").message)
    }

    @Test
    fun `bugun yaniti cozulur`() {
        val b = bugunCoz(
            JSONObject(
                """{"takip_edilir":true,"sonraki_yon":"CIKIS","aydinlatma_okundu":true,"kayitlar":[
                {"yon_adi":"Giriş","saat":"08:41","kapi":"Merkez","yer_etiketi":"SIRKET"},
                {"yon_adi":"Çıkış","saat":"12:00","kapi":null,"yer_etiketi":null}]}""",
            ),
        )
        assertEquals("CIKIS", b.sonrakiYon)
        assertEquals("Merkez", b.kayitlar[0].kapi)
        assertFalse(b.kayitlar[0].disarida)
        assertNull(b.kayitlar[1].kapi)
    }

    @Test
    fun `kapi qr'i normal ve ters renkte okunur`() {
        val metin = "https://erp.ornek.com.tr/pdks/okut?k=Ab12-_xyz"
        val n = 300
        val m = QRCodeWriter().encode(metin, BarcodeFormat.QR_CODE, n, n)
        for ((koyu, acik) in listOf(0x000000 to 0xFFFFFF, 0xFFFFFF to 0x000000)) {
            val p = IntArray(n * n) { if (m.get(it % n, it / n)) koyu else acik }
            assertEquals(metin, QrCozucu().coz(RGBLuminanceSource(n, n, p)))
        }
    }

    @Test
    fun `gercekci kamera karesindeki qr okunur`() {
        // 1280×720, dolgulu satır, eksik son satır, soluk karşıtlık, gürültü; QR ~260 px, 12° eğik
        val metin = "http://192.0.2.1:8016/pdks/okut?k=Ab12-_xyzAb12xy"
        val m = QRCodeWriter().encode(metin, BarcodeFormat.QR_CODE, 0, 0)
        val en = 1280
        val boy = 720
        val adim = 1344
        val veri = ByteArray(adim * (boy - 1) + en)
        val rast = java.util.Random(7)
        val aci = Math.toRadians(12.0)
        for (y in 0 until boy) for (x in 0 until en) {
            val dx = x - 700.0
            val dy = y - 380.0
            val u = ((dx * Math.cos(aci) + dy * Math.sin(aci)) / 260 + 0.5) * m.width
            val v = ((-dx * Math.sin(aci) + dy * Math.cos(aci)) / 260 + 0.5) * m.height
            val icinde = u >= 0 && v >= 0 && u < m.width && v < m.height
            val p = when {
                !icinde -> 190
                m.get(u.toInt(), v.toInt()) -> 70
                else -> 190
            }
            veri[y * adim + x] = (p + rast.nextInt(25) - 12).toByte()
        }
        assertEquals(metin, QrCozucu().coz(parlaklik(veri, adim, en, boy)))
        // Hızlı deneme de ilk karede okur; ağır denemeyi beklemek gerekmez
        assertEquals(metin, QrCozucu().kare(parlaklik(veri, adim, en, boy)))
    }

    @Test
    fun `sure bilgisi vermeyen cihazin okumasi eski sayilmaz`() {
        assertEquals(2_000, okumaYasiMs(8_000_000_000, 0, 10_000_000_000, 999))
        assertEquals(3_000, okumaYasiMs(0, 1_000_000, 900_000_000_000_000, 1_003_000))
    }

    @Test
    fun `hazir konum yalniz taze ve kesinse beklenmeden kullanilir`() {
        fun o(dogruluk: Float, an: Long) = Okuma(Konum(39.0, 32.0, dogruluk), an)
        assertTrue(o(14f, 1_000).yeterliMi(20_000))
        assertTrue(o(14f, 1_000).yeterliMi(40_000))
        assertFalse(o(14f, 1_000).yeterliMi(62_000))
        assertFalse(o(80f, 1_000).yeterliMi(40_000))
        assertFalse(o(300f, 1_000).yeterliMi(2_000))
        val kesin = o(10f, 1_000)
        assertEquals(kesin, secim(kesin, o(80f, 5_000)))
        assertEquals(kesin, secim(kesin, o(80f, 12_000)))
        assertEquals(40f, secim(kesin, o(40f, 12_000)).konum.dogrulukM)
        assertEquals(80f, secim(kesin, o(80f, 62_000)).konum.dogrulukM)
        assertFalse(o(80f, 1_000).yeterliMi(2_000, IYI_DOGRULUK_M))
        assertEquals(8f, secim(kesin, o(8f, 2_000)).konum.dogrulukM)
    }
}
