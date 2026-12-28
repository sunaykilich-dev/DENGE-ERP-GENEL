/**
 * Uygulama kataloğu — Fiori launchpad kutucukları ve kabuk gezinmesi (rehber §1–2).
 *
 * Eski sol menüdeki (`MENU`) HER sayfa burada bir kutucuktur; hiçbiri
 * kaybolmaz. Yol ve izin kodları eski menüyle birebir aynıdır (izin kodları
 * DEĞİŞMEZ). Kutucuk yalnız kullanıcı yetkiliyse görünür — bu yalnız görsel
 * bir kısıtlamadır, sunucu her uçta kendi kontrolünü ayrıca yapar.
 *
 * KPI'lı kutucuklar sayıyı MEVCUT uçlardan alır, ekran sayı hesaplamaz:
 *  - `panel`: Servis Paneli KPI kutusu (`/api/teknik-servis/panel`), "sayı = liste".
 *  - `benim`: bana tayin edilen açık işler (`/benim-islerim`).
 *  - `uyari`: uyarı zili özeti (`/api/raporlar/uyarilar`).
 */
import {
  AlertOutlined,
  ApartmentOutlined,
  AppstoreOutlined,
  AuditOutlined,
  BarChartOutlined,
  BuildOutlined,
  CheckCircleOutlined,
  CalendarOutlined,
  BellOutlined,
  CarOutlined,
  CheckSquareOutlined,
  ClockCircleOutlined,
  ClusterOutlined,
  ContactsOutlined,
  ContainerOutlined,
  LaptopOutlined,
  DashboardOutlined,
  DatabaseOutlined,
  DollarOutlined,
  FieldTimeOutlined,
  FileDoneOutlined,
  FileProtectOutlined,
  FileTextOutlined,
  FundOutlined,
  HddOutlined,
  IdcardOutlined,
  ImportOutlined,
  InboxOutlined,
  MailOutlined,
  PieChartOutlined,
  ProfileOutlined,
  ReadOutlined,
  SafetyCertificateOutlined,
  ScheduleOutlined,
  SendOutlined,
  SettingOutlined,
  ShoppingCartOutlined,
  ShoppingOutlined,
  SolutionOutlined,
  SyncOutlined,
  TeamOutlined,
  ToolOutlined,
  UnorderedListOutlined,
  UserOutlined,
  UserSwitchOutlined,
  WalletOutlined,
  WifiOutlined,
} from "@ant-design/icons";
import type { ComponentType, CSSProperties } from "react";

export type Yetkili = (...kodlar: string[]) => boolean;

export type IkonBileseni = ComponentType<{ style?: CSSProperties; className?: string }>;

/** Kutucuktaki büyük sayının kaynağı (yalnız mevcut uçlar). */
export type KpiKaynagi =
  /** Servis Paneli KPI kutusu; `kod` sunucudaki `KPI_TANIMLARI` kodudur. */
  | { tur: "panel"; kod: string }
  /** Bana tayin edilen açık işlerin sayısı. */
  | { tur: "benim" }
  /** Bekleyen uyarı sayısı. */
  | { tur: "uyari" };

export interface Uygulama {
  /** Benzersiz anahtar (çoğunlukla yol). */
  id: string;
  /** Kutucuk başlığı (kalın). */
  baslik: string;
  /** Kutucukta başlığın altındaki küçük gri metin. */
  altBaslik?: string;
  ikon: IkonBileseni;
  /** Açılacak yol. KPI'lı kutucukta sunucunun verdiği liste yolu önceliklidir. */
  yol: string;
  /** Tek izin ya da "bunlardan herhangi biri" listesi (eski MENU ile aynı). */
  izin: string | string[];
  /** `izin`e EK olarak bunların HEPSİ gerekir (sayfanın kendi kapısı birden
   *  çok izin istiyorsa menü de aynısını istesin; aksi hâlde yaprak "yetkiniz
   *  yok" ekranına açılır — İK rol testi, 2026-11-18). */
  izinHepsi?: string[];
  /** Kişisel sayfa (Belgelerim, Gelişim Kartım): sol menüde değil kullanıcı
   *  menüsünde (avatar) durur. */
  kisisel?: boolean;
  /** Launchpad grubu (sekme). */
  grup: GrupKodu;
  kpi?: KpiKaynagi;
  /** KPI'nin altına yazılan birim ("iş", "uyarı"). */
  kpiBirimi?: string;
  /**
   * Eski menüde olmayan, aynı ekranın süzülmüş görünümünü açan ek kutucuk
   * (ör. "Tayin Edilmemiş İşler"). Kabuk başlığında ve açılış kuralında
   * sayfa olarak kullanılmaz.
   */
  ek?: boolean;
  /**
   * Sunucuda yalnız DENGE MOBİLİTE etkinken açılan ekran (`MOBILITE_KAPISI`,
   * KARARLAR 2026-11-04 §1). Başka şirketteyken rota kapısı "bu sayfa bu
   * şirkette kullanılamaz" der; boş tablo/"Veri Yok" çizilmez (sızıntı S4).
   * Hesaplar, Ürün Kataloğu ve Teklifler grup ortaktır, kapısı yoktur.
   */
  yalnizMobilite?: boolean;
}

export type GrupKodu =
  | "servis"
  | "takip"
  | "bakim"
  | "operasyon"
  | "depo"
  | "raporlar"
  | "ik"
  | "mobilite"
  | "sistem";

export interface Grup {
  kod: GrupKodu;
  baslik: string;
}

/** Launchpad sekme (anchor) çubuğunun sırası. */
export const GRUPLAR: Grup[] = [
  { kod: "servis", baslik: "Teknik Servis Uygulamaları" },
  { kod: "takip", baslik: "Takip ve Onay İşlemleri" },
  { kod: "bakim", baslik: "Bakım" },
  { kod: "operasyon", baslik: "Operasyon" },
  { kod: "depo", baslik: "Depo ve Kiralama" },
  { kod: "raporlar", baslik: "Raporlar ve Maliyet" },
  { kod: "ik", baslik: "İnsan Kaynakları" },
  { kod: "mobilite", baslik: "Mobilite" },
  { kod: "sistem", baslik: "Sistem Yönetimi" },
];

export const UYGULAMALAR: Uygulama[] = [
  // --- Teknik Servis Uygulamaları ------------------------------------------
  {
    // KARARLAR 2026-11-04 §4: ana sayfa. KARARLAR 2026-11-09 S8: panel
    // bileşenlerden oluşur ve her bileşen kendi izniyle süzülür (sunucu
    // `services/ana_panel_duzeni.BILESENLER`); servis ya da teklif bileşeni
    // görebilen açar. Hiçbirini göremeyen rolün açılışı menüdeki ilk yetkili
    // sayfadır (rol testi B-01). Yeni izinli bileşen grubu eklenince buraya da.
    id: "/ana-panel",
    baslik: "Ana Panel",
    altBaslik: "Operasyon özeti",
    ikon: DashboardOutlined,
    yol: "/ana-panel",
    // Teknisyende Ana Panel yok (takip.gor yok); satış rolleri teklif.gor ile açar.
    izin: ["takip.gor", "teklif.gor"],
    grup: "servis",
  },
  {
    id: "/servis-isleri",
    baslik: "Servis İşleri",
    altBaslik: "Arıza ve servis bildirimleri",
    ikon: ToolOutlined,
    yol: "/servis-isleri",
    izin: "servis.gor",
    grup: "servis",
    kpi: { tur: "panel", kod: "acik" },
    kpiBirimi: "açık iş",
  },
  {
    // KARARLAR 2026-11-20 §5–6: satış/kiralama talebi müdüre, müdürden birime.
    id: "/yonlendirmeler",
    baslik: "Yönlendirmeler",
    altBaslik: "Satış ve kiralama talepleri",
    ikon: SendOutlined,
    yol: "/yonlendirmeler",
    izin: ["servis.yonlendir", "servis.planla"],
    grup: "servis",
  },
  {
    // 2026-11-25: kapatılan işler onay bölümünden ayrıldı (birim sekmeli).
    id: "/kapanan-isler",
    baslik: "Kapanan İşler",
    altBaslik: "Son onayı verilip kapanan işler, birim birim",
    ikon: CheckCircleOutlined,
    yol: "/kapanan-isler",
    izin: "servis.gor",
    grup: "servis",
  },
  {
    // 2026-11-10: onaya gelen işler ayrı modül; birim (Güvenlik/Haberleşme/
    // Mobilite) sekmeli. Liste Ana Panel "Bekleyen Onaylar" süzgecidir.
    id: "/is-emri-onayi",
    baslik: "İş Emri Onayı",
    altBaslik: "Onaya gelen işler, birim birim",
    ikon: FileProtectOutlined,
    yol: "/is-emri-onayi",
    izin: ["servis.kalite_onay", "servis.son_onay"],
    grup: "servis",
  },
  {
    id: "/benim-islerim",
    baslik: "Benim İşlerim",
    altBaslik: "Bana tayin edilenler",
    ikon: FieldTimeOutlined,
    yol: "/benim-islerim",
    izin: "zaman.yaz",
    grup: "servis",
    kpi: { tur: "benim" },
    kpiBirimi: "iş",
  },
  {
    id: "/servis-planlama",
    // Bölüm adı da "Planlama"; kırıntı "Planlama › Planlama" olmasın.
    baslik: "Servis Planlama",
    altBaslik: "Plan bekleyen işler",
    ikon: CalendarOutlined,
    yol: "/servis-planlama",
    izin: "takip.gor",
    grup: "servis",
    kpi: { tur: "panel", kod: "plan_bekleyen" },
    kpiBirimi: "iş",
  },
  {
    id: "/servis-ekipman",
    baslik: "Ekipman Kütüğü",
    ikon: ClusterOutlined,
    yol: "/servis-ekipman",
    izin: "ekipman.gor",
    grup: "servis",
  },
  {
    id: "/servis-tanimlar",
    baslik: "Servis Tanımları",
    ikon: ProfileOutlined,
    yol: "/servis-tanimlar",
    izin: ["servis.tanim", "operasyon.yonet"],
    grup: "servis",
  },
  // --- Takip ve Onay İşlemleri ---------------------------------------------
  {
    id: "kpi:atanmamis",
    baslik: "Tayin Edilmemiş İşler",
    altBaslik: "Teknisyen tayini bekleyen",
    ikon: UserSwitchOutlined,
    yol: "/servis-isleri?kpi=atanmamis",
    izin: "takip.gor",
    grup: "takip",
    kpi: { tur: "panel", kod: "atanmamis" },
    kpiBirimi: "iş",
    ek: true,
  },
  {
    id: "kpi:beklemede",
    baslik: "Askıdaki İşler",
    altBaslik: "Beklemeye alınmış",
    ikon: ClockCircleOutlined,
    yol: "/servis-isleri?kpi=beklemede",
    izin: "takip.gor",
    grup: "takip",
    kpi: { tur: "panel", kod: "beklemede" },
    kpiBirimi: "iş",
    ek: true,
  },
  {
    id: "/gorevler",
    baslik: "Görevler",
    altBaslik: "İş listesi",
    ikon: CheckSquareOutlined,
    yol: "/gorevler",
    izin: "gorev.gor",
    grup: "takip",
  },
  // --- Bakım ---------------------------------------------------------------
  {
    id: "/bakim",
    baslik: "Planlı Bakım",
    altBaslik: "Sözleşme ve dönemler",
    ikon: ScheduleOutlined,
    yol: "/bakim",
    izin: "bakim.gor",
    grup: "bakim",
  },
  {
    id: "kpi:bakim_acik",
    baslik: "Açık Bakım İşleri",
    altBaslik: "Planlı bakım (PB)",
    ikon: ScheduleOutlined,
    yol: "/servis-isleri?kpi=bakim_acik",
    izin: "takip.gor",
    grup: "bakim",
    kpi: { tur: "panel", kod: "bakim_acik" },
    kpiBirimi: "iş",
    ek: true,
  },
  {
    id: "kpi:bakim_geciken",
    baslik: "Geciken Bakım",
    altBaslik: "Hedef tarihi geçmiş",
    ikon: AlertOutlined,
    yol: "/servis-isleri?kpi=bakim_geciken",
    izin: "takip.gor",
    grup: "bakim",
    kpi: { tur: "panel", kod: "bakim_geciken" },
    kpiBirimi: "iş",
    ek: true,
  },
  {
    id: "/atolye",
    baslik: "Atölye",
    altBaslik: "Atölye kabul ve onarım",
    ikon: BuildOutlined,
    yol: "/atolye",
    izin: "atolye.gor",
    grup: "bakim",
  },
  // --- Operasyon -----------------------------------------------------------
  {
    id: "/operasyon",
    baslik: "Operasyon Merkezi",
    altBaslik: "Tayin ve SLA takibi",
    ikon: AlertOutlined,
    yol: "/operasyon",
    izin: "operasyon.gor",
    grup: "operasyon",
  },
  {
    id: "/zaman-takibi",
    baslik: "Zaman Takibi",
    ikon: ClockCircleOutlined,
    yol: "/zaman-takibi",
    izin: "servis_rapor.gor",
    // Sayfa `servis.gor` + `servis_rapor.gor` ister (ZamanTakibi/ServisRaporlari).
    izinHepsi: ["servis.gor"],
    grup: "operasyon",
  },
  // --- Depo ve Kiralama ----------------------------------------------------
  {
    id: "/kiralamalar",
    baslik: "Kiralamalar",
    ikon: InboxOutlined,
    yol: "/kiralamalar",
    izin: "kiralama.gor",
    grup: "depo",
  },
  {
    id: "/kiralik-envanter",
    baslik: "Kiralık Envanter",
    ikon: DatabaseOutlined,
    yol: "/kiralik-envanter",
    izin: "kiralama.gor",
    grup: "depo",
  },
  // 2026-12-04: ikinci el malzeme ve marka/model bazında kiralama stoğu.
  {
    id: "/kiralama-depo",
    baslik: "Kiralama Depo",
    ikon: DatabaseOutlined,
    yol: "/kiralama-depo",
    izin: "kiralama.gor",
    grup: "depo",
  },
  {
    id: "/yedek-parca",
    baslik: "Yedek Parça",
    ikon: AppstoreOutlined,
    yol: "/yedek-parca",
    izin: "parca.gor",
    grup: "depo",
  },
  // --- Raporlar ve Maliyet -------------------------------------------------
  {
    id: "/servis-raporlari",
    baslik: "Servis Raporları",
    ikon: FundOutlined,
    yol: "/servis-raporlari",
    izin: "servis_rapor.gor",
    // Sayfa `servis.gor` + `servis_rapor.gor` ister (ZamanTakibi/ServisRaporlari).
    izinHepsi: ["servis.gor"],
    grup: "raporlar",
  },
  {
    id: "/servis-maliyet",
    baslik: "Servis Maliyet",
    ikon: WalletOutlined,
    yol: "/servis-maliyet",
    izin: "maliyet.gor",
    grup: "raporlar",
  },
  {
    id: "/fatura-devri",
    baslik: "Fatura Devri",
    ikon: FileDoneOutlined,
    yol: "/fatura-devri",
    izin: "tahsilat.gor",
    grup: "raporlar",
  },
  // KARARLAR 2026-11-09 S2.2 / S4.2: satışçının kendi teklif sonuçları ve
  // kabul edilen satışlarının servis işi aşamaları (menüde Satış ve Müşteri).
  {
    id: "/tekliflerim",
    baslik: "Tekliflerim",
    altBaslik: "Sonuç ve kazanma oranı",
    ikon: ProfileOutlined,
    yol: "/tekliflerim",
    izin: "teklif.gor",
    grup: "raporlar",
  },
  {
    id: "/satislarim",
    baslik: "Satışlarımın Durumu",
    altBaslik: "Kurulum ve teslimat aşamaları",
    ikon: CheckSquareOutlined,
    yol: "/satislarim",
    izin: "teklif.gor",
    grup: "raporlar",
  },
  {
    id: "/servis-ana-veri",
    baslik: "Ana Veri Kalitesi",
    ikon: AuditOutlined,
    yol: "/servis-ana-veri",
    // Dalga 3 (TS-188): Veri Kalitesi sayfası `servis_rapor.gor` ile de açılır.
    izin: ["hesap.birlestir", "servis_rapor.gor"],
    grup: "raporlar",
  },
  // --- İnsan Kaynakları ----------------------------------------------------
  {
    id: "/personel",
    baslik: "Personel",
    ikon: TeamOutlined,
    yol: "/personel",
    izin: "personel.gor",
    grup: "ik",
  },
  {
    id: "/egitim",
    baslik: "Eğitim ve Gelişim",
    ikon: ReadOutlined,
    yol: "/egitim",
    izin: "egitim.gor",
    grup: "ik",
  },
  {
    id: "/gelisim-kartim",
    baslik: "Gelişim Kartım",
    ikon: IdcardOutlined,
    yol: "/gelisim-kartim",
    izin: "egitim.kendim",
    grup: "ik",
    kisisel: true,
  },
  {
    id: "/ik-belgeler",
    // "Belgelerim" (gelen kutusu) ile karışmasın: bu ekran İK'nın gönderim tarafı.
    baslik: "Belge Gönderimi",
    altBaslik: "Bordro ve form gönder, imzayı takip et",
    ikon: SolutionOutlined,
    yol: "/ik-belgeler",
    izin: ["bordro.yonet", "ik_belge.yonet"],
    grup: "ik",
  },
  {
    // Herkese açık: kişi kendi bordrosunu/belgesini görür (izin değil kimlik, §11).
    // KARARLAR 2026-11-20 §7: herkes kendi iznini girer; onaycı "Onayımda" sekmesinde.
    id: "/izin-talepleri",
    baslik: "İzin Talepleri",
    altBaslik: "İzin iste, onayla",
    ikon: CalendarOutlined,
    yol: "/izin-talepleri",
    izin: [],
    grup: "ik",
  },
  {
    // 2026-12-21: herkes kendi yolculuğunu ve masrafını; müdür/finans onayı ve kapanış.
    id: "/harcirah",
    baslik: "Yol Harcırahı",
    altBaslik: "Görevlendirme onayı, avans, fişli masraf",
    ikon: CarOutlined,
    yol: "/harcirah",
    izin: [],
    grup: "ik",
  },
  {
    // İK ekleri 2026-12-16 (O1/R1): herkese açık; düzenleme İK'da (personel.yaz).
    id: "/rehber",
    baslik: "Şirket Rehberi",
    altBaslik: "Dahili, iş cep, e-posta",
    ikon: ContactsOutlined,
    yol: "/rehber",
    izin: [],
    grup: "ik",
  },
  {
    // PDKS aşama 1 (2026-12-16): herkes kendi devamını, yönetici ekibini, İK hepsini görür.
    id: "/devam",
    baslik: "Devam Takibi",
    altBaslik: "Giriş-çıkış, geç kalma",
    ikon: FieldTimeOutlined,
    yol: "/devam",
    izin: [],
    grup: "ik",
  },
  {
    // 2026-12-28: herkes kendi savunmasını görür; takip ve ayar pdks.yonet.
    id: "/mesai-bildirimleri",
    baslik: "Mesai Bildirimleri",
    altBaslik: "Geç kalma, savunma",
    ikon: BellOutlined,
    yol: "/mesai-bildirimleri",
    izin: [],
    grup: "ik",
  },
  {
    // 2026-12-28: herkes kendi aracını görür; kurallar arac_takip.yonet.
    id: "/arac-kullanimi",
    baslik: "Araç Kullanımı",
    altBaslik: "Kural dışı kullanım, şehir dışı",
    ikon: CarOutlined,
    yol: "/arac-kullanimi",
    izin: [],
    grup: "ik",
  },
  {
    // İK ekleri 2026-12-16 (Z1/Z2): herkes kendi zimmetini görür; ver/iade zimmet.yonet.
    id: "/zimmetler",
    baslik: "Zimmetler",
    altBaslik: "Personel demirbaşı, iade",
    ikon: LaptopOutlined,
    yol: "/zimmetler",
    izin: [],
    grup: "ik",
  },
  {
    id: "/organizasyon",
    baslik: "Organizasyon Şeması",
    altBaslik: "Kim kime bağlı",
    ikon: ApartmentOutlined,
    yol: "/organizasyon",
    izin: [],
    grup: "ik",
  },
  {
    id: "/belgelerim",
    baslik: "Belgelerim",
    altBaslik: "Bana gönderilen bordro ve belgeler",
    ikon: FileDoneOutlined,
    yol: "/belgelerim",
    izin: [],
    grup: "ik",
    kisisel: true,
  },  // --- Mobilite (canlı ekranlar; adlar değişmez) ---------------------------
  { id: "/panel", baslik: "Panel", altBaslik: "Mobilite özeti", ikon: PieChartOutlined, yol: "/panel", izin: "rapor.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/hesaplar", baslik: "Cari Hesaplar", ikon: TeamOutlined, yol: "/hesaplar", izin: "hesap.gor", grup: "mobilite" },
  { id: "/urunler", baslik: "Ürün Kataloğu", ikon: ContainerOutlined, yol: "/urunler", izin: "urun.gor", grup: "mobilite" },
  { id: "/cihazlar", baslik: "Cihazlar", ikon: HddOutlined, yol: "/cihazlar", izin: "cihaz.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/depolar", baslik: "Depolar ve Lokasyonlar", ikon: DatabaseOutlined, yol: "/depolar", izin: ["cihaz.gor", "kiralama.gor", "parca.gor"], grup: "depo" },
  { id: "/stok", baslik: "Stok ve Transfer", ikon: ContainerOutlined, yol: "/stok", izin: "cihaz.gor", grup: "depo" },
  { id: "/hatlar", baslik: "Hatlar (SIM)", ikon: WifiOutlined, yol: "/hatlar", izin: "hat.gor", grup: "depo" },
  { id: "/araclar", baslik: "Araçlar", ikon: CarOutlined, yol: "/araclar", izin: "arac.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/is-emirleri", baslik: "İş Emirleri", ikon: UnorderedListOutlined, yol: "/is-emirleri", izin: "isemri.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/hakedis", baslik: "Hak Ediş", ikon: DollarOutlined, yol: "/hakedis", izin: "hakedis.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/teklifler", baslik: "Teklifler", ikon: FileTextOutlined, yol: "/teklifler", izin: "teklif.gor", grup: "mobilite" },
  { id: "/siparisler", baslik: "Siparişler", ikon: ShoppingCartOutlined, yol: "/siparisler", izin: "siparis.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/abonelikler", baslik: "Abonelikler", ikon: SyncOutlined, yol: "/abonelikler", izin: "abonelik.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/rma", baslik: "RMA / Servis", ikon: SolutionOutlined, yol: "/rma", izin: "rma.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/satinalma", baslik: "Satın Alma", ikon: ShoppingOutlined, yol: "/satinalma", izin: "satinalma.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/tahsilat", baslik: "Tahsilat", ikon: DollarOutlined, yol: "/tahsilat", izin: "tahsilat.gor", grup: "mobilite", yalnizMobilite: true },
  { id: "/raporlar", baslik: "Raporlar", ikon: BarChartOutlined, yol: "/raporlar", izin: "rapor.gor", grup: "mobilite", yalnizMobilite: true },
  // --- Sistem Yönetimi -----------------------------------------------------
  {
    id: "/ice-aktarma",
    baslik: "İçe Aktarma",
    ikon: ImportOutlined,
    yol: "/ice-aktarma",
    izin: ["hesap.yaz", "cihaz.yaz", "hat.yaz", "arac.yaz", "hakedis.yaz", "abonelik.yaz"],
    grup: "sistem",
  },
  { id: "/kvkk", baslik: "KVKK", ikon: SafetyCertificateOutlined, yol: "/kvkk", izin: "kvkk.yonet", grup: "sistem" },
  { id: "/kullanicilar", baslik: "Kullanıcılar", ikon: UserOutlined, yol: "/kullanicilar", izin: "sistem.kullanici", grup: "sistem" },
  { id: "/ayarlar", baslik: "Parametreler", ikon: SettingOutlined, yol: "/ayarlar", izin: "sistem.ayar", grup: "sistem" },
  { id: "/denetim", baslik: "Denetim İzi", ikon: AuditOutlined, yol: "/denetim", izin: "sistem.denetim", grup: "sistem" },
  {
    id: "/eposta-kutusu",
    baslik: "E-posta Kutusu",
    altBaslik: "Servis bildirim e-postaları",
    ikon: MailOutlined,
    yol: "/eposta-kutusu",
    izin: "operasyon.yonet",
    grup: "sistem",
  },
];

/** Uygulamanın izni: dizi = "herhangi biri"; boş dizi = herkese açık. */
export function uygulamaYetkili(u: Pick<Uygulama, "izin" | "izinHepsi">, yetkili: Yetkili): boolean {
  if (u.izinHepsi && !u.izinHepsi.every((i) => yetkili(i))) return false;
  if (Array.isArray(u.izin)) return u.izin.length === 0 || u.izin.some((i) => yetkili(i));
  return yetkili(u.izin);
}

/** Sayfa kutucukları (ek süzgeç kutucukları hariç) — eski `MENU`'nün karşılığı. */
export const SAYFALAR: Uygulama[] = UYGULAMALAR.filter((u) => !u.ek);

/** `/servis-isleri/12` gibi alt yollarda da doğru uygulama bulunsun. */
export function yoldanUygulama(yol: string): Uygulama | undefined {
  return SAYFALAR.filter((u) => yol === u.yol || yol.startsWith(`${u.yol}/`)).sort(
    (a, b) => b.yol.length - a.yol.length,
  )[0];
}
