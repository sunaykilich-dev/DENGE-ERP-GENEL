package tr.com.denge.mesai

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.provider.Settings
import android.util.Size
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageAnalysis
import androidx.camera.core.ImageProxy
import androidx.camera.core.resolutionselector.ResolutionSelector
import androidx.camera.core.resolutionselector.ResolutionStrategy
import androidx.camera.view.LifecycleCameraController
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.google.android.gms.common.api.ResolvableApiException
import com.google.zxing.BinaryBitmap
import com.google.zxing.DecodeHintType
import com.google.zxing.LuminanceSource
import com.google.zxing.PlanarYUVLuminanceSource
import com.google.zxing.ReaderException
import com.google.zxing.common.HybridBinarizer
import com.google.zxing.qrcode.QRCodeReader
import kotlinx.coroutines.delay
import zxingcpp.BarcodeReader
import java.util.concurrent.Executors

private val IZINLER = arrayOf(
    Manifest.permission.CAMERA,
    Manifest.permission.ACCESS_FINE_LOCATION,
    Manifest.permission.ACCESS_COARSE_LOCATION,
)

fun okutmaIzinleriVar(ctx: Context) = konumIzniVar(ctx) &&
    ctx.checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED

/** Makine koduyla çalışan hızlı çözücü; cihazda yüklenemezse null döner, yedek kullanılır. */
private fun hizliCozucu(): BarcodeReader? = try {
    BarcodeReader(
        BarcodeReader.Options(
            formats = setOf(BarcodeReader.Format.QR_CODE),
            tryHarder = true, tryRotate = false, tryInvert = true, tryDownscale = true,
        ),
    )
} catch (_: LinkageError) {
    null
}

/** Parlaklık karesinden QR metnini çözer; koyu zemine açık basılmış QR'ı da dener. */
class QrCozucu {
    private val okuyucu = QRCodeReader()
    private var sayac = 0

    /**
     * Her karede hızlı deneme; her üçüncü karede ayrıca ağır deneme (küçük QR, ters renk).
     * Zayıf işlemcili el terminalinde kareler birikmesin diye ayrıldı.
     */
    fun kare(kaynak: LuminanceSource): String? =
        dene(kaynak, false) ?: if (++sayac % 3 == 0) coz(kaynak) else null

    fun coz(kaynak: LuminanceSource): String? = dene(kaynak, true) ?: dene(kaynak.invert(), true)

    private fun dene(k: LuminanceSource, agir: Boolean): String? = try {
        val ipucu = if (agir) mapOf(DecodeHintType.TRY_HARDER to true) else emptyMap()
        okuyucu.decode(BinaryBitmap(HybridBinarizer(k)), ipucu).text
    } catch (_: ReaderException) {
        null
    } finally {
        okuyucu.reset()
    }
}

private fun parlaklik(kare: ImageProxy): LuminanceSource {
    val d = kare.planes[0]
    d.buffer.rewind()
    val veri = ByteArray(d.buffer.remaining()).also { d.buffer.get(it) }
    return parlaklik(veri, d.rowStride, kare.width, kare.height)
}

fun parlaklik(veri: ByteArray, satirAdimi: Int, en: Int, boy: Int): LuminanceSource {
    // Son satır, satır adımından kısa gelebilir; kaynak tam satır bekler.
    val tam = if (veri.size < satirAdimi * boy) veri.copyOf(satirAdimi * boy) else veri
    return PlanarYUVLuminanceSource(tam, satirAdimi, boy, 0, 0, en, boy, false)
}

@Composable
fun OkutEkrani(m: MesaiModel, yon: String) {
    val ctx = LocalContext.current
    fun var_(izin: String) = ctx.checkSelfPermission(izin) == PackageManager.PERMISSION_GRANTED
    fun hepsiVar() = okutmaIzinleriVar(ctx)
    var izinli by remember { mutableStateOf(hepsiVar()) }
    var soruldu by remember { mutableStateOf(false) }
    val izinIste = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) {
        izinli = hepsiVar()
        soruldu = true
        if (izinli) m.konumuTazele()
    }
    val ayarIste = rememberLauncherForActivityResult(
        ActivityResultContracts.StartIntentSenderForResult(),
    ) {
        m.tani("google-ayar-yanit-${it.resultCode}")
        m.konumuTazele()
    }
    var kameraYok by remember { mutableStateOf(false) }
    var gecikti by remember { mutableStateOf(false) }
    LaunchedEffect(izinli) {
        delay(10_000)
        gecikti = izinli
    }
    LaunchedEffect(izinli) {
        val izinler = IZINLER.joinToString("") { if (var_(it)) "1" else "0" }
        m.tani("okut-ekrani-izin-$izinler-android${Build.VERSION.SDK_INT}-${Build.MODEL}")
        if (!izinli) {
            izinIste.launch(IZINLER)
        } else if (googleVarMi(ctx)) {
            konumAyariDenetimi(ctx).addOnCompleteListener { s ->
                val soru = s.exception as? ResolvableApiException
                m.tani("google-ayar-" + if (s.isSuccessful) "tamam" else if (soru != null) "soruluyor" else "yok")
                if (soru != null) {
                    ayarIste.launch(IntentSenderRequest.Builder(soru.resolution).build())
                }
            }
        }
    }

    Column(
        Modifier.fillMaxSize().padding(24.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Text(
            if (yon == "GIRIS") "Mesaiye başlıyorsunuz" else "Mesaiyi bitiriyorsunuz",
            fontSize = 24.sp, fontWeight = FontWeight.SemiBold,
        )
        if (izinli) {
            Text("Kapıdaki QR'ı çerçeveye getirin.")
            Kamera(
                etkin = !m.mesgul && m.hata == null,
                okundu = { m.qrOkundu(yon, it) },
                acilamadi = {
                    kameraYok = true
                    m.tani("kamera-acilamadi")
                },
                kareler = { m.tani("kare-$it") },
                Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(16.dp))
                    .background(Color.Black),
            )
            if (m.mesgul) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
                    Text("QR okundu, konumunuz alınıyor…")
                }
            }
            Text(
                m.konumDurumu,
                color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp,
            )
            if (m.konumAyari) {
                OutlinedButton({
                    ctx.startActivity(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS))
                }) { Text("Konum ayarını aç") }
            }
            if (kameraYok) HataMetni("Kamera açılamadı. Kamerayı kullanan başka uygulamayı kapatıp yeniden deneyin.")
            if (gecikti && !m.mesgul && m.hata == null) {
                Text("QR okunamıyor mu? Telefonu 20–30 cm uzakta tutun, QR'ın tamamı çerçevede olsun.")
            }
            HataMetni(m.hata)
            if (m.hata != null) Button({ m.yenidenDene() }) { Text("Yeniden dene") }
        } else if (soruldu) {
            Text(
                "QR okutmak için kamera, şirkette olduğunuzu anlamak için kesin konum izni gerekir. " +
                    "Konumunuz ERP'ye yalnız QR okuttuğunuzda gönderilir.",
            )
            Button({ izinIste.launch(IZINLER); izinli = hepsiVar() }) { Text("İzin ver") }
            OutlinedButton({
                ctx.startActivity(
                    Intent(
                        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.fromParts("package", ctx.packageName, null),
                    ),
                )
            }) { Text("Telefon ayarlarını aç") }
        }
        TextButton({ m.anaEkran() }) {
            Text("Vazgeç", color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun Kamera(
    etkin: Boolean,
    okundu: (String) -> Unit,
    acilamadi: () -> Unit,
    kareler: (String) -> Unit,
    modifier: Modifier,
) {
    val ctx = LocalContext.current
    val yasam = LocalLifecycleOwner.current
    val isci = remember { Executors.newSingleThreadExecutor() }
    val kontrol = remember {
        LifecycleCameraController(ctx).apply {
            cameraSelector = CameraSelector.DEFAULT_BACK_CAMERA
            setEnabledUseCases(LifecycleCameraController.IMAGE_ANALYSIS)
            imageAnalysisBackpressureStrategy = ImageAnalysis.STRATEGY_KEEP_ONLY_LATEST
            // Varsayılan 640×480, uzaktaki ya da ekrandaki QR için kaba kalıyor.
            imageAnalysisResolutionSelector = ResolutionSelector.Builder().setResolutionStrategy(
                ResolutionStrategy(
                    Size(1280, 720), ResolutionStrategy.FALLBACK_RULE_CLOSEST_HIGHER_THEN_LOWER,
                ),
            ).build()
        }
    }
    DisposableEffect(Unit) {
        kontrol.initializationFuture.addListener({
            // Kamera açılamazsa siyah ekran yerine nedeni söylenir.
            val acildi = runCatching {
                kontrol.initializationFuture.get()
                kontrol.hasCamera(CameraSelector.DEFAULT_BACK_CAMERA)
            }.getOrDefault(false)
            if (!acildi) acilamadi()
        }, ctx.mainExecutor)
        kontrol.bindToLifecycle(yasam)
        onDispose {
            kontrol.unbind()
            isci.shutdown()
        }
    }
    DisposableEffect(etkin) {
        if (etkin) {
            val hizli = hizliCozucu()
            val yedek = QrCozucu()
            val basladi = SystemClock.elapsedRealtime()
            var ilkKare = 0L
            var cozmeMs = 0L
            var bitti = false
            var sayi = 0
            kontrol.setImageAnalysisAnalyzer(isci) { kare ->
                // 1., 50., 200. … kare: kamera görüntü veriyor mu, hangi boyda?
                val t = SystemClock.elapsedRealtime()
                if (++sayi == 1) ilkKare = t - basladi
                if (sayi == 1 || sayi == 50 || sayi % 200 == 0) {
                    val bilgi = "$sayi-${kare.width}x${kare.height}-hizli${if (hizli != null) 1 else 0}"
                    ctx.mainExecutor.execute { kareler(bilgi) }
                }
                var kim = "hizli"
                val metin = kare.use {
                    if (bitti) return@use null
                    if (hizli == null) {
                        kim = "yedek"
                        return@use yedek.kare(parlaklik(it))
                    }
                    hizli.read(it).firstNotNullOfOrNull { r -> r.text?.takeIf(String::isNotEmpty) }
                        // Hızlısı okuyamıyorsa ara sıra ötekine de sorulur.
                        ?: if (sayi % 30 == 0) {
                            kim = "yedek"
                            yedek.coz(parlaklik(it))
                        } else null
                }
                cozmeMs += SystemClock.elapsedRealtime() - t
                if (metin != null) {
                    bitti = true
                    // Kameranın açılması mı, QR'ın okunması mı bekletti?
                    val bilgi = "okudu-$kim-ilkkare${ilkKare}ms-$sayi.karede-karebasi${cozmeMs / sayi}ms"
                    ctx.mainExecutor.execute {
                        okundu(metin)
                        kareler(bilgi)
                    }
                }
            }
        }
        onDispose { kontrol.clearImageAnalysisAnalyzer() }
    }
    AndroidView({ 
        PreviewView(it).apply {
            // Kırpılmış çerçevede SurfaceView bazı telefonlarda siyah kalıyor.
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
            controller = kontrol
        }
     }, modifier)
}
