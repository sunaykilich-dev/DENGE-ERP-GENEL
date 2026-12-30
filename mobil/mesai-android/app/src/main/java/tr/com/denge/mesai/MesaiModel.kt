package tr.com.denge.mesai

import android.app.Application
import android.content.Context
import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.io.IOException

sealed interface Ekran {
    data object Giris : Ekran
    data class Kod(val bekleyenJeton: String) : Ekran
    data object Ana : Ekran
    data class Aydinlatma(val metin: String) : Ekran
    data class Okut(val yon: String) : Ekran
    data class Sonuc(val kayit: Kayit) : Ekran
    data class Ay(val ay: AyOzeti) : Ekran
}

private const val EN_COK_BEKLEME_MS = 30_000L
private const val IYI_BEKLEME_MS = 1_500L
private const val UZUN_ARA_MS = 600_000L
private const val EN_COK_TAKIP_MS = 180_000L

class MesaiModel(app: Application) : AndroidViewModel(app) {
    private val depo = app.getSharedPreferences("oturum", Context.MODE_PRIVATE)

    var ekran by mutableStateOf<Ekran>(Ekran.Giris)
        private set
    var mesgul by mutableStateOf(false)
        private set
    var hata by mutableStateOf<String?>(null)
        private set
    var bugun by mutableStateOf<Bugun?>(null)
        private set
    /** Gün çubuğunun iki ucu; ilk açılışta ERP'den okunur, sonra telefonda hazır durur. */
    var mesai by mutableStateOf(
        depo.getString("mesai", null)?.split("-")?.takeIf { it.size == 2 }?.let { Mesai(it[0], it[1]) },
    )
        private set
    private var mesaiOkundu = false
    var ad by mutableStateOf(depo.getString("ad", "").orEmpty())
        private set
    val kayitliAdres: String
        get() = depo.getString("adres", null) ?: BuildConfig.ERP_ADRESI

    /** Okutma ekranındaki durum satırı: konum aranıyor / hazır / alınamadı. */
    var konumDurumu by mutableStateOf("")
        private set
    var konumAyari by mutableStateOf(false)
        private set
    /** Artınca ekran konum aramasını baştan başlatır (izin verildi, ayar açıldı, yeniden dene). */
    var konumTuru by mutableIntStateOf(0)
        private set
    private var araniyor = false
    private val konumHali = MutableStateFlow<Pair<Okuma?, KonumHatasi?>>(null to null)
    private var is_: Job? = null

    private val api: ErpApi get() = ErpApi(kayitliAdres, depo.getString("jeton", null))

    private var dogrudanOkut = false
    private var arkaAni = 0L
    private var okutmaAni = 0L

    init {
        if (depo.contains("jeton")) {
            dogrudanOkut = true
            ekran = Ekran.Ana
            yenile()
        }
    }

    /** Ağ işini arka planda koşar; oturum düşmüşse giriş ekranına döner. */
    private fun calistir(is_govde: suspend () -> Unit) {
        if (mesgul) return
        mesgul = true
        hata = null
        is_ = viewModelScope.launch {
            try {
                is_govde()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (e is ErpHatasi && e.durum == 401 && depo.contains("jeton")) {
                    oturumuSil()
                    hata = "Oturumunuz sona erdi, yeniden giriş yapın."
                } else {
                    hata = mesajaCevir(e)
                }
            } finally {
                mesgul = false
            }
        }
    }

    private suspend fun <T> ag(f: ErpApi.() -> T): T {
        val a = api
        return withContext(Dispatchers.IO) { a.f() }
    }

    private fun oturumuSil() {
        depo.edit().remove("jeton").remove("ad").apply()
        bugun = null
        ekran = Ekran.Giris
    }

    fun girisYap(adres: String, kullanici: String, parola: String) {
        val duzgun = adresDuzelt(adres, httpOlur = BuildConfig.DEBUG)
        if (duzgun == null) {
            hata = "ERP adresi geçersiz. Örnek: erp.sirket.com.tr"
            return
        }
        calistir {
            depo.edit().putString("adres", duzgun).remove("jeton").apply()
            girisIsle(ag { giris(kullanici.trim(), parola) })
        }
    }

    fun koduGonder(bekleyenJeton: String, kod: String) = calistir {
        girisIsle(ag { girisKodu(bekleyenJeton, kod.trim()) })
    }

    private suspend fun girisIsle(s: GirisSonucu) {
        when (s) {
            is GirisSonucu.KodGerekli -> ekran = Ekran.Kod(s.bekleyenJeton)
            is GirisSonucu.Tamam -> {
                depo.edit().putString("jeton", s.jeton).putString("ad", s.ad).apply()
                ad = s.ad
                ekran = Ekran.Ana
                bugun = ag { bugun() }
            }
        }
    }

    fun yenile() = calistir {
        val b = ag { bugun() }
        bugun = b
        // Uygulama okutmak için açılır: her şey hazırsa ana ekranda durmadan kamera açılır.
        if (dogrudanOkut && ekran is Ekran.Ana) {
            dogrudanOkut = false
            val izinli = okutmaIzinleriVar(getApplication())
            if (b.takipEdilir && b.aydinlatmaOkundu && izinli) okutmaEkrani()
        }
        if (!mesaiOkundu) {
            // Süs bilgisi: okutmayı bekletmesin, alınamazsa hata göstermesin.
            viewModelScope.launch { runCatching { ag { buAy() } }.onSuccess { mesaiyiSakla(it.mesai) } }
        }
    }

    private fun mesaiyiSakla(yeni: Mesai) {
        mesaiOkundu = true
        mesai = yeni
        depo.edit().putString("mesai", "${yeni.baslangic}-${yeni.bitis}").apply()
    }

    /** Uygulama öne geldi; uzun aradan sonra geldiyse yine doğrudan okutma açılır. */
    fun oneGeldi() {
        if (arkaAni == 0L || SystemClock.elapsedRealtime() - arkaAni < UZUN_ARA_MS) return
        dogrudanOkut = true
        if (ekran is Ekran.Sonuc || ekran is Ekran.Ay) ekran = Ekran.Ana
    }

    fun arkayaGecti() {
        arkaAni = SystemClock.elapsedRealtime()
    }

    /** QR ekranını açar; aydınlatma metni okunmadıysa önce onu gösterir. */
    fun okutmayaBasla() {
        val b = bugun ?: return
        calistir {
            if (b.aydinlatmaOkundu) okutmaEkrani() else ekran = Ekran.Aydinlatma(ag { aydinlatmaMetni() })
        }
    }

    fun aydinlatmaOkudum() = calistir {
        ag { aydinlatmaOkudum() }
        bugun = bugun?.copy(aydinlatmaOkundu = true)
        okutmaEkrani()
    }

    private fun okutmaEkrani() {
        okutmaAni = SystemClock.elapsedRealtime()
        ekran = Ekran.Okut(bugun?.sonrakiYon ?: "GIRIS")
    }

    /**
     * Ana ekran ya da okutma ekranı öndeyken konumu hazır tutar; QR okununca beklenmesin.
     * Konum telefonda kalır, ERP'ye yalnız QR okutulunca gönderilir. Ekran kapanınca durur.
     */
    suspend fun konumuHazirTut() {
        val ctx = getApplication<Application>()
        if (!konumIzniVar(ctx)) return
        konumHali.value = konumHali.value.first to null
        konumAyari = false
        konumDurumu = "Konum aranıyor…"
        val basladi = SystemClock.elapsedRealtime()
        tani("konum-basladi-" + acikKaynaklar(ctx).joinToString("+") +
            "-google" + (if (googleVarMi(ctx)) 1 else 0))
        araniyor = true
        try {
            withTimeoutOrNull(EN_COK_TAKIP_MS) {
                var ilk = true
                konumAkisi(ctx, ::tani).collect { yeni ->
                    val o = secim(konumHali.value.first, yeni)
                    konumHali.value = o to null
                    konumDurumu = "Konum hazır (±${o.konum.dogrulukM.toInt()} m)"
                    if (ilk) tani("ilk-konum-${SystemClock.elapsedRealtime() - basladi}ms")
                    ilk = false
                }
            }
        } catch (e: KonumHatasi) {
            konumHali.value = null to e
            konumDurumu = mesajaCevir(e)
            konumAyari = e.ayarla
        } finally {
            araniyor = false
        }
    }

    fun konumuTazele() {
        konumTuru++
    }

    /** Elde taze ve yeterince kesin konum varsa hemen, yoksa gelince döner. */
    private suspend fun konumBekle(): Konum {
        fun simdi() = SystemClock.elapsedRealtime()
        konumHali.value.first?.takeIf { it.yeterliMi(simdi(), IYI_DOGRULUK_M) }?.let { return it.konum }
        if (!araniyor) {
            konumHali.value = null to null
            konumuTazele()
        }
        // Kaba (50–100 m) konum yanlışlıkla "şirket dışı" yazdırabilir: kısa süre iyisi beklenir.
        withTimeoutOrNull(IYI_BEKLEME_MS) {
            konumHali.first { (o, h) -> h != null || o?.yeterliMi(simdi(), IYI_DOGRULUK_M) == true }
        }
        val hal = withTimeoutOrNull(EN_COK_BEKLEME_MS) {
            konumHali.first { (o, h) -> h != null || o?.yeterliMi(simdi()) == true }
        } ?: konumHali.value
        hal.second?.let { throw it }
        return hal.first?.takeIf { it.tazeMi(simdi()) && it.konum.dogrulukM <= EN_KABA_DOGRULUK_M }
            ?.konum ?: throw konumYokHatasi(getApplication())
            .also { konumAyari = it.ayarla }
    }

    /**
     * Yalnız deneme sürümünde ve yalnız http deneme sunucusuna: adımın adını sunucunun
     * erişim kaydına düşürür. Konum koordinatı, QR içeriği ya da kişi bilgisi gönderilmez.
     */
    fun tani(adim: String) {
        if (!BuildConfig.DEBUG || !kayitliAdres.startsWith("http://")) return
        val a = api
        viewModelScope.launch(Dispatchers.IO) { runCatching { a.tani(adim) } }
    }

    fun qrOkundu(yon: String, metin: String) = calistir {
        val okundu = SystemClock.elapsedRealtime()
        tani("qr-okundu-kamera-acilisindan-${okundu - okutmaAni}ms")
        val basladi = SystemClock.elapsedRealtime()
        val konum = konumBekle()
        tani("konum-bekleme-${SystemClock.elapsedRealtime() - basladi}ms-${konum.dogrulukM.toInt()}m")
        try {
            val kayit = ag { basis(yon, metin, konum) }
            ekran = Ekran.Sonuc(kayit)
            tani("kayit-tamam-qrdan-${SystemClock.elapsedRealtime() - okundu}ms")
        } catch (e: ErpHatasi) {
            if (e.kod != "AYDINLATMA_GEREKLI") throw e
            ekran = Ekran.Aydinlatma(ag { aydinlatmaMetni() })
        }
        // Kayıt yapıldıktan sonraki yenileme hatası kaydı başarısız göstermesin.
        runCatching { ag { bugun() } }.onSuccess { bugun = it }
    }

    fun yenidenDene() {
        hata = null
        if (!araniyor) konumuTazele()
    }

    fun ayiAc() = calistir {
        val ay = ag { buAy() }
        mesaiyiSakla(ay.mesai)
        ekran = Ekran.Ay(ay)
    }

    fun anaEkran() {
        // Gönderilmiş bir kayıt vazgeçilse de ERP'ye yazılmış olabilir: istek
        // bitince durum yeniden okunur ki düğme yanlış yönü göstermesin.
        val yarida = is_?.takeIf { it.isActive }
        if (yarida != null) {
            yarida.cancel()
            viewModelScope.launch {
                yarida.join()
                if (ekran is Ekran.Ana) yenile()
            }
        }
        hata = null
        ekran = if (depo.contains("jeton")) Ekran.Ana else Ekran.Giris
    }

    fun cikisYap() = calistir {
        // Sunucudaki 90 günlük oturum açık kalmasın: kapatılamazsa telefondaki de silinmez.
        // (Oturum zaten düşmüşse 401 gelir, `calistir` giriş ekranına döndürür.)
        try {
            ag { cikis() }
        } catch (e: IOException) {
            throw ErpHatasi("Oturum kapatılamadı. İnternet bağlantınızı kontrol edip yeniden deneyin.", 0, null)
        }
        oturumuSil()
    }
}
