# Kararlar 2026-12-30: gün bazlı planlama ve tayin durumu

Kullanıcı isteği (2026-12-30): ekibe tayin edilmeyen saha işi planlanınca "Tayin edildi" oluyor; planlama dakika değil gün bazında yapılsın, bir iş için tarih aralığı seçilebilsin, saat ve dakika seçeneği de olsun. Uygulama: `erp/planlama-gun-araligi` dalı, migration `fdz000000001`.

## P1. Plan tayin değildir
- Ekip seçilmeden planlanan iş "Planlanıyor" (PLANLAMADA) olur. Ekip verilince "Tayin edildi" (PLANLANDI) olur.
- Ekip tamamen kaldırılırsa plan dursa bile iş "Planlanıyor"a döner. 2026-11-20'deki "aktif plan varsa tayin edildi kalır" ayrıntısı bununla değişti.
- Eski kayıtlar: planı olup ekibi olmayan "Tayin edildi" işler migration ile "Planlanıyor"a alınır, her birinin geçmişine not düşülür. Atölye işlerine dokunulmaz.

## P2. Planlama birimi
- **Gün** (varsayılan): başlangıç ve bitiş tarihi ya da gün sayısı girilir, en çok 60 gün. Saat girilmez.
- **Saat** ve **Dakika**: tek gün; başlangıç saati ve süre (15 dakika – 24 saat).
- Günlük planın dakikası yoktur; raporlara uydurma süre yazılmaz.

## P3. Çok günlük plan
- Takvimde, panolarda ve raporlarda kapsadığı her günde görünür ("2/5. gün"). Teknisyenin Benim İşlerim ekranında süresi boyunca "Bugün"de kalır, son günü geçince "Geciken" olur.
- Bitiş tarihini değiştirmek erteleme sayılır ve neden ister. Süren planı uzatırken "geçmiş tarih" gerekçesi istenmez.

## P4. Çakışma
- Günlük planlar birbiriyle çakışma uyarısı vermez: bir ekip aynı gün birden çok işe gidebilir. Kişinin izin/eğitim bloğuna denk gelirse uyarı çıkar, gerekçeyle geçilir.
- Saat ve dakika bazlı planlarda çakışma kontrolü eskisi gibidir.

## P5. Yayına alma notu
- main 2026-12-30 öğlen ilerledi (PDKS kapı konumu, `fdy000000001`); bu dal ona eşitlendi, migration `fdz000000001` oldu. `gecmis-servis-kayitlari` dalındaki `fdyg00000001` hâlâ `fdx000000001` adımından türüyor; main'e girmeden `down_revision` güncel uca bağlanmalı. Ortak dosyalar: `is_emirleri.py`, `onay.py`, `panel.py`, `takvim.py`.
- Kullanıcının onayıyla 2026-12-30'da main'e alındı (`2eec800`). Canlıya kurulum ayrıca yapılır.
