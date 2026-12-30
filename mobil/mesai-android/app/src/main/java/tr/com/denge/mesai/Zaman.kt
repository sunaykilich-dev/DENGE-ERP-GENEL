package tr.com.denge.mesai

import java.util.Locale

val TR: Locale = Locale.forLanguageTag("tr-TR")

/** "08:45" → 525; okunamazsa null. */
fun dakika(saat: String?): Int? {
    val p = saat?.split(":") ?: return null
    if (p.size != 2) return null
    return (p[0].toIntOrNull() ?: return null) * 60 + (p[1].toIntOrNull() ?: return null)
}

/** Bir saatin mesai çubuğundaki yeri: 0 başlangıç, 1 bitiş; dışarı taşan uca yapışır. */
fun oran(mesai: Mesai, dk: Int): Float {
    val bas = dakika(mesai.baslangic) ?: return 0f
    val son = dakika(mesai.bitis) ?: return 0f
    if (son <= bas) return 0f
    return ((dk - bas).toFloat() / (son - bas)).coerceIn(0f, 1f)
}

/** 75 → "1 sa 15 dk"; bir saatten azsa yalnız dakika. */
fun sureMetni(dk: Int): String = when {
    dk < 60 -> "$dk dk"
    dk % 60 == 0 -> "${dk / 60} sa"
    else -> "${dk / 60} sa ${dk % 60} dk"
}

fun selam(saat: Int): String = when (saat) {
    in 5..11 -> "Günaydın"
    in 12..17 -> "İyi günler"
    else -> "İyi akşamlar"
}

/** "ayşe nur yılmaz" → "AY"; boş ad için boş. */
fun basHarfler(ad: String): String {
    val p = ad.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }
    return listOfNotNull(p.firstOrNull(), p.drop(1).lastOrNull())
        .joinToString("") { it.take(1).uppercase(TR) }
}
