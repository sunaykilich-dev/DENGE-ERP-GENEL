package tr.com.denge.mesai

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle

private val renkler = lightColorScheme(
    primary = Color(0xFF0064D9),
    onPrimary = Color.White,
    secondary = Color(0xFF1D2D3E),
    background = Color(0xFFF5F6F7),
    surface = Color(0xFFF5F6F7),
    onSurface = Color(0xFF1D2D3E),
    onSurfaceVariant = Color(0xFF556B82),
    error = Color(0xFFAA0808),
)

class MainActivity : ComponentActivity() {
    private val m: MesaiModel by viewModels()

    override fun onStart() {
        super.onStart()
        m.oneGeldi()
    }

    override fun onStop() {
        super.onStop()
        m.arkayaGecti()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // Zemin her zaman açık renk; koyu temalı telefonda da simgeler koyu kalsın.
        val seffaf = android.graphics.Color.TRANSPARENT
        enableEdgeToEdge(SystemBarStyle.light(seffaf, seffaf), SystemBarStyle.light(seffaf, seffaf))
        setContent {
            MaterialTheme(colorScheme = renkler) {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                    val e = m.ekran
                    // Uygulama ertesi gün arka plandan dönerse dünün durumu görünmesin.
                    val yasam = LocalLifecycleOwner.current
                    LaunchedEffect(yasam, e is Ekran.Ana) {
                        if (e is Ekran.Ana) {
                            yasam.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) { m.yenile() }
                        }
                    }
                    val konumGerek = e is Ekran.Ana || e is Ekran.Okut
                    LaunchedEffect(yasam, konumGerek, m.konumTuru) {
                        if (konumGerek) {
                            yasam.lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
                                m.konumuHazirTut()
                            }
                        }
                    }
                    BackHandler(enabled = e !is Ekran.Ana && e !is Ekran.Giris) { m.anaEkran() }
                    Box(Modifier.safeDrawingPadding()) {
                        when (e) {
                            Ekran.Giris -> GirisEkrani(m)
                            is Ekran.Kod -> KodEkrani(m, e.bekleyenJeton)
                            Ekran.Ana -> AnaEkran(m)
                            is Ekran.Aydinlatma -> AydinlatmaEkrani(m, e.metin)
                            is Ekran.Okut -> OkutEkrani(m, e.yon)
                            is Ekran.Sonuc -> SonucEkrani(m, e.kayit)
                            is Ekran.Ay -> AyEkrani(m, e.gunler)
                        }
                    }
                }
            }
        }
    }
}
