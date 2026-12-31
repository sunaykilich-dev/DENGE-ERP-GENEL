# Kararlar 2026-12-29: Kâğıt servis formlarından geçmiş servis kayıtları

Kullanıcı isteği: Güvenlik Sistemleri'nin kâğıt servis formları (2023–2026)
ERP'de geçmiş iş olarak açılsın; önce 1 Aralık 2026'dan önceki 1.200 iş,
Kasım işleri ERP'dekilerle karşılaştırılarak. Aralık'taki 110 iş sonraya kaldı.

Uygulama: `gecmis_servis` içe aktarma profili (İçe Aktarma › Geçmiş Servis
Kayıtları), migration `fdyg00000001`. Dal: `gecmis-servis-kayitlari`.

| Konu | Karar | Gerekçe |
|---|---|---|
| Dosya | Çok sayfalı aktarım listesi olduğu gibi yüklenir. "Kararınız" sütunu aynı dosyada doldurulur. | Ara dosya hazırlamak gerekmez, elle kopyalama hatası olmaz. |
| Numara | Dosyadaki servis no (`2025-0001`) iş numarası olur. | Kullanıcı: yıl içi sıralı servis numarası. |
| Mükerrer | Kaynak anahtarı ilk gidişin form fotoğrafından üretilir. Aynı form ikinci kez iş açmaz. | Eski form bulunup eklenince numaralar kayabilir. |
| Sonradan eklenen form | İlk aktarımdan sonra bulunan forma yılın son numarasından sonra numara verilir. ERP'deki numara değişmez. | Açılmış işin numarası basılı belgede olabilir. |
| ERP ile karşılaştırma | Aynı seri ±30 gün ya da aynı müşteri ±10 gün içindeyse satır "benzer iş" olarak işaretlenir ve seçilmedikçe açılmaz. 1 Aralık 2026 ve sonrası her durumda işaretlenir. | Kullanıcı: "mevcut kayıtlarla ve tarihlerle karşılaştır". |
| Durum | KAPALI → KAPATILDI (formdaki tarih). AÇIK ve KONTROL EDİLECEK → PLANLAMADA. "Kararınız = Kapat" son gidiş tarihiyle kapatır. | Kullanıcı: "açık bırakırız kaydederiz". |
| Aynı arıza | Bir iş, birden çok gidiş. Yapılan işlerin tamamı sonuçta ve gidişlerde yazar. | Kullanıcı: "eksiksiz yazman gerekiyor". |
| İş emrini veren, plaka | Ekranda ve basılı formda görünür. Bakım formunda yapılan işlem de basılır. | Kullanıcı: "iş emrine çıksın". |
| Teknisyen | Kapalı işe tayin edilir; açık işe edilmez, adı gidişte yazar. | Yıllar öncesinin açık işi teknisyenin güncel listesine düşmesin. |
| Seri no | Kesin okunamayan seri notla yazılır, kütükteki cihaza bağlanmaz. Seri olmayan değer ("—", "seri yok") cihaz listesinde metin kalır. | Yanlış cihaza geçmiş yazılmasın. |
| Müşteri | Hesap yalnız kesin eşleşirse bağlanır, yoksa formdaki ad yazılır. | Uydurma eşleşme olmaz. |
| Günlük işler | Panel kutuları, uyarılar ve planlama havuzu geçmiş kayıtları saymaz. Listede "Geçmiş kayıt" yazar, süzgeci vardır. Ulaşım/km ve SLA uygulanmaz. | Yüzlerce eski iş günlük takibi bozmasın. |
| Parça | Yalnız metin; stok hareketi, fatura ve bildirim oluşmaz. | Geçmiş işlem bugünkü stoku değiştirmemeli. |
| Yetki | `sistem.goc` (yönetici). | `servis.yaz` teknisyenlerde de var; toplu geçmiş yükleme onların işi değil. |
| KVKK | Saklama süresi dolunca gidişlerdeki imzalayan ve ek irtibat da silinir. | İrtibat alanlarıyla aynı kural. |

Deneme (2026-12-29, yerel deneme ERP'si, önce yedek alındı): 1.310 satır
hatasız okundu; örnek 10 iş açıldı, aynı dosyanın ikinci yüklenişinde 10 satır
da reddedildi.

## Haberleşme formları (2026-12-30)

Kullanıcı: "haberleşmenin servis formları, onları da al ve iş kayıtlarını
oluşturup kapatacağız, güvenlikte olduğu gibi". Aynı profil kullanılır.

| Konu | Karar | Gerekçe |
|---|---|---|
| Birim | Dosyada "Birim" sütunu (Güvenlik / Haberleşme; boş = Güvenlik). | Tek aktarım ekranı, tek kural seti. |
| Numara | Haberleşme sırası ayrıdır: `H-2026-0001`. | Güvenlik numaralarıyla çakışmaz. |
| Durum | Bütün işler kapalı açılır. Formda sonucu belirsiz olanın kalan işi "Kalan İş / Açıklama"da yazar; "Kararınız = Açık kalsın" açık bırakır. | Kullanıcı: "oluşturup kapatacağız". |
| Kaynak | 170 sayfalık PDF'in tamamı ve yalnız zip'te bulunan 2 form yeniden okundu; hazır özet Excel ile karşılaştırıldı, farklara görüntüden bakıldı. | Özet Excel'de yanlış tarih ve seri no vardı. |
| Aynı arıza | 4 işte iki form birleşti; 2 mükerrer sayfa tek sayıldı. | Güvenlik'teki kural. |
| Demontaj tutanakları | Tutanaklar da ayrı demontaj işidir. | Yapılmış saha işi; cihaz serileri izlenir. |
| 1 Aralık 2026 ve sonrası | 13 iş de kapalı açılır. Yüklemede yine işaretli gelir; ERP'de aynısı yoksa seçilir. | Kullanıcı (2026-12-30): "Aralık'ı da aç". İşaret, canlıda elle girilmiş eşi yakalamak için duruyor. |
| ERP'de elle açılmış eşleri | Dosyada "ERP'de Benzerleri" sayfasında listelenir; ERP'deki kayda dokunulmaz. | Hangisinin kalacağı kullanıcının kararı. |

Deneme (yerel, ayrı veritabanı kopyası): 166 form → 162 iş, hatalı satır yok;
önce 149 iş, karardan sonra 13 Aralık işi kapalı açıldı; yeniden yüklemede 162
satırın hepsi reddedildi. Deneme kopyasındaki gerçek ERP kayıtları 27 Kasım
2026'da bittiği için Aralık eşleri ancak canlı önizlemede görülebilir.

Main: 2026-12-30, `0fe43bb`. Migration sırası: `fdx` → `fdy` (PDKS konum) → `fdz`
(gün bazlı planlama) → `fdyg` (geçmiş servis).

## Hepsi kapalı açılacak (2026-12-30)

Kullanıcı: "bütün geçmiş kayıtları kapat bu formlardaki". Güvenlik dosyasının
`_HEPSI_KAPALI` kopyasında "Kararınız" 1.310 satırda "Kapat" yapıldı; AÇIK (159)
ve KONTROL EDİLECEK (311) işler son gidiş tarihiyle kapanır, kalan iş notları
durur. Haberleşme dosyasındaki 162 iş zaten kapalıydı. Bu, yukarıdaki "açık
bırakırız" kararının yerine geçer; kod değişmedi.

## Raporlar (2026-12-31)

Kullanıcı: "geçmiş açtığımız işler rapora dahil edilmiyor mu, raporlama sistemine
de dahil edelim". Geçmiş işler Servis Raporları'nda kendi tarihleriyle zaten
sayılıyordu; ekran içinde bulunulan ayla açıldığı ve aralık 24 ayla sınırlı
olduğu için görünmüyordu.

| Konu | Karar | Gerekçe |
|---|---|---|
| Dönem | Azami aralık 60 ay; "Bu yıl", "Geçen yıl", "Son 5 yıl" düğmeleri. Açılıştaki dönem yine bu ay. | Kayıtlar 2023'ten başlıyor. |
| Sayılar | Gelen, çözülen, dönem sonu açık, kırılımlar, trend ve Excel geçmiş işleri sayar. Paneldeki "Tamamlanan" da sayar; açık iş sayaçları saymaz. | Panel ile rapor aynı sayıyı versin. |
| Tekrar ziyaret | Geçmiş işte gidiş günleri formlardan sayılır. | Bilgi formlarda var. |
| Süre eksik, kişi-saat, çözüm süresi, SLA, tekrar arıza oranı | Geçmiş işler girmez. | 1.601 formun yalnız 160 kadarında saat var; aynı gün kapanan iş "0 saat", hepsi "süre eksik" çıkıyordu. |
