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
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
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
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.scale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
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
import java.util.concurrent.Executors
import kotlinx.coroutines.delay
import zxingcpp.BarcodeReader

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

    val dene: () -> Unit = { m.yenidenDene() }
    Box(Modifier.fillMaxSize().background(Renk.kamera)) {
        if (izinli) {
            Kamera(
                etkin = !m.mesgul && m.hata == null,
                okundu = { m.qrOkundu(yon, it) },
                acilamadi = {
                    kameraYok = true
                    m.tani("kamera-acilamadi")
                },
                kareler = { m.tani("kare-$it") },
                Modifier.fillMaxSize(),
            )
        }
        OkutOrtusu(
            yon, izinli, izinSoruldu = soruldu, mesgul = m.mesgul,
            hata = if (kameraYok) {
                "Kamera açılamadı. Kamerayı kullanan başka uygulamayı kapatıp yeniden deneyin."
            } else m.hata,
            konum = m.konumDurumu, konumAyari = m.konumAyari, gecikti = gecikti,
            vazgec = { m.anaEkran() },
            yenidenDene = dene.takeIf { m.hata != null },
            konumAyariniAc = { ctx.startActivity(Intent(Settings.ACTION_LOCATION_SOURCE_SETTINGS)) },
            izinVer = { izinIste.launch(IZINLER); izinli = hepsiVar() },
            telefonAyari = {
                ctx.startActivity(
                    Intent(
                        Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                        Uri.fromParts("package", ctx.packageName, null),
                    ),
                )
            },
        )
    }
}

/** Kameranın üstündeki yazılar, çerçeve ve düğmeler. */
@Composable
fun OkutOrtusu(
    yon: String,
    izinli: Boolean,
    izinSoruldu: Boolean,
    mesgul: Boolean,
    hata: String?,
    konum: String,
    konumAyari: Boolean,
    gecikti: Boolean,
    vazgec: () -> Unit,
    yenidenDene: (() -> Unit)?,
    konumAyariniAc: () -> Unit,
    izinVer: () -> Unit,
    telefonAyari: () -> Unit,
) = Column(Modifier.fillMaxSize()) {
    val perde = Color.Black.copy(alpha = 0.72f)
    Column(
        Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(perde, perde, Color.Transparent)))
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal))
            .padding(start = 22.dp, end = 22.dp, top = 6.dp, bottom = 30.dp),
    ) {
        TextButton(vazgec, Modifier.offset(x = (-12).dp).heightIn(min = 48.dp)) {
            Text("Vazgeç", color = Color.White, fontSize = 16.sp, fontWeight = FontWeight.Medium)
        }
        Text(
            if (yon == "GIRIS") "Mesaiye başlıyorsunuz" else "Mesaiyi bitiriyorsunuz",
            color = Color.White, fontSize = 26.sp, lineHeight = 32.sp, fontWeight = FontWeight.SemiBold,
        )
        if (izinli) {
            Text(
                if (gecikti && !mesgul && hata == null) {
                    "Okunmuyor mu? Telefonu 20–30 cm uzakta tutun, QR'ın tamamı çerçevede olsun."
                } else "Kapıdaki QR'ı çerçeveye getirin.",
                Modifier.padding(top = 4.dp), Color.White, fontSize = 16.sp, lineHeight = 22.sp,
            )
        }
    }
    BoxWithConstraints(Modifier.weight(1f).fillMaxWidth(), Alignment.Center) {
        if (izinli && hata == null) Cerceve(minOf(maxWidth - 80.dp, maxHeight - 12.dp, 270.dp))
    }
    Column(
        Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(Color.Transparent, perde)))
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Bottom + WindowInsetsSides.Horizontal))
            .padding(22.dp),
        Arrangement.spacedBy(12.dp),
    ) {
        when {
            !izinli && izinSoruldu -> {
                Text(
                    "QR okutmak için kamera, şirkette olduğunuzu anlamak için kesin konum izni gerekir. " +
                        "Konumunuz ERP'ye yalnız QR okuttuğunuzda gönderilir.",
                    color = Color.White, fontSize = 17.sp, lineHeight = 25.sp,
                )
                BuyukDugme("İzin ver", zemin = Color.White, yazi = Renk.yazi, tikla = izinVer)
                IkinciDugme("Telefon ayarlarını aç", telefonAyari)
            }
            hata != null -> {
                Text(
                    hata,
                    Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(16.dp)).padding(16.dp),
                    color = Renk.hata, fontSize = 16.sp, lineHeight = 23.sp,
                )
                if (yenidenDene != null) {
                    BuyukDugme("Yeniden dene", zemin = Color.White, yazi = Renk.yazi, tikla = yenidenDene)
                }
                if (konumAyari) IkinciDugme("Konum ayarını aç", konumAyariniAc)
            }
            izinli -> {
                Row(
                    Modifier.fillMaxWidth().background(Color(0xCC232A33), RoundedCornerShape(16.dp))
                        .padding(horizontal = 16.dp, vertical = 14.dp),
                    Arrangement.spacedBy(12.dp), Alignment.CenterVertically,
                ) {
                    val hazir = konum.startsWith("Konum hazır")
                    if (mesgul || !hazir && !konumAyari) {
                        CircularProgressIndicator(Modifier.size(18.dp), Color.White, strokeWidth = 2.dp)
                    } else {
                        Box(
                            Modifier.size(10.dp).background(
                                if (hazir) Color(0xFF7CE0A8) else Color(0xFFFFC778), CircleShape,
                            ),
                        )
                    }
                    Text(
                        if (mesgul) "QR okundu, kaydediliyor…" else konum.ifEmpty { "Konum aranıyor…" },
                        color = Color.White, fontSize = 15.sp, lineHeight = 21.sp,
                    )
                }
                if (konumAyari) IkinciDugme("Konum ayarını aç", konumAyariniAc)
            }
        }
    }
}

@Composable
private fun IkinciDugme(metin: String, tikla: () -> Unit) = OutlinedButton(
    tikla, Modifier.fillMaxWidth().heightIn(min = 56.dp), shape = RoundedCornerShape(18.dp),
    border = BorderStroke(1.5.dp, Color.White.copy(alpha = 0.6f)),
) { Text(metin, color = Color.White, fontSize = 17.sp, fontWeight = FontWeight.Medium) }

/** QR'ın geleceği yeri gösteren dört köşe. */
@Composable
private fun Cerceve(boy: Dp) = Box(
    Modifier.size(boy)
        .drawBehind {
            val kol = size.minDimension * 0.2f
            val yari = 20.dp.toPx()
            val kalem = Stroke(4.5.dp.toPx(), cap = StrokeCap.Round)
            for (sx in listOf(1f, -1f)) for (sy in listOf(1f, -1f)) {
                scale(sx, sy) {
                    val yol = Path().apply {
                        moveTo(0f, kol)
                        lineTo(0f, yari)
                        quadraticTo(0f, 0f, yari, 0f)
                        lineTo(kol, 0f)
                    }
                    drawPath(yol, Color.White, style = kalem)
                }
            }
        },
)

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
