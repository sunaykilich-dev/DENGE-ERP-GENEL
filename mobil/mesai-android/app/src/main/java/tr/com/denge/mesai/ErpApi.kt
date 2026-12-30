package tr.com.denge.mesai

import org.json.JSONArray
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL

/** ERP'nin döndürdüğü hata; [kod] makine okunur neden (ör. AYDINLATMA_GEREKLI). */
class ErpHatasi(mesaj: String, val durum: Int, val kod: String?) : Exception(mesaj)

data class Kayit(val yonAdi: String, val saat: String, val kapi: String?, val disarida: Boolean)

data class Bugun(
    val takipEdilir: Boolean,
    val sonrakiYon: String,
    val aydinlatmaOkundu: Boolean,
    val kayitlar: List<Kayit>,
    val ilkGiris: String?,
    val sonCikis: String?,
    val calisilanDk: Int?,
)

/** Mesai saatleri, "08:45" biçiminde. */
data class Mesai(val baslangic: String, val bitis: String)

data class AyOzeti(val gunler: List<Gun>, val mesai: Mesai)

data class Gun(
    val gun: String,
    val durum: String,
    val durumAdi: String,
    val giris: String?,
    val cikis: String?,
    val gecDk: Int,
    val calisilanDk: Int?,
)

data class Konum(val enlem: Double, val boylam: Double, val dogrulukM: Float)

sealed interface GirisSonucu {
    data class Tamam(val jeton: String, val ad: String) : GirisSonucu
    data class KodGerekli(val bekleyenJeton: String) : GirisSonucu
}

private const val CEREZ = "dngerp_session"

/**
 * ERP'nin var olan uçlarına konuşur; uygulamada ayrı veri tutulmaz.
 * Oturum `istemci: "uygulama"` ile açılır: 90 gün sürer, yalnız mesai uçlarına yarar.
 */
class ErpApi(private val adres: String, private val jeton: String?) {

    fun giris(kullanici: String, parola: String): GirisSonucu = girisSonucu(
        istek(
            "POST", "/api/auth/login",
            JSONObject().put("username", kullanici).put("password", parola)
                .put("istemci", "uygulama"),
        ),
    )

    fun girisKodu(bekleyenJeton: String, kod: String): GirisSonucu = girisSonucu(
        istek(
            "POST", "/api/auth/login/mfa",
            JSONObject().put("pending_token", bekleyenJeton).put("code", kod)
                .put("istemci", "uygulama"),
        ),
    )

    fun cikis() {
        istek("POST", "/api/auth/logout", JSONObject())
    }

    fun bugun(): Bugun = bugunCoz(istek("GET", "/api/pdks/bugun").govde)

    fun tani(adim: String) {
        istek("GET", "/api/pdks/bugun?tani=" + java.net.URLEncoder.encode(adim, "UTF-8"))
    }

    fun aydinlatmaMetni(): String = istek("GET", "/api/pdks/aydinlatma").govde.getString("metin")

    fun aydinlatmaOkudum() {
        istek("POST", "/api/pdks/aydinlatma/okudum", JSONObject())
    }

    fun basis(yon: String, qrMetni: String, konum: Konum): Kayit = kayitCoz(
        istek(
            "POST", "/api/pdks/basis",
            JSONObject().put("yon", yon).put("qr_metni", qrMetni).put(
                "konum",
                JSONObject().put("enlem", konum.enlem).put("boylam", konum.boylam)
                    .put("dogruluk_m", konum.dogrulukM.toDouble()),
            ),
        ).govde,
    )

    fun buAy(): AyOzeti = ayCoz(istek("GET", "/api/pdks/ay").govde)

    private class Yanit(val govde: JSONObject, val jeton: String?)

    private fun girisSonucu(y: Yanit): GirisSonucu {
        if (y.govde.optBoolean("mfa_required")) {
            return GirisSonucu.KodGerekli(y.govde.getString("pending_token"))
        }
        val jeton = y.jeton ?: throw ErpHatasi("ERP oturum açmadı.", 500, null)
        return GirisSonucu.Tamam(jeton, y.govde.getJSONObject("user").getString("full_name"))
    }

    private fun istek(metot: String, yol: String, govde: JSONObject? = null): Yanit {
        val b = URL(adres + yol).openConnection() as HttpURLConnection
        try {
            b.requestMethod = metot
            b.connectTimeout = 10_000
            b.readTimeout = 20_000
            b.useCaches = false
            // Yönlendirme izlenmez: parola ve jeton başka bir adrese gitmesin.
            b.instanceFollowRedirects = false
            b.setRequestProperty("X-Requested-With", "fetch")
            b.setRequestProperty("Accept", "application/json")
            if (jeton != null) b.setRequestProperty("Cookie", "$CEREZ=$jeton")
            if (govde != null) {
                b.doOutput = true
                b.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                b.outputStream.use { it.write(govde.toString().toByteArray()) }
            }
            val durum = b.responseCode
            val akis = if (durum in 200..299) b.inputStream else b.errorStream
            val metin = akis?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (durum !in 200..299) throw hataCoz(durum, metin)
            val json = try {
                JSONObject(metin)
            } catch (_: org.json.JSONException) {
                throw ErpHatasi("Bu adreste ERP bulunamadı. Adresi kontrol edin.", durum, null)
            }
            // Sunucular başlık adını küçük harfle de gönderir (HTTP'de fark etmez).
            val cerezler = b.headerFields.filterKeys { it.equals("Set-Cookie", ignoreCase = true) }
            return Yanit(json, cerezdenJeton(cerezler.values.flatten()))
        } finally {
            b.disconnect()
        }
    }
}

fun cerezdenJeton(basliklar: List<String>): String? = basliklar
    .map { it.substringBefore(';').trim() }
    .firstOrNull { it.startsWith("$CEREZ=") }
    ?.substringAfter('=')
    ?.takeIf { it.isNotBlank() && it != "\"\"" }

fun hataCoz(durum: Int, metin: String): ErpHatasi {
    val detay = runCatching { JSONObject(metin).opt("detail") }.getOrNull()
    return when (detay) {
        is String -> ErpHatasi(detay, durum, null)
        is JSONObject -> ErpHatasi(
            detay.optString("mesaj").ifBlank { "İşlem yapılamadı ($durum)." },
            durum,
            detay.optString("neden").ifBlank { detay.optString("kod") }.ifBlank { null },
        )
        else -> ErpHatasi(
            if (durum >= 500) "ERP şu an yanıt vermiyor, biraz sonra yeniden deneyin."
            else "İşlem yapılamadı ($durum).",
            durum, null,
        )
    }
}

private fun JSONObject.metin(ad: String): String? = if (isNull(ad)) null else optString(ad)

private fun <T> JSONArray.esle(f: (JSONObject) -> T): List<T> =
    (0 until length()).map { f(getJSONObject(it)) }

fun kayitCoz(j: JSONObject) = Kayit(
    yonAdi = j.getString("yon_adi"),
    saat = j.getString("saat"),
    kapi = j.metin("kapi"),
    disarida = j.metin("yer_etiketi") == "DIS",
)

fun bugunCoz(j: JSONObject) = Bugun(
    takipEdilir = j.getBoolean("takip_edilir"),
    sonrakiYon = j.getString("sonraki_yon"),
    aydinlatmaOkundu = j.getBoolean("aydinlatma_okundu"),
    kayitlar = j.getJSONArray("kayitlar").esle(::kayitCoz),
    ilkGiris = j.optJSONObject("ozet")?.metin("ilk_giris"),
    sonCikis = j.optJSONObject("ozet")?.metin("son_cikis"),
    calisilanDk = j.optJSONObject("ozet")?.sayi("calisilan_dk"),
)

private fun JSONObject.sayi(ad: String): Int? = if (isNull(ad)) null else getInt(ad)

fun ayCoz(j: JSONObject): AyOzeti {
    val m = j.getJSONObject("mesai")
    return AyOzeti(
        j.getJSONArray("gunler").esle {
            Gun(
                it.getString("gun"), it.getString("durum"), it.getString("durum_adi"),
                it.metin("ilk_giris"), it.metin("son_cikis"),
                it.optInt("gec_dk"), it.sayi("calisilan_dk"),
            )
        },
        Mesai(m.getString("baslangic"), m.getString("bitis")),
    )
}

/**
 * Elle yazılan adresi `https://sunucu[:port]` biçimine getirir; geçersizse null.
 * http yalnız deneme sürümünde kabul edilir.
 */
fun adresDuzelt(yazilan: String, httpOlur: Boolean): String? {
    val t = yazilan.trim().trimEnd('/')
    if (t.isEmpty()) return null
    val u = runCatching { URI(if ("://" in t) t else "https://$t") }.getOrNull() ?: return null
    val sunucu = u.host ?: return null
    if (u.userInfo != null) return null
    if (u.scheme != "https" && !(httpOlur && u.scheme == "http")) return null
    return u.scheme + "://" + sunucu + if (u.port > 0) ":${u.port}" else ""
}

/** Ağ hatasını kullanıcı diline çevirir. */
fun mesajaCevir(e: Throwable): String = when (e) {
    is ErpHatasi -> e.message!!
    is KonumHatasi -> e.message!!
    is IOException -> "ERP'ye ulaşılamadı. İnternet bağlantınızı kontrol edin."
    else -> "Beklenmeyen bir hata oldu, yeniden deneyin."
}
