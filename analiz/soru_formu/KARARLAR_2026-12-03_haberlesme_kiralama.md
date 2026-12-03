# Kararlar 2026-12-03: Haberleşme kiralaması — altı aşama, iki onaylı kapanış, ana depodan düşüm

## Kullanıcı istekleri
- "Kiralama deposu kendi envanterini girdiğinde ana depodan malzemeyi düşüp ilgili kiralama deposuna al. Ana depoda stok gözükmese bile şimdilik kayıt girebilsinler."
- "Kiralama deposundaki cihazların adetleri açılan işlerin hareketlerine göre eksilsin ya da artsın."
- "En son işi tamamla dediğinde kiralamacı takım lideri ve teknik servis yöneticisinin onayına gitsin."
- Karşılaştırma sonrası: "Her kapanış onaylı olsun."
- "Yeni rol açma; Haberleşme takım liderine düşsün. Önerdiğin altı aşama iyi. Emre Çevre Haberleşme'de kiralama işlerine bakıyor."
- Aynı gün, GitHub'dan gelen rollerden sonra: "Karşı tarafın rollerini kullan, onu değiştirme."
- Kapsam: yalnız Haberleşme kiralamaları. Güvenlik kiralamasının akışı değişmez.

Migration: `fcx000000001`.

## Karşılaştırma özeti

Odoo Rental, Current RMS, Rentman, Booqable ve DynaRent'te ortak yöntem şöyle:
- Kiralık filo satış stoğundan bir kez aktarılır.
- Sonrasında cihazın durumu değişir (Hazır / Kirada / Kontrolde / Tamirde / Kayıp); sahip olunan adet değişmez.
- Aşamalar: Talep → Hazırlık → Teslim → İade → Kontrol → Tamamlandı.
- "Kullanımda" ayrı bir adım değildir; teslim edilen cihaz zaten kiradadır.

## Kararlar

| Konu | Karar | Gerekçe |
|---|---|---|
| Aşamalar | Yeni kayıt (TALEP) → Hazırlanıyor → Teslim edildi (SEVK_EDILDI) → İade alındı (DEPOYA_ALINDI) → Kontrol edildi (KONTROL_EDILDI) → Kapandı. Araya Onay bekliyor (ONAY_BEKLIYOR) girer. | Kullanıcı onayı. Kodlar korunur, Haberleşme'de ekranda farklı adlarla gösterilir. |
| Planla | Haberleşme'de "Hazırla" düğmesi kayıtı Yeni kayıt'tan doğrudan Hazırlanıyor'a geçirir; aynı müsaitlik denetimi yapılır. | Fazla adım olmasın. |
| Kullanımda | Ayrı aşama yok. Eski kayıtlarda Kurulum / Devreye alındı girişi korunur. | Teslim edilen cihaz zaten kiradadır. |
| Depo adetleri | Hareket defterinden hesaplanır, ayrıca yazılmaz:<br>• Sevk: Hazır −, Kirada +<br>• İade: depoya Kontrolde olarak döner<br>• Kontrol: Uygun olan Hazır olur; eksik ya da arızalı olan Hazır değil kalır<br>• Kayıp: Kayıp | Mevcut doğru mekanizma; çift sayım olmasın. |
| Kontrol edildi | Bu kiralamadan iade alınıp hâlâ Kontrolde duran seri cihaz ya da kontrol edilmemiş toplu adet varsa geçilmez (409). Kartta "Dönüş kontrolü (N)" düğmesi bu cihazları listeler. | Kontrol atlanmasın. |
| Sağlam cihaz ne zaman Hazır | Kontrolde Uygun girildiği an. Onay yalnız kaydı kapatır. | Cihaz onay beklerken boşta durmasın. |
| Kapanış onayı | Her Haberleşme kapanışı onaylıdır; doğrudan "Kapat" yoktur (409). "İşi tamamla" kaydı Onay bekliyor'a geçirir. | Kullanıcı kararı. |
| 1. onaycı | Kiralamanın biriminin takım lideri: mevcut "Saha ve Operasyon Takım Lideri" (`SAHA_OPERASYON_LIDERI`) rolündeki ve o birimin üyesi olan herhangi bir aktif kullanıcı. Rolün izinleri değiştirilmez; onaylayan kişi kayda yazılır. Birimde bu rolde kimse yoksa onaya gönderilemez (409). | "Karşı tarafın rollerini kullan, onu değiştirme." |
| 2. onaycı | `kiralama.kapanis_onay` izni. Bu izin yalnız Teknik Servis Müdürü (SERVIS_YONETICI) rolündedir. Onayı kaydı kapatır. | İstekteki teknik servis yöneticisi. Yeni rol açılmadan izinle verildi. |
| Sıra | Önce takım lideri, sonra TS yöneticisi. Lider onaylamadan yönetici onaylayamaz (403). | Önerilen sıralı onay. |
| Aynı kişi | Takım lideri onayını veren kişi ikinci onayı veremez (403). Kişide ikisi birden varsa (lider rolü + `kiralama.kapanis_onay` istisnası) tek onayı kapatır. | İki ayrı göz. |
| Ret | Sıradaki onaycı gerekçeyle reddeder. Kayıt Kontrol edildi'ye döner, lider ataması silinir, yeniden gönderilir. | İz kalsın, düzeltilip tekrar gönderilsin. |
| Bildirim | Zil uyarısı: "Onayınızı bekleyen kiralama kapanışı". Kiralamalar listesinde "Onayımı bekleyen kapanışlar" süzgeci (`?onayim=1`). | Onaycı işini bulsun. |
| İz | Olaylar: ONAY_ISTEK, ONAY (LIDER / YONETICI), RED (gerekçeli). Denetim kayıtları: `kiralama.onaya_gonder`, `kiralama.lider_onay`, `kiralama.kapat`, `kiralama.onay_red`. | Kim ne zaman onayladı görünsün. |
| Ana depodan düşüm | Envanter girişi penceresinde isteğe bağlı "Ana depodan düş" alanı vardır; son seçilen depo hatırlanır. Ana depoda eldeki kadar düşülür (stok hareketi ÇIKIŞ, belge `KIRALIK-GIRIS`); ana depo eksiye inmez. Stok yoksa ya da yetmiyorsa giriş yine yapılır ve düşülemeyen adet bildirilir. Servis ya da kiralama deposu ana depo olarak seçilemez (400). | "Ana depoda stok gözükmese bile kayıt girebilsinler." Ana depo eksiye inmemeli. |
| Ana depo hangisi | Canlıdaki depo adları bilinmediği için sabit değil, formda seçilir. | Canlı veritabanına dokunulmaz. |

## Emre Çevre için yapılacaklar (canlıda, arayüzden)

1. **Takım lideri:** Haberleşme biriminde en az bir kullanıcının rolü "Saha ve Operasyon Takım Lideri" olmalı. Yoksa "İşi tamamla" çalışmaz.
2. **İzinler:**
   - Kayıt açma, Hazırla ve İşi tamamla için `kiralama.gor` ve `kiralama.yaz`.
   - Tahsis, envanter girişi ve dönüş kontrolü için `kiralama.envanter`.
   - Teslim, iade ve Kontrol edildi için `kiralama.asama`.
3. **Birim:** Emre Çevre Haberleşme biriminde olmalı.
4. **Takım lideri:** Ek izin gerekmez; yalnız `kiralama.gor` ve Haberleşme birimi yeterli.
5. **TS yöneticisi:** `kiralama.kapanis_onay` izni migration'la verilir.
