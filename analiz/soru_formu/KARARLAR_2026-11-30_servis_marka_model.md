# Kararlar 2026-11-30: Yeni servis kaydında cihaz marka/model

Kullanıcı isteği: "İş açılış ekranında marka model seçimi açılır listeden
yapılsın. Bizim elimizde olmayan marka model ise Diğer seçeneğinde elle
girilsin. Yeni kayıt sekmesinde olsun."

Migration: `fct000000001` (`service_order_serials.marka`, `.model`).

| Konu | Karar | Gerekçe |
|---|---|---|
| Nerede | Yeni servis işi formunda, her cihaz kartının en üstünde Marka ve Model. Aynı alanlar iş detayındaki cihaz düzenleme penceresinde de var. | Bir işte birden çok cihaz olabilir; marka/model cihaza aittir, işe değil. |
| Liste kaynağı | Ekipman kütüğündeki marka/modeller (işin birimine göre) ve atölye model listesi. Büyük/küçük harf farkı tek kayıt sayılır. | Yeni bir katalog açmadan elde olan veriyi kullanır. |
| Diğer | Her iki listenin sonunda "Diğer (elle yaz)" var; seçilince yanında yazı kutusu açılır. Marka Diğer ise model de elle yazılır. | İstek. |
| Saklama | Seçilen ya da yazılan metin olduğu gibi saklanır (marka 60, model 80 karakter, kütükle aynı). Elle yazılan değer listeye eklenmez. | Fazla onay adımı olmasın; listeyi bozmasın. |
| Kütükten seçim | Kütükten cihaz seçilince markası/modeli karta kendiliğinden gelir (boşsa). | Tekrar yazdırmamak için. |
| Zorunluluk | İsteğe bağlı. | Mevcut açılış akışı ve içe aktarma bozulmasın. |
| Onarım fişi | Doluysa cihaz tablosunda "Marka / model" satırı basılır. | Müşteri hangi cihazın onarıldığını görsün. |
