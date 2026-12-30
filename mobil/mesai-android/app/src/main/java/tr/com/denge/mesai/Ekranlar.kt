package tr.com.denge.mesai

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

private val GUN_BICIMI = DateTimeFormatter.ofPattern("d MMMM EEEE", TR)
private val SAAT_BICIMI = DateTimeFormatter.ofPattern("HH:mm", TR)
private val AY_BICIMI = DateTimeFormatter.ofPattern("LLLL yyyy", TR)
private val KISA_GUN = DateTimeFormatter.ofPattern("EEE", TR)

/** Kaydırılabilir sayfa; [alt] kısmı yer varsa ekranın altına yapışır. */
@Composable
private fun Sayfa(
    alt: @Composable ColumnScope.() -> Unit = {},
    ust: @Composable ColumnScope.() -> Unit,
) = BoxWithConstraints(Modifier.fillMaxSize().safeDrawingPadding()) {
    val boy = maxHeight
    Column(
        Modifier.fillMaxWidth().verticalScroll(rememberScrollState())
            .heightIn(min = boy).padding(horizontal = 22.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.SpaceBetween,
    ) {
        Column(Modifier.fillMaxWidth(), content = ust)
        Column(
            Modifier.fillMaxWidth().padding(top = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally, content = alt,
        )
    }
}

@Composable
fun Logo(en: Dp, renk: Color? = null) = Image(
    painterResource(R.drawable.logo), "Denge",
    Modifier.width(en).height(en * 0.4716f),
    colorFilter = renk?.let { ColorFilter.tint(it) },
)

@Composable
private fun Baslik(metin: String) =
    Text(metin, fontSize = 27.sp, lineHeight = 32.sp, fontWeight = FontWeight.SemiBold)

@Composable
private fun Aciklama(metin: String) = Text(
    metin, Modifier.padding(top = 8.dp), color = Renk.ikinci, fontSize = 16.sp, lineHeight = 23.sp,
)

@Composable
fun HataKutusu(hata: String?) {
    if (hata == null) return
    Text(
        hata,
        Modifier.fillMaxWidth().padding(top = 16.dp).background(Renk.hataZemin, RoundedCornerShape(14.dp))
            .padding(horizontal = 14.dp, vertical = 12.dp),
        color = Renk.hata, fontSize = 15.sp, lineHeight = 21.sp,
    )
}

@Composable
fun BuyukDugme(
    metin: String,
    mesgul: Boolean = false,
    etkin: Boolean = true,
    zemin: Color = Renk.marka,
    yazi: Color = Color.White,
    qr: Boolean = false,
    tikla: () -> Unit,
) = Button(
    onClick = tikla,
    enabled = etkin && !mesgul,
    shape = RoundedCornerShape(18.dp),
    colors = ButtonDefaults.buttonColors(
        containerColor = zemin, contentColor = yazi,
        disabledContainerColor = if (mesgul) zemin else Renk.ray,
        disabledContentColor = if (mesgul) yazi else Renk.ikinci,
    ),
    modifier = Modifier.fillMaxWidth().heightIn(min = 64.dp),
) {
    if (mesgul) {
        CircularProgressIndicator(Modifier.size(24.dp), color = yazi, strokeWidth = 2.5.dp)
    } else {
        if (qr) {
            QrSimgesi(yazi)
            Spacer(Modifier.width(12.dp))
        }
        Text(metin, fontSize = 19.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun QrSimgesi(renk: Color) = Box(
    Modifier.size(24.dp).drawBehind {
        val b = size.width / 24f
        val yol = Path().apply {
            for ((x, y) in listOf(1f to 1f, -1f to 1f, -1f to -1f, 1f to -1f)) {
                fun n(dx: Float, dy: Float) = Offset((12 - x * dx) * b, (12 - y * dy) * b)
                n(8f, 4f).let { moveTo(it.x, it.y) }
                n(8f, 8f).let { lineTo(it.x, it.y) }
                n(4f, 8f).let { lineTo(it.x, it.y) }
            }
            moveTo(7 * b, 12 * b)
            lineTo(17 * b, 12 * b)
        }
        drawPath(yol, renk, style = Stroke(2.3f * b, cap = StrokeCap.Round, join = StrokeJoin.Round))
    },
)

/** Mesai saatleri boyunca dolan çubuk; [simdi] verilirse o ana bir işaret konur. */
@Composable
private fun GunCubugu(bas: Float, son: Float, simdi: Float?, boy: Dp, modifier: Modifier = Modifier) = Box(
    modifier.fillMaxWidth().height(boy).drawBehind {
        val yari = CornerRadius(size.height / 2)
        drawRoundRect(Renk.ray, cornerRadius = yari)
        if (son > bas) {
            drawRoundRect(
                Renk.marka, Offset(size.width * bas, 0f),
                Size((size.width * (son - bas)).coerceAtLeast(size.height), size.height), yari,
            )
        }
        if (simdi != null) {
            val en = 3.dp.toPx()
            val pay = 5.dp.toPx()
            val x = (size.width * simdi - en / 2).coerceIn(0f, size.width - en)
            drawRect(Renk.zemin, Offset(x - en, -pay), Size(en * 3, size.height + 2 * pay))
            drawRoundRect(
                Renk.yazi, Offset(x, -pay), Size(en, size.height + 2 * pay), CornerRadius(en / 2),
            )
        }
    },
)

// ---- Giriş

@Composable
private fun Alan(
    deger: String,
    degisti: (String) -> Unit,
    ad: String,
    klavye: KeyboardOptions,
    eylem: KeyboardActions = KeyboardActions.Default,
    gizle: Boolean = false,
    sag: (@Composable () -> Unit)? = null,
) = OutlinedTextField(
    deger, degisti, Modifier.fillMaxWidth().padding(top = 12.dp), singleLine = true,
    label = { Text(ad) }, keyboardOptions = klavye, keyboardActions = eylem, trailingIcon = sag,
    visualTransformation = if (gizle) PasswordVisualTransformation() else VisualTransformation.None,
    shape = RoundedCornerShape(14.dp),
    colors = OutlinedTextFieldDefaults.colors(
        unfocusedContainerColor = Renk.kutu, focusedContainerColor = Renk.kutu,
    ),
)

@Composable
fun GirisEkrani(m: MesaiModel) = GirisIcerik(m.kayitliAdres, m.mesgul, m.hata, m::girisYap)

@Composable
fun GirisIcerik(
    kayitliAdres: String, mesgul: Boolean, hata: String?, girisYap: (String, String, String) -> Unit,
) {
    var adres by rememberSaveable { mutableStateOf(kayitliAdres) }
    var kullanici by rememberSaveable { mutableStateOf("") }
    // Parola bilerek rememberSaveable değil: diske yazılmasın.
    var parola by remember { mutableStateOf("") }
    var acik by remember { mutableStateOf(false) }
    val hazir = kullanici.isNotBlank() && parola.isNotEmpty()
    Sayfa(alt = {
        BuyukDugme("Giriş yap", mesgul, hazir) { girisYap(adres, kullanici, parola) }
    }) {
        Spacer(Modifier.height(28.dp))
        Logo(92.dp)
        Spacer(Modifier.height(26.dp))
        Text("Denge Mesai", fontSize = 32.sp, lineHeight = 38.sp, fontWeight = FontWeight.SemiBold)
        Aciklama("ERP kullanıcı adınız ve parolanızla bir kez girin.")
        Spacer(Modifier.height(12.dp))
        if (BuildConfig.ERP_ADRESI.isEmpty()) {
            Alan(
                adres, { adres = it }, "ERP adresi",
                KeyboardOptions(keyboardType = KeyboardType.Uri, imeAction = ImeAction.Next),
            )
        }
        Alan(
            kullanici, { kullanici = it }, "Kullanıcı adı",
            KeyboardOptions(
                keyboardType = KeyboardType.Ascii, autoCorrectEnabled = false, imeAction = ImeAction.Next,
            ),
        )
        Alan(
            parola, { parola = it }, "Parola",
            KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
            KeyboardActions(onDone = { if (hazir && !mesgul) girisYap(adres, kullanici, parola) }),
            gizle = !acik,
            sag = { TextButton({ acik = !acik }) { Text(if (acik) "Gizle" else "Göster") } },
        )
        HataKutusu(hata)
    }
}

@Composable
fun KodEkrani(m: MesaiModel, bekleyenJeton: String) {
    var kod by remember { mutableStateOf("") }
    Sayfa(alt = {
        BuyukDugme("Devam et", m.mesgul, kod.isNotBlank()) { m.koduGonder(bekleyenJeton, kod) }
        AltBaglanti("Vazgeç") { m.anaEkran() }
    }) {
        Logo(44.dp)
        Spacer(Modifier.height(28.dp))
        Baslik("Doğrulama kodu")
        Aciklama("Doğrulama uygulamanızdaki 6 haneli kodu girin.")
        Alan(kod, { kod = it }, "Kod", KeyboardOptions(keyboardType = KeyboardType.Number))
        HataKutusu(m.hata)
    }
}

@Composable
private fun AltBaglanti(metin: String, etkin: Boolean = true, tikla: () -> Unit) =
    TextButton(tikla, Modifier.padding(top = 6.dp).heightIn(min = 48.dp), enabled = etkin) {
        Text(metin, fontSize = 16.sp, fontWeight = FontWeight.Medium)
    }

// ---- Ana ekran

@Composable
fun AnaEkran(m: MesaiModel) {
    var an by remember { mutableStateOf(LocalDateTime.now()) }
    LaunchedEffect(Unit) {
        while (true) {
            an = LocalDateTime.now()
            delay(60_000L - (an.second * 1_000L + an.nano / 1_000_000))
        }
    }
    AnaIcerik(
        m.ad, an, m.bugun, m.mesai, m.mesgul, m.hata, m.kayitliAdres,
        okut = m::okutmayaBasla, ay = m::ayiAc, yenile = { m.yenile() }, cikis = { m.cikisYap() },
    )
}

@Composable
private fun Hesap(ad: String, adres: String, cikis: () -> Unit) = Box {
    var acik by remember { mutableStateOf(false) }
    Box(
        Modifier.size(48.dp).clip(CircleShape).clickable { acik = true }
            .semantics { contentDescription = "Hesap" },
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier.size(38.dp).background(Renk.ray, CircleShape), contentAlignment = Alignment.Center,
        ) { Text(basHarfler(ad), color = Renk.marka, fontSize = 14.sp, fontWeight = FontWeight.SemiBold) }
    }
    DropdownMenu(acik, { acik = false }, containerColor = Renk.kutu, shape = RoundedCornerShape(16.dp)) {
        Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp)) {
            Text(ad, fontWeight = FontWeight.SemiBold)
            Text(
                "${adres.removePrefix("https://")}\nSürüm ${BuildConfig.VERSION_NAME}",
                Modifier.padding(top = 4.dp), color = Renk.ikinci, fontSize = 13.sp, lineHeight = 18.sp,
            )
        }
        HorizontalDivider(color = Renk.cizgi)
        DropdownMenuItem({ Text("Oturumu kapat", fontSize = 16.sp) }, { acik = false; cikis() })
    }
}

/** Büyük satır: bekleyende saat, mesaide geçen süre. */
@Composable
private fun BuyukSure(dk: Int) = Text(
    buildAnnotatedString {
        val birim = SpanStyle(fontSize = 28.sp, color = Renk.ikinci, letterSpacing = 0.sp)
        if (dk >= 60) {
            append("${dk / 60}")
            withStyle(birim) { append(" sa ") }
        }
        append("${dk % 60}")
        withStyle(birim) { append(" dk") }
    },
    style = rakam(74),
)

@Composable
fun AnaIcerik(
    ad: String,
    an: LocalDateTime,
    b: Bugun?,
    mesai: Mesai?,
    mesgul: Boolean,
    hata: String?,
    adres: String,
    okut: () -> Unit,
    ay: () -> Unit,
    yenile: () -> Unit,
    cikis: () -> Unit,
) {
    val simdi = an.hour * 60 + an.minute
    val mesaide = b?.sonrakiYon == "CIKIS"
    val girisDk = dakika(b?.ilkGiris)
    Sayfa(alt = {
        when {
            b == null -> BuyukDugme("Yeniden dene", mesgul) { yenile() }
            b.takipEdilir -> BuyukDugme(
                when {
                    mesaide -> "Mesaiyi bitir"
                    b.kayitlar.isEmpty() -> "Mesaiye başla"
                    else -> "Yeniden giriş yap"
                },
                mesgul, qr = true, tikla = okut,
            )
        }
        AltBaglanti("Bu ayki kayıtlarım", !mesgul, ay)
    }) {
        Row(
            Modifier.fillMaxWidth(), Arrangement.SpaceBetween, Alignment.CenterVertically,
        ) {
            Logo(50.dp)
            Hesap(ad, adres, cikis)
        }
        Text(
            an.format(GUN_BICIMI), Modifier.padding(top = 18.dp), color = Renk.ikinci, fontSize = 16.sp,
        )
        val bitti = b != null && !mesaide && b.kayitlar.isNotEmpty()
        when {
            mesaide && girisDk != null -> BuyukSure((simdi - girisDk).coerceAtLeast(0))
            bitti && b?.calisilanDk != null -> BuyukSure(b.calisilanDk)
            else -> Text(an.format(SAAT_BICIMI), style = rakam(74))
        }
        Text(
            buildAnnotatedString {
                val kalin = SpanStyle(color = Renk.yazi, fontWeight = FontWeight.SemiBold)
                when {
                    b == null -> append(if (mesgul) "Bugünkü durumunuz alınıyor…" else "Durumunuz alınamadı.")
                    !b.takipEdilir ->
                        append("Hesabınız mesai takibinde değil. İnsan Kaynakları ile görüşün.")
                    mesaide -> {
                        withStyle(kalin) { append("Mesaidesiniz.") }
                        if (b.ilkGiris != null) append(" Giriş saatiniz ${b.ilkGiris}.")
                    }
                    bitti -> {
                        withStyle(kalin) { append("Bugünkü mesainiz bitti.") }
                        if (b.sonCikis != null) append(" Çıkış saatiniz ${b.sonCikis}.")
                    }
                    else -> {
                        append("${selam(an.hour)} ${ad.substringBefore(' ')}. ")
                        withStyle(kalin) { append("Henüz giriş yapmadınız.") }
                    }
                }
            },
            Modifier.padding(top = 4.dp), color = Renk.ikinci, fontSize = 16.sp, lineHeight = 23.sp,
        )
        HataKutusu(hata)
        if (b?.takipEdilir == true && mesai != null) {
            val yer = oran(mesai, simdi)
            GunCubugu(
                bas = girisDk?.let { oran(mesai, it) } ?: 0f,
                son = when {
                    girisDk == null -> 0f
                    mesaide -> yer
                    else -> dakika(b.sonCikis)?.let { oran(mesai, it) } ?: 0f
                },
                simdi = yer, boy = 13.dp, modifier = Modifier.padding(top = 28.dp),
            )
            Row(Modifier.fillMaxWidth().padding(top = 11.dp), Arrangement.SpaceBetween) {
                Text(mesai.baslangic, color = Renk.ikinci, fontSize = 13.sp)
                Text(mesai.bitis, color = Renk.ikinci, fontSize = 13.sp)
            }
        }
        if (!b?.kayitlar.isNullOrEmpty()) {
            Spacer(Modifier.height(18.dp))
            HorizontalDivider(color = Renk.cizgi)
            b?.kayitlar?.forEach { k ->
                Row(
                    Modifier.fillMaxWidth().padding(vertical = 12.dp),
                    Arrangement.spacedBy(14.dp), Alignment.CenterVertically,
                ) {
                    Text(k.saat, fontWeight = FontWeight.SemiBold)
                    Text(k.yonAdi)
                    if (k.disarida) Etiket("Şirket dışı")
                    Text(
                        k.kapi.orEmpty(), Modifier.weight(1f), color = Renk.ikinci, fontSize = 14.sp,
                        textAlign = TextAlign.End, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    )
                }
                HorizontalDivider(color = Renk.cizgi)
            }
        }
    }
}

@Composable
private fun Etiket(metin: String, uyari: Boolean = true) = Text(
    metin,
    Modifier.background(if (uyari) Renk.uyariZemin else Renk.ray, RoundedCornerShape(7.dp))
        .padding(horizontal = 7.dp, vertical = 2.dp),
    color = if (uyari) Renk.uyari else Renk.ikinci, fontSize = 13.sp, fontWeight = FontWeight.SemiBold,
)

// ---- Aydınlatma metni

@Composable
fun AydinlatmaEkrani(m: MesaiModel, metin: String) = Sayfa(alt = {
    BuyukDugme("Okudum", m.mesgul) { m.aydinlatmaOkudum() }
    AltBaglanti("Vazgeç") { m.anaEkran() }
}) {
    Logo(50.dp)
    Spacer(Modifier.height(24.dp))
    Baslik("Kişisel verileriniz hakkında")
    Text(metin, Modifier.padding(top = 14.dp), fontSize = 16.sp, lineHeight = 24.sp)
    HataKutusu(m.hata)
}

// ---- Kayıt sonucu

@Composable
fun SonucEkrani(k: Kayit, tamam: () -> Unit) {
    val titresim = LocalHapticFeedback.current
    LaunchedEffect(k) { titresim.performHapticFeedback(HapticFeedbackType.LongPress) }
    Column(
        Modifier.fillMaxSize().background(if (k.disarida) Renk.disarida else Renk.tamam)
            .safeDrawingPadding().padding(horizontal = 22.dp, vertical = 20.dp),
    ) {
        Logo(50.dp, Color.White)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            Text(
                "${k.yonAdi} kaydedildi", Modifier.padding(top = 30.dp), Color.White,
                fontSize = 28.sp, lineHeight = 34.sp, fontWeight = FontWeight.SemiBold,
            )
            Text(k.saat, color = Color.White, style = rakam(116))
            if (k.kapi != null) {
                Text(k.kapi, Modifier.padding(top = 10.dp), Color.White, fontSize = 18.sp)
            }
            if (k.disarida) {
                Text(
                    "Konumunuz şirket dışında göründü, kayıt böyle işaretlendi.",
                    Modifier.padding(top = 6.dp), Color.White, fontSize = 18.sp, lineHeight = 26.sp,
                )
            }
        }
        BuyukDugme("Tamam", zemin = Color.White, yazi = Renk.yazi, tikla = tamam)
    }
}

// ---- Aylık kayıtlar

@Composable
fun AyEkrani(ay: AyOzeti, bugun: LocalDate, geri: () -> Unit) {
    // Kaydı olmayan hafta sonları listeyi boşuna uzatmasın.
    val gunler = ay.gunler.filter { it.durum != "HAFTA_SONU" || it.giris != null }
    val gelinen = ay.gunler.count { it.giris != null || it.cikis != null }
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        LazyColumn(
            Modifier.weight(1f).padding(horizontal = 22.dp),
        ) {
            item {
                Spacer(Modifier.height(18.dp))
                Logo(50.dp)
                Text(
                    bugun.format(AY_BICIMI).replaceFirstChar { it.uppercase(TR) },
                    Modifier.padding(top = 22.dp), fontSize = 27.sp, fontWeight = FontWeight.SemiBold,
                )
                Row(
                    Modifier.fillMaxWidth().padding(top = 14.dp, bottom = 18.dp),
                    Arrangement.spacedBy(26.dp),
                ) {
                    Toplam("$gelinen", "gün")
                    Toplam("${ay.gunler.sumOf { it.calisilanDk ?: 0 } / 60} sa", "çalışma")
                    Toplam(sureMetni(ay.gunler.sumOf { it.gecDk }), "gecikme")
                }
                HorizontalDivider(color = Renk.cizgi)
            }
            items(gunler, key = { it.gun }) { g ->
                GunSatiri(g, ay.mesai, bugun)
                HorizontalDivider(color = Renk.cizgi)
            }
        }
        OutlinedButton(
            geri,
            Modifier.fillMaxWidth().padding(horizontal = 22.dp, vertical = 14.dp).heightIn(min = 56.dp),
            shape = RoundedCornerShape(18.dp), border = BorderStroke(1.5.dp, Renk.cizgi),
        ) { Text("Geri", fontSize = 17.sp, fontWeight = FontWeight.SemiBold) }
    }
}

@Composable
private fun Toplam(deger: String, ad: String) = Column {
    Text(deger, style = rakam(30))
    Text(ad, color = Renk.ikinci, fontSize = 14.sp)
}

@Composable
private fun GunSatiri(g: Gun, mesai: Mesai, bugun: LocalDate) {
    val tarih = LocalDate.parse(g.gun)
    val bas = dakika(g.giris)?.let { oran(mesai, it) }
    val son = dakika(g.cikis)?.let { oran(mesai, it) }
    Row(
        Modifier.fillMaxWidth().padding(vertical = 11.dp),
        Arrangement.spacedBy(12.dp), Alignment.CenterVertically,
    ) {
        Column(Modifier.width(36.dp)) {
            Text("${tarih.dayOfMonth}", fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
            Text(tarih.format(KISA_GUN), color = Renk.ikinci, fontSize = 13.sp)
        }
        // Çıkışı olmayan günde yalnız giriş anı işaretlenir.
        GunCubugu(bas ?: 0f, son ?: bas?.plus(0.01f) ?: 0f, null, 9.dp, Modifier.weight(1f))
        Column(Modifier.width(118.dp), Arrangement.spacedBy(4.dp), Alignment.End) {
            if (g.giris != null || g.cikis != null) {
                Text("${g.giris ?: "…"} – ${g.cikis ?: "…"}", fontSize = 15.sp, maxLines = 1)
            }
            when {
                g.durum == "TAM" -> Unit
                g.gecDk > 0 -> Etiket("${sureMetni(g.gecDk)} geç")
                g.durum == "CIKIS_YOK" && tarih == bugun -> Unit
                else -> Etiket(g.durumAdi, g.durum in setOf("CIKIS_YOK", "GIRIS_YOK", "KAYIT_YOK"))
            }
        }
    }
}
