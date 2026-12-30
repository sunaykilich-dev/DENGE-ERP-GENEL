package tr.com.denge.mesai

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import java.time.LocalDate
import java.time.format.DateTimeFormatter
import java.util.Locale

private val TR: Locale = Locale.forLanguageTag("tr-TR")
private val GUN_BICIMI = DateTimeFormatter.ofPattern("d MMMM EEEE", TR)
private val KIRMIZI = Color(0xFFAA0808)
private val YESIL = Color(0xFF256F3A)
private val TURUNCU = Color(0xFFA45D00)

@Composable
private fun Sayfa(icerik: @Composable ColumnScope.() -> Unit) = Column(
    Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(24.dp),
    verticalArrangement = Arrangement.spacedBy(16.dp),
    content = icerik,
)

@Composable
private fun Baslik(metin: String) =
    Text(metin, fontSize = 24.sp, fontWeight = FontWeight.SemiBold)

@Composable
fun HataMetni(hata: String?) {
    if (hata != null) Text(hata, color = MaterialTheme.colorScheme.error)
}

@Composable
private fun BuyukDugme(
    metin: String,
    mesgul: Boolean,
    etkin: Boolean = true,
    renk: Color = MaterialTheme.colorScheme.primary,
    tikla: () -> Unit,
) = Button(
    onClick = tikla,
    enabled = etkin && !mesgul,
    shape = RoundedCornerShape(12.dp),
    colors = ButtonDefaults.buttonColors(containerColor = renk),
    modifier = Modifier.fillMaxWidth().height(60.dp),
) {
    if (mesgul) {
        CircularProgressIndicator(Modifier.size(24.dp), strokeWidth = 2.dp)
    } else {
        Text(metin, fontSize = 18.sp)
    }
}

@Composable
fun GirisEkrani(m: MesaiModel) = Sayfa {
    var adres by rememberSaveable { mutableStateOf(m.kayitliAdres) }
    var kullanici by rememberSaveable { mutableStateOf("") }
    // Parola bilerek rememberSaveable değil: diske yazılmasın.
    var parola by remember { mutableStateOf("") }
    Spacer(Modifier.height(24.dp))
    Baslik("Denge Mesai")
    Text(
        "ERP kullanıcı adınız ve parolanızla bir kez giriş yapın.",
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    if (BuildConfig.ERP_ADRESI.isEmpty()) {
        OutlinedTextField(
            adres, { adres = it }, Modifier.fillMaxWidth(), singleLine = true,
            label = { Text("ERP adresi") }, placeholder = { Text("erp.sirket.com.tr") },
            keyboardOptions = KeyboardOptions(
                keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next,
            ),
        )
    }
    OutlinedTextField(
        kullanici, { kullanici = it }, Modifier.fillMaxWidth(), singleLine = true,
        label = { Text("Kullanıcı adı") },
        keyboardOptions = KeyboardOptions(
            keyboardType = KeyboardType.Ascii, autoCorrectEnabled = false, imeAction = ImeAction.Next,
        ),
    )
    OutlinedTextField(
        parola, { parola = it }, Modifier.fillMaxWidth(), singleLine = true,
        label = { Text("Parola") }, visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(
            keyboardType = KeyboardType.Password, imeAction = ImeAction.Done,
        ),
    )
    HataMetni(m.hata)
    BuyukDugme("Giriş yap", m.mesgul, kullanici.isNotBlank() && parola.isNotEmpty()) {
        m.girisYap(adres, kullanici, parola)
    }
}

@Composable
fun KodEkrani(m: MesaiModel, bekleyenJeton: String) = Sayfa {
    var kod by remember { mutableStateOf("") }
    Baslik("Doğrulama kodu")
    Text("Doğrulama uygulamanızdaki 6 haneli kodu girin.")
    OutlinedTextField(
        kod, { kod = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("Kod") },
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
    )
    HataMetni(m.hata)
    BuyukDugme("Devam et", m.mesgul, kod.isNotBlank()) { m.koduGonder(bekleyenJeton, kod) }
    TextButton({ m.anaEkran() }) { Text("Vazgeç") }
}

@Composable
fun AnaEkran(m: MesaiModel) = Sayfa {
    val b = m.bugun
    Baslik("Merhaba, ${m.ad.substringBefore(' ')}")
    Text(LocalDate.now().format(GUN_BICIMI), color = MaterialTheme.colorScheme.onSurfaceVariant)
    HataMetni(m.hata)
    when {
        b == null && m.mesgul -> CircularProgressIndicator()
        b == null -> OutlinedButton({ m.yenile() }) { Text("Yeniden dene") }
        !b.takipEdilir -> Text("Hesabınız mesai takibinde değil. İnsan Kaynakları ile görüşün.")
        else -> {
            val giris = b.sonrakiYon == "GIRIS"
            BuyukDugme(
                if (giris) "Mesaiye başla · QR okut" else "Mesaiyi bitir · QR okut",
                m.mesgul,
                renk = if (giris) MaterialTheme.colorScheme.primary else KIRMIZI,
            ) { m.okutmayaBasla() }
            Card(
                Modifier.fillMaxWidth(),
                colors = CardDefaults.cardColors(containerColor = Color.White),
            ) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Bugün", fontWeight = FontWeight.SemiBold)
                    if (b.kayitlar.isEmpty()) {
                        Text("Henüz kayıt yok.", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    b.kayitlar.forEach { k ->
                        Text(
                            listOfNotNull(
                                k.saat, k.yonAdi, k.kapi, if (k.disarida) "şirket dışı" else null,
                            ).joinToString(" · "),
                        )
                    }
                }
            }
        }
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        TextButton({ m.ayiAc() }, enabled = !m.mesgul) { Text("Bu ayki kayıtlarım") }
        TextButton({ m.cikisYap() }, enabled = !m.mesgul) { Text("Oturumu kapat") }
    }
    Text(
        "${m.kayitliAdres} · sürüm ${BuildConfig.VERSION_NAME}",
        color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 12.sp,
    )
}

@Composable
fun AydinlatmaEkrani(m: MesaiModel, metin: String) = Sayfa {
    Baslik("Kişisel verileriniz hakkında")
    Text(metin, lineHeight = 22.sp)
    HataMetni(m.hata)
    BuyukDugme("Okudum", m.mesgul) { m.aydinlatmaOkudum() }
    TextButton({ m.anaEkran() }) { Text("Vazgeç") }
}

@Composable
fun SonucEkrani(m: MesaiModel, k: Kayit) = Column(
    Modifier.fillMaxSize().padding(24.dp),
    verticalArrangement = Arrangement.spacedBy(12.dp, Alignment.CenterVertically),
    horizontalAlignment = Alignment.CenterHorizontally,
) {
    Text("✓", fontSize = 72.sp, color = YESIL)
    Text("${k.yonAdi} kaydedildi", fontSize = 26.sp, fontWeight = FontWeight.SemiBold)
    Text(k.saat, fontSize = 40.sp)
    if (k.kapi != null) Text(k.kapi, color = MaterialTheme.colorScheme.onSurfaceVariant)
    if (k.disarida) {
        Text(
            "Konumunuz şirket dışında göründü; kayıt böyle işaretlendi.",
            color = TURUNCU, textAlign = TextAlign.Center,
        )
    }
    Spacer(Modifier.height(16.dp))
    BuyukDugme("Tamam", false) { m.anaEkran() }
}

@Composable
fun AyEkrani(m: MesaiModel, gunler: List<Gun>) = Column(Modifier.fillMaxSize().padding(24.dp)) {
    Baslik("Bu ayki kayıtlarım")
    if (gunler.isEmpty()) Text("Bu ay kayıt yok.", Modifier.padding(top = 16.dp))
    LazyColumn(Modifier.weight(1f).padding(top = 8.dp)) {
        items(gunler, key = { it.gun }) { g ->
            Column(Modifier.fillMaxWidth().padding(vertical = 12.dp)) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(LocalDate.parse(g.gun).format(GUN_BICIMI), fontWeight = FontWeight.Medium)
                    Text("${g.giris ?: "–"} / ${g.cikis ?: "–"}")
                }
                Text(g.durum, color = MaterialTheme.colorScheme.onSurfaceVariant, fontSize = 14.sp)
            }
            HorizontalDivider()
        }
    }
    OutlinedButton({ m.anaEkran() }, Modifier.fillMaxWidth()) { Text("Geri") }
}
