package tr.com.denge.mesai

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.Bundle
import android.os.Looper
import android.os.SystemClock
import com.google.android.gms.common.ConnectionResult
import com.google.android.gms.common.GoogleApiAvailabilityLight
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.LocationSettingsRequest
import com.google.android.gms.location.Priority
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.flow.flowOn

/** [ayarla]: telefonun konum ayarını açmak sorunu çözebilir. */
class KonumHatasi(mesaj: String, val ayarla: Boolean = false) : Exception(mesaj)

/** Telefonda açık olan konum kaynakları (ör. "gps,network"). */
fun acikKaynaklar(ctx: Context): List<String> {
    val lm = ctx.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    return listOf("fused", LocationManager.GPS_PROVIDER, LocationManager.NETWORK_PROVIDER)
        .filter { it in lm.allProviders && lm.isProviderEnabled(it) }
}

private fun sahteMi(l: Location): Boolean =
    if (Build.VERSION.SDK_INT >= 31) l.isMock else @Suppress("DEPRECATION") l.isFromMockProvider

fun googleVarMi(ctx: Context): Boolean = GoogleApiAvailabilityLight.getInstance()
    .isGooglePlayServicesAvailable(ctx) == ConnectionResult.SUCCESS

private fun googleIstegi() =
    LocationRequest.Builder(Priority.PRIORITY_HIGH_ACCURACY, 1_000L)
        // İlk konumu "daha kesini gelsin" diye bekletme; 100 m bize yeter.
        .setWaitForAccurateLocation(false).setMinUpdateIntervalMillis(500L).build()

/** Wi-Fi ve baz istasyonundan konum: uyduyu beklemez, bina içinde ilk cevap çoğunlukla budur. */
private fun googleHizliIstek() =
    LocationRequest.Builder(Priority.PRIORITY_BALANCED_POWER_ACCURACY, 1_000L)
        .setWaitForAccurateLocation(false).setMinUpdateIntervalMillis(500L).build()

/** Google'ın "konum doğruluğunu artır" onayı eksikse onu soracak ekran; gerekmiyorsa null. */
fun konumAyariDenetimi(ctx: Context) = LocationServices.getSettingsClient(ctx)
    .checkLocationSettings(
        LocationSettingsRequest.Builder().addLocationRequest(googleIstegi())
            .setAlwaysShow(true).build(),
    )

/**
 * Okumanın yaşı. Bazı cihazlar açılıştan beri geçen süreyi doldurmaz (0 kalır);
 * o zaman duvar saatinden hesaplanır.
 */
fun okumaYasiMs(okumaNanos: Long, okumaSaati: Long, simdiNanos: Long, simdiSaat: Long): Long =
    if (okumaNanos > 0) (simdiNanos - okumaNanos) / 1_000_000 else simdiSaat - okumaSaati

/** Taze ve gerçek bir okuma; [anMs] cihaz açılışından beri geçen süre. */
data class Okuma(val konum: Konum, val anMs: Long)

/** Bundan eski okuma şimdiki yeri kanıtlamaz. */
const val OKUMA_OMRU_MS = 30_000L

/** Kesin okuma daha uzun geçerli: bir dakikada yürünen yol, kapı yarıçapının içinde kalır. */
const val IYI_OKUMA_OMRU_MS = 60_000L

fun okumaOmru(dogrulukM: Float) =
    if (dogrulukM <= IYI_DOGRULUK_M) IYI_OKUMA_OMRU_MS else OKUMA_OMRU_MS

/** Bu kadar kesin okuma beklenmeden kullanılır. */
const val IYI_DOGRULUK_M = 50f

/** Kısa beklemede daha iyisi gelmezse kabul edilen (sunucunun tanıdığı en çok GPS payı). */
const val YETERLI_DOGRULUK_M = 100f

/** Sunucunun kabul ettiği en kaba okuma (services/pdks.EN_KABA_DOGRULUK_M). */
const val EN_KABA_DOGRULUK_M = 500f

fun Okuma.tazeMi(simdiMs: Long) = simdiMs - anMs <= okumaOmru(konum.dogrulukM)

fun Okuma.yeterliMi(simdiMs: Long, dogrulukM: Float = YETERLI_DOGRULUK_M) =
    tazeMi(simdiMs) && konum.dogrulukM <= dogrulukM

/**
 * Daha kesin olan kalır; eldeki 10 saniyeden eskiyse yenisi geçer (kişi yürüyor olabilir).
 * Eldeki iyi, yenisi kabaysa eldeki tazeliğini yitirene kadar kalır.
 */
fun secim(eldeki: Okuma?, yeni: Okuma): Okuma =
    if (eldeki == null || yeni.konum.dogrulukM <= eldeki.konum.dogrulukM ||
        yeni.anMs - eldeki.anMs > 
        (if (yeni.konum.dogrulukM > IYI_DOGRULUK_M && eldeki.konum.dogrulukM <= IYI_DOGRULUK_M)
            IYI_OKUMA_OMRU_MS else 10_000L)
    ) yeni else eldeki

fun konumIzniVar(ctx: Context) = ctx.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) ==
    PackageManager.PERMISSION_GRANTED

/** Toplandığı sürece konum okur; toplama bitince (ekran kapanınca) dinleme de biter. */
@SuppressLint("MissingPermission")
fun konumAkisi(ctx: Context, izle: (String) -> Unit = {}): Flow<Okuma> = callbackFlow {
    if (!konumIzniVar(ctx)) {
        throw KonumHatasi("Kesin konum izni verilmedi. Telefon ayarlarından izin verip yeniden deneyin.")
    }
    val lm = ctx.getSystemService(Context.LOCATION_SERVICE) as LocationManager
    val kaynaklar = acikKaynaklar(ctx)
    if (kaynaklar.isEmpty()) {
        throw KonumHatasi("Telefonunuzun konumu kapalı. Konumu açıp yeniden deneyin.", ayarla = true)
    }
    var okumaSayisi = 0
    fun geldi(l: Location) {
        val yasMs = okumaYasiMs(
            l.elapsedRealtimeNanos, l.time,
            SystemClock.elapsedRealtimeNanos(), System.currentTimeMillis(),
        )
        if (++okumaSayisi <= 6) izle("okuma-${l.provider}-${if (l.hasAccuracy()) l.accuracy.toInt() else "yok"}m-${yasMs / 1000}sn")
        if (!l.hasAccuracy() || yasMs !in -5_000..okumaOmru(l.accuracy)) return
        if (sahteMi(l)) {
            close(KonumHatasi("Telefonda sahte konum uygulaması açık. Kapatıp yeniden deneyin."))
            return
        }
        trySend(
            Okuma(Konum(l.latitude, l.longitude, l.accuracy), SystemClock.elapsedRealtime() - yasMs),
        )
    }
    val dinleyici = object : LocationListener {
        override fun onLocationChanged(location: Location) = geldi(location)
        override fun onProviderDisabled(provider: String) = Unit
        override fun onProviderEnabled(provider: String) = Unit
        @Deprecated("Eski Android sürümleri çağırır")
        override fun onStatusChanged(provider: String?, status: Int, extras: Bundle?) = Unit
    }
    val google = if (googleVarMi(ctx)) LocationServices.getFusedLocationProviderClient(ctx) else null
    // İki istek için iki ayrı dinleyici: aynı dinleyici ikinci istekte ilkinin yerine geçer.
    val googleIstekleri = listOf(googleHizliIstek(), googleIstegi()).map { istek ->
        istek to object : LocationCallback() {
            override fun onLocationResult(sonuc: LocationResult) = sonuc.locations.forEach(::geldi)
        }
    }
    google?.lastLocation?.addOnSuccessListener { if (it != null) geldi(it) }
    if (google != null) googleIstekleri.forEach { (istek, d) ->
        google.requestLocationUpdates(istek, d, Looper.getMainLooper())
            .addOnFailureListener { izle("google-hata-${it.message}") }
    }
    kaynaklar.forEach { lm.requestLocationUpdates(it, 1_000L, 0f, dinleyici, Looper.getMainLooper()) }
    awaitClose {
        lm.removeUpdates(dinleyici)
        googleIstekleri.forEach { (_, d) -> google?.removeLocationUpdates(d) }
    }
}.flowOn(Dispatchers.Main)

/** Süre doldu, kullanılabilir okuma yok: nedeni kullanıcının anlayacağı dille. */
fun konumYokHatasi(ctx: Context): KonumHatasi =
    if (LocationManager.NETWORK_PROVIDER in acikKaynaklar(ctx)) {
        KonumHatasi("Konum alınamadı. Wi-Fi'ı açın, pencereye ya da kapıya yaklaşıp yeniden deneyin.")
    } else {
        // Yalnız uydu (GPS) açık: bina içinde çoğunlukla sonuç vermez.
        KonumHatasi(
            "Konum alınamadı. Telefon yalnız uydudan konum arıyor, bu bina içinde çalışmaz. " +
                "Konum ayarında “Yüksek doğruluk” (Wi-Fi ve mobil ağ) seçeneğini açın " +
                "ya da dışarıda deneyin.",
            ayarla = true,
        )
    }
