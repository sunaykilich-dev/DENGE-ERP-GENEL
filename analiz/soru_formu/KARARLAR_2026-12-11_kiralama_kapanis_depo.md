# Kararlar — 2026-12-11: Haberleşme kiralama kapanışı ve tek kiralama deposu

Kaynak: kullanıcı (sahip) sohbet kararı, 2026-12-11. `KARARLAR_2026-12-03_haberlesme_kiralama.md`
içindeki kapanış akışını (Kontrol edildi → İşi tamamla → takım lideri + TS yöneticisi onayı)
**değiştirir**. G1.9 "fazla onay adımı olmasın" ile uyumlu.

## K1 — İade sonrası tek adımda kapanış (Haberleşme dahil)
- Kiralama kartında **Kaydı tamamla**: müşteride kalanları "Depoya iade" olarak doldurur,
  kaydedince iade alınır ve kiralama aynı adımda **Kapandı** olur.
- İade alınmış ("İade alındı") kayıtta da **Kaydı tamamla** düğmesi kayıt kapatır.
- Kontrol edildi / İşi tamamla / iki onay kapanışın şartı değildir; ekrandan kaldırıldı.
- Dönen cihazlar depoda **Kontrolde** kalır; kontrolleri Kiralık Envanter'de yapılır
  (isteğe bağlı "Dönüş kontrolü" düğmesi kartta kalır).
- Önceden onaya gönderilmiş / Kontrol edildi durumundaki eski kayıtlar da kapatılabilir
  (KONTROL_EDILDI → KAPANDI kenarı eklendi; Onayla/Reddet çalışmaya devam eder).

## K2 — Haberleşme için tek kiralama deposu
- Excel aktarımında dosyadaki "KRL-HAB" kodu bulunamadığı için ikinci bir
  "Haberleşme Kiralama Deposu" açılmıştı; envanter girişinde iki depo görünüyordu.
- Migration `fdf000000001`: KRL-HAB ve KIR-HAB ikisi de aktifse KRL-HAB'daki seri cihazlar ve
  toplu bakiyeler TRANSFER hareketiyle KIR-HAB'a taşınır, sevk bekleyen tahsisler çevrilir,
  KRL-HAB pasife alınır. Defter geçmişi değişmez.
- Aktarım artık bilinmeyen depo kodu için yeni depo açmaz; birimin deposunu yazmasını ister.
- Gerekirse yönetici "Kiralık Envanter → Diğer işlemler → Depoları birleştir" ile aynı
  işlemi yapar (`kiralama.sil` yetkisi, gerekçe zorunlu, denetim izi).

## K3 — Atölyede parça: atölye deposundan al ya da depodan iste
Kullanıcı isteği (2026-12-11): "Parça ve süre" sekmesi kalabalık; süreler Geçmiş'te dursun.
Usta parça kullanırken parçanın atölye deposundan mı, depodan mı geleceğini seçsin; depodan
gelecekse istek depoya yönlensin, depolarla koordine olunsun.
- Atölye kartında sekme **Parça** oldu; durum süreleri **Geçmiş** sekmesinin başına taşındı.
- Parça sekmesinde tek düğme **Parça kullan**: parça seçilince işin biriminin atölye (servis)
  deposundaki ve ana depolardaki adet görünür.
  - **Atölye deposundan al**: stok yeterliyse hemen işe çıkış (`parca.kullan`).
    Yetmiyorsa seçenek kapanır, kendiliğinden "Depodan iste" seçilir.
  - **Depodan iste**: atölye deposuna parça talebi açılır; varsayılan olarak iş
    "Parça bekliyor"a alınır (müşteri kaynaklı değil, atölye süresine sayılır).
    Akış mevcut talep akışıdır: amir onayı (`parca.talep_onay`) → depocuya uyarı →
    depocu **Teslim Et**. Teslimde iş kendiliğinden Onarımda'ya döner.
- Depocu teslimde atölye deposunda eksik varsa **ana depo** seçer: eksik adet ana depodan
  ÇIKIŞ (`SERVIS-TALEP`) + atölye deposuna GİRİŞ + işe ÇIKIŞ tek işlemde yazılır. Ana depo
  eksiye inmez (409); ana depo şirket kapsamı dışındaysa 404. Denetim izine `ana_depo_id` yazılır.
- Yeni uç: `GET /api/teknik-servis/parca/isler/{so_id}/parca-stok?product_id=` (`servis.gor`).
  `POST talepler/teslim` isteğe bağlı `ana_depo_id` alır. Şema değişmedi (migration yok).
- Yan düzeltme: Parça Talepleri "Onay bekliyor" süzgeci 422 veriyordu (durum sınırı 12 karakter,
  "ONAY_BEKLIYOR" 13); sınır 20 yapıldı.

## K4 — Atölye teklif aşaması ("DENGE ERP GELİŞTİRME.docx" maddeleri)
- **Gerekli parçalar:** usta teşhiste "Teşhis / onarım" sekmesinde onarım için gerekli
  parçaları girer (yeni tablo `atolye_gerekli_parcalar`, migration `fdg000000001`). Stok
  hareketi değildir; atölye ve ana depo adedi yanında görünür.
- **Toplu teklif:** operasyon uzmanı atölye listesinde aynı müşterinin teşhiste / onay
  bekleyen cihazlarını seçer → **Teklif oluştur**. TASLAK birimli servis teklifi açılır:
  her cihaz için "Bakım onarım işçilik" + gerekli parçalar; açıklamada atölye no, cihaz,
  seri no, proje. Tutarlar 0 gelir, elle girilir. Teklif ekranı doğrudan açılır.
  - Atölye + ana depo stoğu yetmeyen parça için uyarı verilir (teklif yine açılır).
  - Aynı cihaz aktif bir teklifteyse ikinci teklife alınmaz (409).
  - SERVIS_OPERASYON rolüne `teklif.gor` + `teklif.yaz` eklendi. Teklifin iç onayı
    (yönetici) mevcut kural olarak kaldı; rapor/PDF ve e-posta mevcut teklif ekranından.
- **E-posta:** teklif e-postasına yeşil **Teklifi onayla** / kırmızı **Teklifi reddet**
  düğmeleri eklendi. Düğmeler müşteri sayfasını seçim hazır açar; karar sayfada
  onaylanınca yazılır (e-posta tarayıcıları linki kendiliğinden açabildiği için linke
  tıklamak tek başına karar sayılmaz). Kabul/red ekipçe elle de işaretlenebilir (mevcut).
- **Karar → atölye:** kabulde bağlı kayıtlar "Onaylandı (Teklif)" olur, usta onarıma
  başlar. Redde kayıtlar "Reddedildi" ve kendiliğinden **Onarılmadan iade**ye geçer.
- **Teklif kotası:** kabul edilen teklifteki adede kadar parça talebi amir onayı istemez
  (doğrudan depoya); fazlası birim şefi onayına düşer.

## K5 — Onarım bitti → irsaliye/fatura → gönderime hazır (madde 16–18)
- Yeni atölye durumları: **Onarım bitti** (`ONARIM_BITTI`) ve **İrsaliye/fatura
  hazırlanıyor** (`IRSALIYE_FATURA`). "Teslime hazır" ekranda **Gönderime hazır** oldu.
- Akış: Test/kontrol (Geçti) → usta **Onarım bitti** → operasyon **Gönderime hazırla
  (irsaliye/fatura)** → muhasebe **İrsaliye ve fatura hazır** → Gönderime hazır →
  kargo / elden teslim. Testten doğrudan Gönderime hazır'a geçiş kaldırıldı.
- Faturasız cihaz (ör. garanti) için operasyon Onarım bitti'den doğrudan
  "Faturasız gönderime hazır" yapabilir.
- İzinler: yeni `atolye.fatura` (Finans Uzmanı, Finans Yöneticisi; ikisine `atolye.gor`
  da eklendi). Gönderim hazırlığı `atolye.kabul` (operasyon) ya da `atolye.yaz`.
  Kullanıcıya yalnız yapabildiği geçiş düğmeleri gösterilir.
- Uyarılar: operasyona "Onarımı biten, gönderime hazırlanacak cihaz", muhasebeye
  "İrsaliye/fatura bekleyen atölye cihazı".
- Tüm adımların süresi Geçmiş sekmesinde durum süreleri tablosunda görünür (madde 15).
  "Gönderime hazır" müşteri kaynaklı sayılmaya devam eder; irsaliye/fatura iç süredir.

## K6 — Teklifte kısmi kabul (kullanıcı onayı 2026-12-11)
- Birden çok cihazlı servis teklifinde müşteri cihaz bazında karar verir. Müşteri
  sayfasında her cihaz işaretli gelir; işareti kaldırılan reddedilir. Ekip "Kabul
  edildi" dediğinde de aynı seçim sorulur.
- Reddedilen cihazlar teklif sürümünde tutulur (`quote_versions.reddedilen_isler`,
  migration `fdh000000001`). Bu cihazlar "Reddedildi" olur ve kendiliğinden
  **Onarılmadan iade**ye geçer. Gelirleri işe aktarılmaz, parça kotası düşmez.
- Tüm cihazları reddetmek kısmi kabul değildir (400): teklif reddedilir.

## K7 — Servis teklifinde onay eşiği
- Yeni ayar `servis_teklif_onay_esigi` (varsayılan 50.000 TL, KDV hariç). Bu tutarın
  altındaki servis teklifi "Onaya gönder" denince doğrudan **Onaylandı** olur ve
  gönderilebilir. İskonto limiti aşılmışsa kural değişmez: yönetici onayına düşer.
- 0 = her servis teklifi onaya düşer (eski davranış). Ayar: Parametreler → Satış ve teklif.
- Otomatik onay denetim izine `esik_alti_otomatik_onay` olarak yazılır; onaylayan boştur.

## K8 — Teklif fiyatları
- Toplu atölye teklifinde parça fiyatı ürün kartındaki **liste fiyatından** (TL ise),
  işçilik **cihaz tipine göre** ücret tablosundan gelir (Parametreler → Atölye işçilik
  ücretleri; "Diğer" listede olmayan tipler için). Bulunamayan fiyat 0 gelir ve uyarı verir.
- Atölye teklifi **0 TL kalemle onaya gönderilemez**. Ücretsiz kalem silinir ya da
  %100 iskonto yazılır.

## K9 — Onarım bitti sonrası otomatik yönlendirme
- Usta "Onarım bitti" dediğinde sonraki adımı sistem seçer:
  - kabul edilmiş teklifi olan cihaz (ücretli) → **İrsaliye/fatura** (muhasebe kuyruğu);
  - teklifsiz, garanti içi ya da onarım garantili cihaz → **Gönderime hazır**;
  - diğerleri Onarım bitti'de kalır; operasyon karar verir (uyarı düşer).
- Otomatik geçiş Geçmiş'te "Otomatik: …" gerekçesiyle, 0 dakikalık Onarım bitti adımıyla görünür.
- K5'teki elle düğmeler (operasyon/muhasebe) istisnalar için aynen durur.

## K10 — İş açılışında satırda seri (2026-12-15, sahip isteği)

"İş açılışında seri numarası girilebilsin; girildiyse kapanışta o cihaz için seri istemesin."
Yeni servis işindeki cihaz satırlarında (Cihaz 1, 2 …) seri kutusu Haberleşme'de de
var (önceden yalnız Güvenlik normal işte; sahip: "söylediğim her şey haberleşme içindi",
diğer birimler değişmedi). Haberleşme'de üstteki okutma kutusu da durur. Serisi girilen cihaz seri ile, boş bırakılan
"seri bekliyor" olarak açılır; kapanış kontrolü cihaz cihaz baktığı için yalnız boş
kalanların serisi istenir. Elle yazılan seride okutmama nedeni sorulur (mevcut kural).
Ön yüz: `CihazGruplari.tsx`, `ServisIsFormu.tsx`. Test:
`test_servis_acilis_seri_konfig_2026_12_15.py`.

## K11 — Telsiz/repeater konfigürasyon dosyası eki (2026-12-15, sahip isteği)

Haberleşme servis işinin Ekler sekmesine "Telsiz ve repeater konfigürasyon dosyaları"
bölümü (ek türü `KONFIGURASYON`). Programlama yazılımlarının dosyaları üreticiye özel
uzantılı olduğundan bu türde dosya uzantısına bakılmadan ham (`application/octet-stream`)
saklanır ve yalnız indirilir (attachment + nosniff); çalıştırılabilir ve tarayıcıda
yorumlanan uzantılar (.exe, .bat, .js, .html, .svg …) reddedilir. Diğer ek türlerinde
beyaz liste değişmedi. Ek türü yalnız uygulamada denetlendiği için migration gerekmedi.
