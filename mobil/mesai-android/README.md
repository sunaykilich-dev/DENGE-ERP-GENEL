# Denge Mesai (Android)

Personelin kapıdaki QR'ı okutup mesaiye başladığını ve bitirdiğini ERP'ye yazan uygulama.
Ayrı sunucusu ve veritabanı yoktur; ERP'nin `/api/pdks` uçlarını kullanır.

## Kurallar

- Giriş ERP kullanıcı adı ve parolasıyladır (açıksa doğrulama kodu da istenir). Oturum 90 gün
  sürer ama yalnız mesai uçlarına yarar (`backend/app/api/deps.py` → `UYGULAMA_YOLLARI`).
- Telefon kaybolursa: kişinin parolası sıfırlanır ya da hesabı kapatılır, oturum o anda düşer.
- Telefon konumu uygulama öndeyken hazır tutar (QR okununca beklenmesin), ERP'ye yalnız QR
  okutulunca gönderilir; uygulama kapalıyken konum okunmaz. Kesin konum izni şarttır. Şirket içi/dışı kararını sunucu
  verir. Android'in "sahte" dediği konum telefonda reddedilir (sunucu bunu ayrıca denetlemez).
- QR telefonda çözülür. Google Play Hizmetleri şart değildir; varsa konum için kullanılır. En düşük sürüm Android 8.0.
- İnternet yoksa kayıt yapılmaz, telefonda bekletilmez.

## Derleme

Java 17 ve Android SDK 36 gerekir. `local.properties` içine `sdk.dir=...` yazın.

    gradle testDebugUnitTest assembleDebug          # deneme APK'sı (http'ye de izin verir)
    gradle assembleRelease -PerpAdresi=https://...  # asıl sürüm (yalnız https, imzasız çıkar)

`-PerpAdresi` verilmezse uygulama ERP adresini giriş ekranında sorar. Asıl sürüm dağıtılmadan
önce tek ve kalıcı bir anahtarla imzalanmalıdır; anahtar kaybolursa güncelleme yayımlanamaz.
Anahtar bu depoya konmaz.

Gerçek ERP koduyla uçtan uca sınama için `SunucuTest` içindeki ortam değişkenlerine bakın.
