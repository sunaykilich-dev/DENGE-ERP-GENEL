# Kararlar 2026-12-04: Kiralama geliştirmeleri (sahip belgesi "DENGE ERP GELİŞTİRME")

Kaynak: sahibin Word belgesi (kiralama bölümü, 4 ekran görüntüsü). "Burda yazanları yapıp test edelim, canlıya çıkmadan önce iyice kontrol edip uygulayacağız."
Migration: `fda000000001`. Test: `backend/tests/integration/test_kiralama_gelistirme_1204.py`.

| # | İstek (özet) | Karar | Gerekçe |
|---|---|---|---|
| 1 | Aksesuarları her cihaz için ayrı ayrı, listeden birden çok kutucukla seçelim: Adaptör, Yuva, Şarj takımı, Batarya, Anten, Klips, Kulaklık, Taşıma çantası, Diğer (eklenebilir). | Kiralama kaleminde (cihaz modeli satırı) seri takipli ürün için kutucuklar + "Diğer" serbest etiket. `rental_items.aksesuarlar`. Küçük harfle yazılan liste adına çekilir, tekrar atılır, en çok 20. | Kalem = o modeldeki cihazlar; aksesuar her cihazla aynı gider. Tutanakta adet kalem adedidir. |
| 1b | Form, şirketin "Kiralama Teslim Tutanağı" görseliyle aynı biçimde olsun. | TESLİM tutanağı yeniden düzenlendi: sağ üstte teslim/iade tarihi, gün sayısı, işin adı, teslim şekli; firma adı, yetkili kişi; sorumluluk metni; "TESLİM EDİLEN CİHAZ MARKA / MODELİ – ADET" tablosu (aksesuarlar cihazın altında); 8 sütunlu "SERİ NOLAR" ızgarası; Teslim eden / Teslim alan. Şirket adı kiralamanın biriminin şirketinden (Mobilite künyesi basılmaz). İade tutanağı değişmedi. Fiyat yok (K13). | Görseldeki form. |
| 2 | Ürünlerin elden mi kargoyla mı gönderildiğini belirten işaret. | `rentals.teslim_sekli` (Elden / Kargo / boş). Formda düğme, kartta ve tutanakta görünür. | — |
| 3 | Kiralık envanterde yalnız teknik servise ait cihazlar görünsün ya da ayrı sekme. | "İkinci el deposu" (`warehouses.ikinci_el`, yalnız kiralama deposunda). Kiralık Envanter (sayaçlar, bakiyeler, seri cihazlar, depo seçicileri) yalnız kiralık depoları gösterir; ikinci el malzeme yeni "Kiralama Depo" ekranında. İkinci el cihaz kiralamaya tahsis edilemez, iade oraya alınamaz (400). | Belgenin 7. maddesiyle birlikte: ikinci el malzeme ayrı izlenecek. |
| 4 | İkinci el ve kiralık envanterdeki ürün satılırsa stoktan düşsün; düşerken neden çoktan seçmeli: Cihaz satışı, Yedek parça için kullanım vb. | "Envanterden çıkar": neden Cihaz satışı / Yedek parça için kullanım / Diğer (Diğer'de açıklama zorunlu). Seri cihaz seçilerek, toplu ürün adetle. Kayıt silinmez: yeni durum "Envanterden çıktı" (`CIKTI`), hareket `CIKIS` + `cikis_nedeni`. Kirada ya da tahsisli cihaz çıkamaz (409). İzin `kiralama.envanter`. | Defter ekleme-yalnız; satış izi kalmalı. |
| 5 | Hatalı girilen kayıtlar yönetici tarafından silinebilsin. | Yeni izin `kiralama.sil` (Teknik Servis Müdürü; ADMIN'de hazır). Gerekçe zorunlu. (a) Kiralama: teslim edilmemiş (Yeni kayıt, Planlandı, Hazırlanıyor) ya da iptal edilmiş kayıt; iptal edilmemişse önce iptal edilir, tahsis çözülür; kayıt yumuşak silinir. (b) Envanter girişi: ters hareketle geri alınır, seri cihaz listeden kalkar; giriş sonrası başka işlem gördüyse ya da toplu adet kullanıldıysa 409. Ana depodan düşülen stok kendiliğinden geri yazılmaz. | "Yeni rol açma": izin mevcut role eklendi. Denetim izi korunur. |
| 6 | "Kirada" bölümünde yalnız telsiz (ana cihaz) adedi görünsün, aksesuarlar yazmasın. | Kiralık Envanter'in bütün sayaç kartları yalnız seri takipli (ana) cihazı sayar; aksesuar (toplu) adetleri Depo bakiyeleri sekmesinde kalır. | Ana cihaz = seri takipli ürün (ekran görüntüsünde "toplu" etiketli olanlar aksesuar). |
| 7 | Mevcut envanteri marka/model bazında sayıları düzenleyebilsin; envantere yeni katılan ürünü görebilsin ama girerken neden sorulması zorunlu. Kiralamanın altında "Kiralama Depo" sekmesi; kiralama envanterine girilen ikinci el malzeme depodan düşüp burada görünsün; kiralama yanı ikinci el stok buradan takip edilsin. | Menü Kiralama → "Kiralama Depo" (`/kiralama-depo`, `kiralama.gor`). Sekmeler: Marka / model (İkinci el / Kiralık / Hepsi), Yeni katılanlar (giriş nedeni ve giren kişiyle), Seri cihazlar. Düğmeler: İkinci el girişi ("Ana depodan düş" ile), Envanterden çıkar, İkinci el deposu ekle. Toplu ürünün depodaki adedi "Adet düzelt" ile nedenle düzeltilir (`DUZELTME` hareketi); seri takipli üründe adet seriden gelir (400). Envanter girişinde neden ZORUNLU (tekli ve Excel toplu girişte; sunucu 400). | Kişi adıyla yetki verilmez; sorumlu kişi `kiralama.envanter` iznine sahip rolde (Kiralama Depo / TS müdürü) çalışır. |

## Canlıya alma notları
1. `alembic upgrade head` (fda000000001). Veri değişmez; yalnız kolon/kısıt/izin eklenir.
2. İkinci el deposu otomatik açılmaz: Kiralama Depo ekranında "İkinci el deposu ekle" ile (kod, ad, birim) açılır.
3. Ön yüz yeniden derlenir.
4. Excel toplu girişte artık "Giriş nedeni" alanı doldurulmadan yazma düğmesi açılmaz.

## Ek (aynı gün): Servis işinde cihaz tipi ve elle marka/model
İstek: "Ekipmanın yanında cihaz tipi de yazsın; iş açılışında marka model elle de yazılabilsin, başka marka model cihazlara da bakıyoruz; cihaz tipini her birim için yap."

| Konu | Karar |
|---|---|
| Cihaz tipi | `service_order_serials.cihaz_tipi` (serbest metin, fdb000000001). Her birimde açılışta, cihaz bilgisi penceresinde girilir; Güvenlik'te seçilen cihaz türünün adı yazılır. Öneri listesi birime göre (Haberleşme: El telsizi, Araç telsizi, Sabit telsiz, Röle / tekrarlayıcı, Baz istasyonu, Anten, Telsiz aksesuarı; Güvenlik: X-Ray, Kapı/El dedektörü, Araç altı, Bomba dedektörü, Kamera, Kayıt cihazı, Turnike; POC, Mobilite, Araç Takip, Set Bariyer için ayrı listeler) + o birimde daha önce elle yazılanlar. |
| Görünüm | Servis işleri listesinde (ve aynı listeyi kullanan Bakım, İş Emri Onayı vb.) "Ekipman" sütununda serinin altında; iş detayında cihaz kartında; saha iş kartında. Eski işlerde boş. |
| Marka / model | Kutuya doğrudan yazılır; listedekiler öneri olarak çıkar ("Diğer" seçmek gerekmez). |

## Ek (aynı gün): Operasyon Merkezi tayin süresi
İstek: "Kritik işte 1 gün, diğer işlerde 2 gün; bizde öyle hızlı aksiyon alınmıyor. Bakım için süre saymasın, aylık planlıyoruz; sadece ayın son haftası yapılmadı diye uyarsın."

| Konu | Karar |
|---|---|
| Eşik | Parametreler'de mesai günü: `servis_tayin_suresi_kritik_gun` = 1, `servis_tayin_suresi_gun` = 2 (eski dakika ayarları kalktı). 1 gün = mesai penceresi (08:30–18:00 → 570 dk); gece ve hafta sonu sayılmaz. |
| Bakım | PB ve Bakım işlerinde tayin süresi sayılmaz. İş, açıldığı ayın son 7 gününe girince hâlâ tayinsizse "gecikti" (ekran, menü rozeti, TAYIN_GECIKTI bildirimi). |
| Canlı | Migration yok. Canlıda eski dakika ayarı kaydedilmişse yok sayılır; yeni varsayılanlar (1/2 gün) geçerli olur. |
