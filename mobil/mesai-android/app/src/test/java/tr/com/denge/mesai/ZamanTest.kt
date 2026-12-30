package tr.com.denge.mesai

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class ZamanTest {
    private val mesai = Mesai("08:45", "18:30")

    @Test
    fun `cubukta yer mesai saatlerine gore bulunur`() {
        assertEquals(0f, oran(mesai, 8 * 60), 0f)
        assertEquals(0f, oran(mesai, 8 * 60 + 45), 0f)
        assertEquals(1f, oran(mesai, 20 * 60), 0f)
        assertEquals(0.5f, oran(mesai, 13 * 60 + 38), 0.01f)
        assertEquals(0f, oran(Mesai("bozuk", "18:30"), 600), 0f)
        assertNull(dakika(null))
        assertNull(dakika("8.45"))
    }

    @Test
    fun `sure ve bas harfler turkce yazilir`() {
        assertEquals("42 dk", sureMetni(42))
        assertEquals("2 sa", sureMetni(120))
        assertEquals("1 sa 15 dk", sureMetni(75))
        assertEquals("İY", basHarfler("ismail nur yılmaz"))
        assertEquals("A", basHarfler(" Ayşe "))
        assertEquals("", basHarfler(""))
    }

    @Test
    fun `ay yaniti cozulur`() {
        val ay = ayCoz(
            JSONObject(
                """{"mesai":{"baslangic":"08:45","bitis":"18:30"},"gunler":[
                {"gun":"2026-12-28","durum":"GEC","durum_adi":"Geç","ilk_giris":"09:27",
                 "son_cikis":"18:35","gec_dk":42,"calisilan_dk":548},
                {"gun":"2026-12-29","durum":"KAYIT_YOK","durum_adi":"Kayıt yok","ilk_giris":null,
                 "son_cikis":null,"gec_dk":0,"calisilan_dk":null}]}""",
            ),
        )
        assertEquals(mesai, ay.mesai)
        assertEquals(42, ay.gunler[0].gecDk)
        assertEquals(548, ay.gunler[0].calisilanDk)
        assertNull(ay.gunler[1].calisilanDk)
    }
}
