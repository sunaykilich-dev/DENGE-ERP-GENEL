# Kararlar 2026-12-03: Toplu bakım, sonradan seri, kapanışta seri zorunlu, lider tayini, ay sonu uyarısı

## Kullanıcı istekleri
- "Burada da seri numarasını düzenleyebileyim; başta rastgele giriliyor, cihazın gerçek serisi gelince doğrusunu giriyoruz. Genelde seri açılışta elimizde olmayacak."
- "Kapanışta seri numarası olmadan iş emri kapanmasın."
- "Bir cariye 20 adet bakım açacağız. Aynı marka modeli seçip adedini yazalım, o kadar cihaz için bölüm açsın. Kapanışta personel serileri girsin."
  - Örnek: IFM, 20 × POWERGUARD 5030A ve aynı caride 30 kapı dedektörü.
- "Açılan bakımları açan kişi takım liderine tayin edecek. O ay için uyarı vermeyecek; ay bitimine 10 gün kala 'tarihi yaklaşan bakım' uyarısı verecek."
- "Normal arızaların SLA'larına sonra bakacağız."
- "Güvenlik iş kayıtlarında telsiz aksesuarları olmasın."

Migration: `fcy000000001`.

## Kararlar

| Konu | Karar | Gerekçe |
|---|---|---|
| Serisi sonra girilecek cihaz | `service_order_serials.seri_no` boş olabilir; boş seri "seri bekleniyor" demektir. Seri yine metindir; boş metin girilemez. | Seri açılışta genelde bilinmiyor; rastgele seri girilmesin. |
| Toplu açılış | Açılış formunda "Marka/model ile cihaz ekle": marka + model + adet girilir. Her grup adedi kadar "Seri girilmedi" satırı açar. Birden çok grup girilebilir (ör. 20 + 30). | Kullanıcı senaryosu. |
| Hangi işlerde | Ekrandan açılan bütün türlerde kullanılabilir. Planlı bakım ve atölye işinde kullanılamaz (400). | Planlı bakımda 1 cihaz = 1 iş kuralı korunur; atölye kabulü seriyle yapılır. |
| Üst sınır | Bir işteki cihaz sayısı 50'den 200'e çıktı. | 20 + 30 = 50 sınırdaydı. |
| Seri girişi ve düzeltme | Cihaz bilgisi penceresinde "Seri no" alanı var. Seri girilir ya da düzeltilir; satır aynı kalır, marka/model/şikâyet/aksesuar korunur. Değişiklik geçmişe "Seri girildi: X" ya da "Seri düzeltildi: eski → yeni" olarak yazılır. Aynı işte aynı seri 400; seri boşaltılamaz. | Eski "Seriler" düzenlemesi satırı değiştirip bilgileri kaybediyordu. |
| Toplu seri girişi | İş detayında "N cihazın seri numarası girilmedi" uyarısı ve "Serileri gir" penceresi. Barkod okuyucuyla Enter'a basılınca imleç sonraki cihaza geçer. | 50 cihazı tek tek açmak yavaş olurdu. |
| Planlı bakım ve atölye işinde seri | Bu ekrandan değiştirilmez (409). | Seri ekipman kaydından / atölye kabulünden gelir. |
| Kapanış | Serisi girilmemiş cihaz varken iş Tamamlandı'ya ya da Kapatıldı'ya geçemez (409, "N cihazın seri numarası girilmedi"). | Kullanıcı kararı. |
| Seri eşitleme | "Seriler" düzenlemesi serisi girilmemiş satırları silmez. | Toplu cihazlar kaybolmasın. |
| Bakım tayini | Bakım işi, açılışta ekip seçilmediyse birimin takım liderine kendiliğinden tayin edilir. Takım lideri, işin biriminde "Saha ve Operasyon Takım Lideri" rolündeki kişidir; rol değiştirilmez.<br>• Birden çok lider varsa açanın yöneticisi olan seçilir; o da yoksa iş tayin bekler.<br>• `servis.planla` istemez: kişiyi sistem seçer.<br>• Lider yoksa ya da tayine uygun değilse iş açılır, tayin bekler ve uyarı döner. | "Açan kişi takım liderine tayin edecek"; "Karşı tarafın rollerini kullan." |
| Bakım süresi ve uyarı | Bakım işinin süresi açıldığı Türkiye takvim ayının sonudur.<br>• Ay içinde uyarı yok.<br>• Ay sonuna 10 gün kala zilde "Tarihi yaklaşan bakım" (uyarı).<br>• Ay biter de iş tamamlanmazsa "Ayı geçen bakım" (kritik).<br>Uyarı listeleri `/servis-isleri?kpi=bakim_ayi_yaklasan` ve `?kpi=bakim_ayi_gecen`. | Kullanıcı kararı. |
| Bakımda SLA | Bakım (PLANSIZ_BAKIM) türü SLA'ya girmez (yeni işler). | "O ay için uyarı vermeyecek"; arıza SLA'sı sonra ele alınacak. |
| Güvenlik aksesuarları | Güvenlik işinde yalnız Adaptör, Batarya, Kablo, Kutu ve Diğer (serbest metin) seçilir. Diğer birimlerde ve atölye kabulünde liste değişmedi. Satırda önceden kayıtlı tür korunur. | "Güvenlik iş kayıtlarında telsiz aksesuarları olmasın." |
