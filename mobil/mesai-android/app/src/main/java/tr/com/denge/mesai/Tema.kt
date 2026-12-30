package tr.com.denge.mesai

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp

/** Renkler: Denge mavisi ve ona yakın soğuk griler (onaylı "Açık" görünüm). */
object Renk {
    val zemin = Color(0xFFF3F6FA)
    val kutu = Color.White
    val yazi = Color(0xFF14233A)
    val ikinci = Color(0xFF566579)
    val cizgi = Color(0xFFDCE3EC)
    val ray = Color(0xFFDFE6EF)
    val marka = Color(0xFF1F5092)
    val tamam = Color(0xFF1F6B4D)
    val disarida = Color(0xFF8A4B00)
    val uyari = Color(0xFF9A5400)
    val uyariZemin = Color(0xFFFCEFD9)
    val hata = Color(0xFFAA0808)
    val hataZemin = Color(0xFFFBE9E9)
    val kamera = Color(0xFF12161C)
}

val Archivo = FontFamily(
    Font(R.font.archivo_normal, FontWeight.Normal),
    Font(R.font.archivo_orta, FontWeight.Medium),
    Font(R.font.archivo_kalin, FontWeight.SemiBold),
)

/** Büyük saatler: dar kesim, rakamlar eşit genişlikte. */
fun rakam(boy: Int) = TextStyle(
    fontFamily = FontFamily(Font(R.font.archivo_dar, FontWeight.SemiBold)),
    fontWeight = FontWeight.SemiBold,
    fontSize = boy.sp,
    lineHeight = (boy * 1.05).sp,
    letterSpacing = (-0.02).em,
    fontFeatureSettings = "tnum",
)

private val renkler = lightColorScheme(
    primary = Renk.marka,
    onPrimary = Color.White,
    secondary = Renk.yazi,
    background = Renk.zemin,
    onBackground = Renk.yazi,
    surface = Renk.zemin,
    onSurface = Renk.yazi,
    onSurfaceVariant = Renk.ikinci,
    surfaceContainer = Renk.kutu,
    outline = Color(0xFFB4C0CF),
    outlineVariant = Renk.cizgi,
    error = Renk.hata,
)

@Composable
fun MesaiTemasi(icerik: @Composable () -> Unit) {
    val t = Typography()
    MaterialTheme(
        colorScheme = renkler,
        typography = Typography(
            bodyLarge = t.bodyLarge.copy(fontFamily = Archivo, letterSpacing = 0.em),
            bodyMedium = t.bodyMedium.copy(fontFamily = Archivo, letterSpacing = 0.em),
            bodySmall = t.bodySmall.copy(fontFamily = Archivo, letterSpacing = 0.em),
            labelLarge = t.labelLarge.copy(fontFamily = Archivo, letterSpacing = 0.em),
        ),
        content = icerik,
    )
}
