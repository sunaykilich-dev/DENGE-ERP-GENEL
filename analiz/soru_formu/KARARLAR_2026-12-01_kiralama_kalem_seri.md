# Kararlar 2026-12-01: Kiralama kaleminde barkodla seri okutma

Kullanıcı isteği: "Yeni kiralama ekranında barkod okuyucu seri numarasını
kaydetsin, aynı kaleme."

Migration: `fcu000000001` (`rental_items.seriler`, metin dizisi, boş varsayılan).

| Konu | Karar | Gerekçe |
|---|---|---|
| Nerede | Yeni kiralama / düzenleme formunda her kalem satırının altında barkod okutma kutusu. Okutulan seri o kaleme etiket olarak eklenir, etiketin çarpısıyla çıkarılır. Kamera düğmesi de var (ortak `SeriOkutucu`). | İstek; okuyucu klavye gibi yazıp Enter'a basar, Enter formu göndermez. |
| Adet | Okutulan seri sayısı adedi geçerse adet kendiliğinden artar. Adet okutulan seriden az olamaz (formda ve sunucuda 400). | Okutulan her seri bir cihazdır. |
| Tekrar | Aynı seri aynı kiralamada iki kez okutulamaz (büyük/küçük harf ve boşluk farkı aynı seri sayılır, `normalize_seri`). | Yanlışlıkla çift okutma. |
| Seri ile tahsis ilişkisi | Okutulan liste kalemin "istenen cihazları"dır; cihazı kiralamaya bağlayan kayıt yine tahsistir. Tahsis penceresi bu serilerden hazır ve boşta olanları önceden seçer. | Talep aşamasında tahsis yapılamaz (mevcut iş akışı); envanter, çakışma ve hareket kuralları değişmesin. |
| Envanterde olmayan seri | Formda engel yok, kalemde saklanır; tahsiste önerilmez. | Fazla onay adımı olmasın. |
| Düzenleme | `seriler` gönderilmeyen kalem eski listesini korur; değişiklik geçmişe KALEM olayı olarak yazılır. | Eski istemciler listeyi silmesin; iz kalsın. |
| Kart | Kiralama kartındaki kalem tablosunda "Okutulan seri" sütunu. | Görünür olsun. |
