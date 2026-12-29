/**
 * Servis işleri (liste, detay, durum, bekleme, sonuç, tayin, onay, panel) — API tipleri ve çağrıları.
 *
 * Sözleşme: `backend/app/api/teknik_servis.py` (D1-B Pydantic şemaları) ve
 * panel/onay iş kuralı `services/teknik_servis/panel.py`, `onay.py` (D1-C).
 * Ortak istemci: `./client`. 409 gövdesi (ör. mükerrer seri: `kod:
 * "MUKERRER"`, `mevcut_isler`) `ApiError.govde.detail` içinde taşınır.
 *
 * Sözlük adları (durum, tür, kanal ...) sunucudan `/isler/form-verileri` ile
 * gelir; buradaki sabitler yalnız renk ve sıralama içindir.
 */
import { api, type Sayfa } from "./client";
import type { SeriOkumasi } from "../components/barkod/elleGerekce";

const TS = "/api/teknik-servis";

// --- Sözlük ----------------------------------------------------------------

export interface KodAd {
  kod: string;
  ad: string;
}

export interface FormVerileri {
  birimler: KodAd[];
  turler: (KodAd & {
    kategori: string;
    seri_zorunlu: boolean;
    ekrandan: boolean;
    /** Yalnız bu birimlerde açılır (null = hepsi). */
    birimler?: string[] | null;
  })[];
  kategoriler: KodAd[];
  durumlar: KodAd[];
  durum_gruplari: Record<string, string[]>;
  oncelikler: string[];
  talep_kanallari: KodAd[];
  iliski_turleri: KodAd[];
  sonuclar: KodAd[];
  cozum_kanallari: KodAd[];
  bekleme_nedenleri: (KodAd & { aciklama_zorunlu: boolean })[];
  olay_turleri: KodAd[];
  /** Cihaz kartındaki aksesuar kutucukları (atölyeyle aynı liste; 2026-11-25). */
  aksesuar_turleri?: KodAd[];
  /** 2026-12-03: Güvenlik Servis Bakım Formu şablonları. */
  bakim_formu?: BakimFormuSozlugu;
  /** 2026-12-03: Güvenlik Teknik Servis Formu kutuları. */
  teknik_servis_formu?: { servis_turleri: KodAd[]; sonuclar: KodAd[] };
  /** 2026-12-03: birim → izinli aksesuar türleri (Güvenlik'te telsiz aksesuarı yok). */
  birim_aksesuarlari?: Record<string, string[]>;
  /** 2026-11-23: cihazlı işte açılış/kapanış seri okutması (ayar `servis_seri_okutma_zorunlu`). */
  seri_okutma?: { zorunlu: boolean; cihazli_turler: string[]; elle_gerekceleri: KodAd[] };
}

/** İşteki bir serinin kaydı; `okuma_kaynagi` null = eski kayıt (kaynak bilinmiyor). */
export interface IsSerisi {
  id: number;
  /** null: serisi henüz girilmemiş cihaz (toplu bakım, 2026-12-03). */
  seri_no: string | null;
  seri_norm: string | null;
  seri_bekliyor?: boolean;
  /** 2026-12-03: Güvenlik bakımında cihazın Servis Bakım Formu (null: istenmiyor). */
  bakim_formu?: BakimFormuKaydi | null;
  bakim_formu_tamam?: boolean;
  okuma_kaynagi?: "OKUTMA" | "ELLE" | null;
  elle_gerekce?: string | null;
  elle_aciklama?: string | null;
  /** "Okutuldu" / "Elle: <neden>" / null. */
  okuma_etiketi?: string | null;
  /** Cihaz başına bilgi (2026-11-24). Not ve müşteri şikâyeti yalnız personel görür. */
  notlar?: string | null;
  musteri_sikayeti?: string | null;
  cihaz_durumu?: CihazDurumu | null;
  cihaz_durumu_adi?: string | null;
  cihaz_durumu_aciklama?: string | null;
  onarim_bilgisi?: string | null;
  aksesuarlar?: { kind: string; qty: number; description?: string | null }[] | null;
  /** 2026-11-30: listeden ya da elle yazılan marka/model. */
  marka?: string | null;
  model?: string | null;
  /** 2026-12-04: cihaz tipi (her birimde; listeden ya da elle). */
  cihaz_tipi?: string | null;
}

export interface TeknikServisFormu {
  servis_turleri: string[];
  baslangic_saati?: string | null;
  bitis_saati?: string | null;
  yapilan_islem?: string | null;
  sonuc?: string | null;
  not?: string | null;
}

export interface BakimFormuKaydi {
  sablon: string;
  maddeler: Record<string, { sonuc: string; deger?: string }>;
  not?: string;
}

export interface BakimFormuSozlugu {
  sablonlar: { kod: string; ad: string; maddeler: { kod: string; etiket: string; baslik: boolean; olcum: boolean }[] }[];
  sonuclar: { kod: string; ad: string }[];
}

export type CihazDurumu = "CALISIYOR" | "ARIZALI" | "HASARLI" | "PARCA_EKSIK";
export const CIHAZ_DURUMLARI: { kod: CihazDurumu; ad: string }[] = [
  { kod: "CALISIYOR", ad: "Çalışıyor" },
  { kod: "ARIZALI", ad: "Arızalı" },
  { kod: "HASARLI", ad: "Fiziksel hasarlı" },
  { kod: "PARCA_EKSIK", ad: "Parçası eksik" },
];

/** Cihazın notu, şikâyeti, durumu ve onarım bilgisi (açılışta ya da sonradan). */
export interface CihazBilgisi {
  notlar?: string | null;
  musteri_sikayeti?: string | null;
  cihaz_durumu?: CihazDurumu | null;
  cihaz_durumu_aciklama?: string | null;
  onarim_bilgisi?: string | null;
  aksesuarlar?: { kind: string; qty: number; description?: string | null }[] | null;
  /** 2026-11-30: listeden ya da elle yazılan marka/model. */
  marka?: string | null;
  model?: string | null;
  /** 2026-12-04: cihaz tipi (her birimde; listeden ya da elle). */
  cihaz_tipi?: string | null;
}

export const DURUM_RENKLERI: Record<string, string> = {
  MUSTERI_TALEBI: "default",
  PLANLAMADA: "gold",
  PLANLANDI: "blue",
  YOLA_CIKILDI: "cyan",
  SAHADA: "cyan",
  ISLEMDE: "geekblue",
  ATOLYEDE: "purple",
  BEKLEMEDE: "orange",
  TAMAMLANDI: "green",
  KAPATILDI: "default",
  TEKRAR_ACILDI: "magenta",
  IPTAL: "red",
};

export const ONCELIK_RENKLERI: Record<string, string> = {
  KRITIK: "red",
  YUKSEK: "orange",
  NORMAL: "default",
};

export const ONCELIK_ADLARI: Record<string, string> = {
  KRITIK: "Kritik",
  YUKSEK: "Yüksek",
  NORMAL: "Normal",
};

export const ONAY_TURLERI = [
  { kod: "IMZA", ad: "Müşteri imzası (ekranda)" },
  { kod: "BASILI_FORM", ad: "İmzalı basılı form (fotoğraf)" },
  { kod: "SOZLU", ad: "Sözlü onay" },
  { kod: "ALINAMADI", ad: "Onay alınamadı" },
] as const;

// --- Liste / detay ---------------------------------------------------------

export interface IsSatiri {
  id: number;
  so_no: string;
  birim: string;
  tur: string;
  kategori: string;
  /** SAHA / ATOLYE (2026-12-15). */
  calisma_yeri: string;
  status: string;
  durum_grubu: string;
  oncelik: string;
  musteri: { id: number; title: string } | null;
  customer_name_raw: string | null;
  /** Tesise bağlanamayan (içe aktarılan) işin ham adresi. */
  location_raw?: string | null;
  /** 2026-12-29: kâğıt servis formundan aktarılan eski iş. */
  gecmis_kayit?: boolean;
  is_emri_veren?: string | null;
  lokasyon: { id: number; ad: string | null; il: string | null } | null;
  konu: string;
  seriler: string[];
  /** 2026-12-04: işteki cihazların tipleri (tekrarsız). */
  cihaz_tipleri?: string[];
  talep_kanali: string | null;
  reported_at: string | null;
  created_at: string;
  completed_at: string | null;
  closed_at: string | null;
  sorumlu: { id: number; ad: string | null } | null;
  ekip_sayisi: number;
  /** Kaydı açan personel (yoksa null: içe aktarma/sistem). */
  acan?: { id: number; ad: string | null } | null;
  iletisim_ad: string | null;
  iletisim_telefon: string | null;
  aktif_bekleme: string | null;
  reopen_count: number;
  /** M1.7: kapanmış işin devamı olarak açıldıysa önceki iş. */
  onceki_is_id: number | null;
  /** Faz A kalite onayı anı (null = verilmedi). */
  kalite_onay_at: string | null;
  version: number;
  /** Kullanıcının yetkili olduğu durum geçişleri (listedeki sağ tık / ⋯ menüsü). */
  gecisler?: Gecis[];
}

/** Bağlı iş satırı; kapsam dışı işin numarası maskelidir (`id` null). */
export interface BagliIsSatiri {
  id: number | null;
  so_no: string;
  iliski_turu: string | null;
  status: string | null;
  kapsam_disi: boolean;
}

export interface BagliIsler {
  ust: BagliIsSatiri | null;
  alt: BagliIsSatiri[];
  onceki: BagliIsSatiri | null;
  sonrakiler: BagliIsSatiri[];
}

export interface KaliteDurumu {
  onay_at: string | null;
  onaylayan: { id: number; ad: string | null } | null;
  notu: string | null;
  /** İş tamamlanmış ve onay verilmemiş. */
  bekliyor: boolean;
  /** Bu kullanıcı şimdi onay verebilir mi (izin + görevler ayrılığı). */
  verebilir: boolean;
  engel: string | null;
}

export interface EkipUyesi {
  user_id: number;
  ad: string;
  giris_acik: boolean;
  saha_rolu?: string | null;
  rol: "SEF" | "TEKNISYEN";
  is_lead: boolean;
  assigned_at: string;
}

export interface Gecis {
  hedef: string;
  ad: string;
  uc: string;
  yetkili: boolean;
}

/** Telsiz frekans programlama kaydı (2026-12-15; yalnız Frekans Ayarlama işi). */
export interface Programlama {
  version: number;
  siparis: { id: number; no: string } | null;
  siparis_no: string | null;
  irsaliye_no: string | null;
  satis_temsilcisi: { id: number; ad: string } | null;
  cikis_tarihi: string | null;
  teslim_alan: string | null;
  programlama_turu: string;
  programlama_turu_ad: string;
  programlama_tarihi: string | null;
  notlar: string | null;
  cihaz_adedi: number;
  /** Yalnız maliyet görme yetkisinde gelir. */
  programlama_maliyeti_usd?: number | string | null;
  programlama_maliyet_toplam_usd?: number | string | null;
}

export interface ProgramlamaGirdisi {
  siparis_id?: number | null;
  siparis_no?: string | null;
  irsaliye_no?: string | null;
  satis_temsilcisi_id?: number | null;
  cikis_tarihi?: string | null;
  teslim_alan?: string | null;
  programlama_turu?: string | null;
  programlama_tarihi?: string | null;
  birim_maliyet_usd?: string | null;
  notlar?: string | null;
}

export interface SiparisSecenegi {
  id: number;
  no: string;
  tarih: string;
  musteri: { id: number; title: string };
  temsilci: { id: number; ad: string | null } | null;
  kalemler: { aciklama: string; marka: string | null; model: string | null; adet: number }[];
}

export const PROGRAMLAMA_TURLERI = [
  { kod: "YENI", ad: "Yeni programlama" },
  { kod: "YENIDEN", ad: "Yeniden programlama" },
  { kod: "FREKANS_DEGISIKLIGI", ad: "Frekans değişikliği" },
  { kod: "ARIZA_SONRASI", ad: "Arıza sonrası programlama" },
];

export interface IsDetayi extends Omit<IsSatiri, "seriler"> {
  /** Frekans Ayarlama işinde programlama kaydı; başka türde null. */
  programlama?: Programlama | null;
  gecmis_bilgi?: GecmisBilgi | null;
  arac_plaka?: string | null;
  address_id: number | null;
  /** 2026-12-03: Güvenlik Teknik Servis / Servis Bakım Formu sıra no. */
  customer_id: number | null;
  contact_id: number | null;
  irtibat: { id: number; full_name: string; unvan: string | null; telefon: string | null } | null;
  proje: string | null;
  sistem: string | null;
  /** Haberleşme saha işinin niteliği (çoktan seçmeli); diğer işlerde null. */
  nitelikler: string[] | null;
  nitelik_sorulur: boolean;
  /** Kurulum/montaj işi değilse null; değilse kapanışı engelleyen eksik alanlar. */
  role_montaj_eksik: string[] | null;
  /** KARARLAR §12: arıza işinde kütük bilgisi kuralı (FREKANS / SERI), değilse null. */
  cihaz_bilgisi_kurali: "FREKANS" | "SERI" | null;
  /** Kural yoksa null; varsa kapanışı engelleyen eksikler. */
  cihaz_bilgisi_eksik: string[] | null;
  /** Cihazsız açılan iş (jeneratör gibi): seri istenmez (2026-12-25). */
  cihazsiz?: boolean;
  aciklama: string | null;
  seriler: IsSerisi[];
  /** Cihazlı işte açılışta ve kapanışta seri okutulur (ayar açık, tür cihazlı). */
  seri_okutma_zorunlu?: boolean;
  ekip: EkipUyesi[];
  bekleme: {
    id: number;
    neden: string;
    neden_adi: string;
    aciklama: string | null;
    onceki_durum: string;
    started_at: string;
    beklenen_bitis_at: string | null;
    sla_durdurur: boolean;
  } | null;
  bekleme_dk_toplam: number;
  sonuc: {
    id: number;
    sonuc: string;
    cozum_kanali: string;
    yapilan_islem: string;
    ariza_nedeni_id: number | null;
    ariza_nedeni: string | null;
    saha_seri_no: string | null;
    saha_bolge: string | null;
    created_at: string;
    /** Kapanışta okutulan cihaz serisi (2026-11-23). */
    kapanis_seri_no?: string | null;
    kapanis_okuma?: { okuma_kaynagi: string; elle_gerekce: string | null; elle_aciklama: string | null; etiket: string | null } | null;
    /** Kapanış serisi açılıştakinden farklı (engellemez, uyarı). */
    kapanis_seri_farkli?: boolean;
  } | null;
  first_completed_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  equipment_id: number | null;
  iliskili_isler: BagliIsler;
  kalite: KaliteDurumu;
  /** TAM / KISMI / EKSIK / BEKLENMIYOR — kayıt yoksa EKSIK (0 değil). */
  sure_durumu: string;
  sonraki_durumlar: string[];
  gecisler: Gecis[];
  updated_at: string;
  /**
   * Açılış uyarıları. `AYNI_LOKASYON` tek kayıt döner: `adet` + `isler`
   * (KARARLAR 2026-11-04 §6.10); `so_no`/`id` ilk iş (geri uyum).
   */
  uyarilar?: AcilisUyarisi[];
}

export interface AcilisUyarisi {
  kod: string;
  /** `YETKINLIK` (açılışta tayin uyarısı) metni. */
  mesaj?: string;
  so_no: string;
  id: number;
  adet?: number;
  isler?: { id: number; so_no: string }[];
}

export interface IsSuzgeci {
  birim?: string;
  kategori?: string;
  tur?: string;
  durum?: string[];
  durum_grubu?: string;
  oncelik?: string;
  musteri_id?: number;
  adres_id?: number;
  teknisyen_id?: number;
  /** Ana Panel: aktif ŞEF tayini olan işler. */
  sef_id?: number;
  atanmamis?: boolean;
  bas?: string;
  bit?: string;
  q?: string;
  kapali_dahil?: boolean;
  kpi?: string;
  donem?: string;
  siralama?: string;
  /** Faz A: "BEKLEYEN" = kalite onayı bekleyenler, "ONAYLI". */
  kalite?: string;
  /**
   * Geçerli sonuç süzgeci (rol testi tur 2 O11): `TEKLIF_SUNULACAK` = sonucu
   * "teklif sunulacak" olan işler (satış destek "teklif hazırlanacak" listesi).
   */
  sonuc?: string;
  /** Çalışma yeri (2026-12-15): SAHA / ATOLYE; "TUMU" sunucuya gönderilmez. */
  alan?: string;
  /** Yalnız kâğıt formdan aktarılan geçmiş kayıtlar. */
  gecmis?: boolean;
}

/** Geçmiş servis kaydının formlardan gelen ayrıntısı. */
export interface GecmisBilgi {
  gidisler?: {
    tarih?: string;
    baslangic?: string;
    bitis?: string;
    form_no?: string;
    teknisyenler?: string;
    imzalayan?: string;
    is_emri_veren?: string;
    plaka?: string;
    planlanan_is?: string;
    yapilan?: string;
    sonuc?: string;
    foto?: string;
  }[];
  cihazlar?: { model?: string; seri?: string; supheli?: string }[];
  parcalar?: { parca?: string; adet?: string }[];
  form_no?: string;
  formdaki_durum?: string;
  kalan_is?: string;
  kontrol?: string;
  plakalar?: string;
  teknisyenler?: string;
  ek_iletisim?: string;
}

export function suzgecParametreleri(s: IsSuzgeci): URLSearchParams {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(s)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    if (k === "alan" && v === "TUMU") continue;
    if (Array.isArray(v)) v.forEach((x) => p.append(k, String(x)));
    else p.set(k, String(v));
  }
  return p;
}

export interface IsGirdisi {
  birim: string;
  tur: string;
  konu: string;
  customer_id: number;
  address_id?: number | null;
  contact_id?: number | null;
  oncelik?: string;
  talep_kanali?: string | null;
  reported_at?: string | null;
  iletisim_ad?: string | null;
  iletisim_telefon?: string | null;
  proje?: string | null;
  sistem?: string | null;
  aciklama?: string | null;
  seriler?: string[];
  /** Serilerin nasıl girildiği (cihazlı işte zorunlu; `seriler`'e ayrıca yazılmaz). */
  seri_okumalari?: SeriOkumasi[];
  iliskili_is_id?: number | null;
  iliski_turu?: string | null;
  mukerrer_gec?: boolean;
  /**
   * Geçiş/içe aktarma kaydı (`servis.gecis_kaydi`, KARARLAR 2026-11-04 §6.11):
   * bildirim tarihi 7 günden eski olabilir, SLA ölçülmez; gerekçe ≥10 karakter.
   */
  gecis_kaydi?: boolean;
  gecis_gerekcesi?: string | null;
  /** Haberleşme saha işinde zorunlu, çoktan seçmeli (KARARLAR §10). */
  nitelikler?: string[] | null;
  /** SAHA / ATOLYE; verilmezse türün varsayılanı (frekans ayarlama ATOLYE). */
  calisma_yeri?: string | null;
  /** Frekans Ayarlama işinin programlama kaydı (aynı işlemde yazılır). */
  programlama?: ProgramlamaGirdisi;
  /** Açılışta tayin (yalnız `servis.planla`; kurallar `/atama` ile aynı). */
  atamalar?: AtamaSatiri[];
  /** Cihaz başına bilgi (seriye göre eşlenir). */
  cihaz_bilgileri?: (CihazBilgisi & { seri_no: string })[];
  /** 2026-12-03: seri olmadan açılan cihaz grupları (marka/model + adet). */
  cihaz_gruplari?: { marka: string; model: string; adet: number }[];
  /** 2026-12-03: seri sonra girilecek tek tek cihazlar (açılıştaki kartlar). */
  serisiz_cihazlar?: (CihazBilgisi & { bakim_sablonu?: string })[];
}

/** Haberleşme saha işinin niteliği (sunucu `role_montaj.NITELIK_ADLARI` ile aynı). */
export const HABERLESME_NITELIKLERI: { kod: string; ad: string }[] = [
  { kod: "KURULUM", ad: "Kurulum" },
  { kod: "MONTAJ", ad: "Montaj" },
  { kod: "DEMONTAJ", ad: "Demontaj" },
  { kod: "ARIZA", ad: "Arıza" },
  { kod: "BAKIM", ad: "Bakım" },
  { kod: "PROGRAMLAMA", ad: "Programlama / frekans ayarı" },
  { kod: "KESIF", ad: "Keşif" },
  { kod: "DIGER", ad: "Diğer" },
];
export const nitelikSorulur = (birim?: string, tur?: string) =>
  birim === "HABERLESME" && !!tur && tur !== "ATOLYE";

export interface RoleMontajAlani {
  kod: string;
  ad: string;
  grup: string;
  tip: "metin" | "sayi" | "tarih" | "secim" | "frekans" | "personel";
  secenekler: string[] | null;
  kosul: { alan: string; degerler: string[]; mod?: string[] } | null;
  zorunlu: boolean;
  ipucu: string | null;
}

export interface RoleMontajDurumu {
  uygulanir: boolean;
  kayitli: boolean;
  version: number | null;
  alanlar: RoleMontajAlani[];
  degerler: Record<string, string | number | string[]>;
  /** "Montajı yapan" çoklu seçiminin seçenekleri (işin ekibi + tayin edilebilir personel). */
  personel_secenekleri: string[];
  toplam_telsiz: number | null;
  eksikler: string[];
}

/** Kütükteki cihaz özeti (KARARLAR §12). */
export interface KutukCihazi {
  id: number;
  equipment_type: string;
  brand: string | null;
  model: string | null;
  serial_no: string | null;
  /** Kayıtlı frekans (Haberleşme): kütükten ya da son röle montaj kaydından. */
  frekans: Record<string, string> | null;
}

export interface CihazBilgisiDurumu {
  kural: "FREKANS" | "SERI" | null;
  seri_no: string | null;
  ekipman: KutukCihazi | null;
  frekans: Record<string, string>;
  /** KUTUK / ROLE_MONTAJ: kütükten otomatik geldi; TEKNISYEN: sahada girildi. */
  kaynak: "KUTUK" | "ROLE_MONTAJ" | "TEKNISYEN" | null;
  version: number | null;
  cihazsiz?: boolean;
  eksikler: string[];
  alanlar: RoleMontajAlani[];
}

/** Kapanmış işe bağlı yeni iş (M1.7); verilmeyen alan önceki işten gelir. */
export interface BagliIsGirdisi {
  konu?: string;
  aciklama?: string | null;
  tur?: string;
  oncelik?: string;
  talep_kanali?: string;
  iletisim_ad?: string | null;
  iletisim_telefon?: string | null;
  address_id?: number | null;
  contact_id?: number | null;
  seriler?: string[];
  mukerrer_gec?: boolean;
  /** Bağın türü (rol testi tur 2 B8); verilmezse yalnız "devamı" bağı kurulur. */
  iliski_turu?: BagliIsIliskisi | null;
}

/** Bağlı yeni işin önceki işle ilişkisi (`BagliIsIn.iliski_turu`). */
export type BagliIsIliskisi = "TEKRAR_ARIZA" | "BAKIM_BULGUSU" | "DEVAM";
export const BAGLI_IS_ILISKILERI: { kod: BagliIsIliskisi; ad: string; ipucu: string }[] = [
  { kod: "TEKRAR_ARIZA", ad: "Tekrar arıza", ipucu: "Aynı arıza yeniden oluştu (tekrar arıza raporuna girer)" },
  { kod: "BAKIM_BULGUSU", ad: "Bakım bulgusu", ipucu: "Bakımda görülen bulgu için açılan iş" },
  { kod: "DEVAM", ad: "Devam işi", ipucu: "Önceki işin devamı (ek ziyaret, kalan iş)" },
];

/** Toplu kalite onayı yanıtı: kısmi sonuç bilinçli (atlananlar nedeniyle). */
export interface TopluKaliteSonucu {
  /** `adim` yalnız toplu onayda: "kalite" (lider onayı) ya da "kapanis" (son onay). */
  onaylanan: { id: number; so_no: string; adim?: "kalite" | "kapanis" }[];
  atlanan: { id: number; so_no: string | null; neden: string }[];
}

export interface TopluDurumSonucu {
  tasinan: { id: number; so_no: string }[];
  atlanan: { id: number; so_no: string | null; neden: string }[];
}

export interface UzaktanGirdisi extends IsGirdisi {
  cozum_kanali: "TELEFON" | "UZAKTAN";
  yapilan_islem: string;
  ariza_nedeni_id?: number | null;
}

export interface MukerrerSonucu {
  mukerrer: { id: number; so_no: string; konu?: string; status?: string }[];
  kapsam_disi_var: boolean;
  ayni_lokasyon: { id: number; so_no: string }[];
}

// --- Geçmiş, bekleme, onay --------------------------------------------------

export interface Olay {
  id: number;
  olay_turu: string;
  olay_adi: string;
  eski_durum: string | null;
  yeni_durum: string | null;
  ozet: string;
  veri: Record<string, unknown> | null;
  kisiler: Record<string, unknown> | null;
  kullanici: { id: number; ad: string | null } | null;
  olusma_zamani: string;
}

export interface BeklemeSatiri {
  id: number;
  neden: string;
  neden_adi: string;
  aciklama: string | null;
  onceki_durum: string;
  started_at: string;
  beklenen_bitis_at: string | null;
  released_at: string | null;
  sure_dk: number | null;
  sla_durdurur: boolean;
  otomatik_kapandi: boolean;
  kapanis_notu: string | null;
}

export interface Onay {
  id: number;
  service_order_id: number;
  tur: string;
  imzalayan_ad: string | null;
  imzalayan_unvan: string | null;
  ek_id: number | null;
  eksik_nedeni: string | null;
  gecersiz_kilan_id: number | null;
  onay_grubu: string | null;
  approved_at: string;
}

export interface OnayGirdisi {
  tur: string;
  imzalayan_ad?: string | null;
  imzalayan_unvan?: string | null;
  ek_id?: number | null;
  eksik_nedeni?: string | null;
}

export interface SonucGirdisi {
  sonuc: string;
  cozum_kanali: string;
  yapilan_islem: string;
  ariza_nedeni_id?: number | null;
  saha_seri_no?: string | null;
  saha_bolge?: string | null;
  sure_eksik_onay?: boolean;
  /** Kapanışta okutulan cihaz serisi (cihazlı işte yerinde/atölyede tamamlarken zorunlu). */
  kapanis_okuma?: SeriOkumasi | null;
}

export interface AtamaSatiri {
  user_id: number;
  rol: "SEF" | "TEKNISYEN";
  is_lead: boolean;
}

export interface ArizaNedeni {
  id: number;
  birim: string;
  ad: string;
  sira: number;
  is_active: boolean;
}

// --- Panel -----------------------------------------------------------------

export interface PanelKutusu {
  kod: string;
  baslik: string;
  tanim: string;
  deger: number;
  yol: string;
  grup: "SERVIS" | "DONEM" | "BAKIM";
  donemsel: boolean;
  vurgu: "normal" | "uyari" | "kritik";
}

export interface PanelOzeti {
  donem: string;
  donem_adi: string;
  donem_baslangic: string;
  donem_bitis: string;
  birim: string | null;
  kutular: PanelKutusu[];
  olcumler: {
    uzaktan_oran_yuzde: number | null;
    ortalama_cozum_saat: number | null;
    cozum_olculen: number;
    cozum_tahmini: number;
  };
}

export const DONEMLER = [
  { kod: "bugun", ad: "Bugün" },
  { kod: "hafta", ad: "Bu hafta" },
  { kod: "ay", ad: "Bu ay" },
  { kod: "son30", ad: "Son 30 gün" },
] as const;

/** Liste başlığında gösterilen KPI adları (panel tanımlarıyla aynı kodlar). */
export const KPI_ADLARI: Record<string, string> = {
  acik: "Açık işler",
  plan_bekleyen: "Plan bekleyen",
  planlandi: "Planlandı",
  sahada: "Sahada",
  atolyede: "Atölyede",
  beklemede: "Beklemede",
  atanmamis: "Tayin Edilmemiş",
  kritik_acik: "Kritik açık",
  bugun_acilan: "Bugün açılan",
  bugun_planli: "Bugün planlı",
  kapanis_bekleyen: "Kapanış bekleyen",
  kritik_atanmamis: "Tayin edilmemiş kritik iş",
  kapanis_gecikmis: "Kapanışı gecikmiş iş",
  uzun_beklemede: "Uzun süredir beklemede",
  // Rol testi tur 2 (KARARLAR 2026-11-04 §7.1, §7.3): zil uyarıları.
  planlamaya_donen: "Yeniden planlanacak iş (teklif/parça sonrası)",
  kalite_reddedilen: "Kalitesi reddedilen iş",
  // Ana Panel tabanları (§7.16): "açık iş" PB hariç; durum grubuyla birlikte gelir.
  servis_isleri: "Servis işleri (planlı bakım hariç)",
  sla_riskli: "SLA riski olan işler",
  onay_bekleyen: "Bekleyen onaylar (kapanış / kalite)",
  tamamlanan: "Tamamlanan",
  uzaktan_cozulen: "Telefon/uzaktan çözülen",
  tekrar_ariza: "Tekrar arıza",
  sure_eksik: "Süre kaydı eksik",
  bakim_acik: "Açık bakım",
  bakim_bu_ay_planli: "Bu ay planlı bakım",
  bakim_geciken: "Geciken bakım",
  bakim_tamamlanan: "Tamamlanan bakım",
  // Dalga 3 rapor KPI'ları (Servis Raporları → "Servis İşleri'nde aç").
  rapor_gelen: "Gelen iş",
  rapor_cozulen: "Çözülen iş",
  rapor_iptal: "İptal edilen",
  rapor_donem_sonu_acik: "Dönem sonu açık",
  rapor_kritik_acik: "Kritik açık",
  rapor_uzaktan_cozulen: "Telefon/uzaktan çözülen",
  rapor_sure_girilen: "Süre girilen iş",
  rapor_sure_eksik: "Süre kaydı eksik",
  rapor_ilk_cozulen: "İlk kez çözülen",
  rapor_yeniden_acilan: "Yeniden açılan",
  rapor_yeniden_acilan_pb: "Yeniden açılan (PB)",
  rapor_tekrar_payda: "Tekrar arıza paydası",
  rapor_tekrar_ariza_onayli: "Tekrar arıza (onaylı)",
  rapor_tekrar_ariza_aday: "Tekrar arıza adayı (onaysız)",
  rapor_tekrar_ziyaret: "Tekrar ziyaret",
  rapor_ziyaret_kaydi_yok: "Ziyaret kaydı eksik",
  rapor_sla_zamaninda: "SLA zamanında",
  rapor_sla_asildi: "SLA aşıldı",
  rapor_sla_olculemedi: "SLA ölçülemedi",
  rapor_sla_damgasiz: "SLA damgası yok",
  rapor_bakim_acik_pb: "Açık PB",
  rapor_bakim_tamamlanan_pb: "Tamamlanan PB cihazı",
  rapor_bakim_sure_eksik_pb: "Süre kaydı eksik PB",
  rapor_bakim_aksiyon_acik: "Bakım yapıldı, aksiyon açık",
  rapor_bakim_bakimi_yapilan: "Bakımı yapılan PB",
  rapor_bakim_onaysiz_kapanis: "Onaysız PB kapanışı",
};

/** Serbest dönem aralığı (`YYYYAAGG-YYYYAAGG`) → "GG.AA.YYYY – GG.AA.YYYY"; değilse null. */
export const donemAraligiMetni = (donem: string): string | null => {
  const m = /^(\d{4})(\d{2})(\d{2})-(\d{4})(\d{2})(\d{2})$/.exec(donem);
  return m ? `${m[3]}.${m[2]}.${m[1]} – ${m[6]}.${m[5]}.${m[4]}` : null;
};

// --- Çağrılar ---------------------------------------------------------------

const isYolu = (id: number) => `${TS}/isler/${id}`;

export const ULASIM_TURLERI = [
  { value: "SIRKET_ARACI", label: "Şirket aracı" },
  { value: "UCAK", label: "Uçak" },
  { value: "METRO", label: "Metro" },
  { value: "OTOBUS", label: "Otobüs" },
] as const;

export interface UlasimBilgisi {
  zorunlu: boolean;
  /** Araç km zorunlu mu (servis_saha_km_zorunlu; varsayılan kapalı). */
  km_zorunlu: boolean;
  ulasim_turu: string | null;
  servis_arac_id: number | null;
  /** Kayıtlı plaka metni (havuzdan seçilmiş ya da elle yazılmış). */
  plaka: string | null;
  baslangic_km: number | null;
  bitis_km: number | null;
  oneri_arac_id: number | null;
  oneri_plaka: string | null;
  oneri_baslangic_km: number | null;
}

export interface UlasimGirdisi {
  ulasim_turu: string;
  servis_arac_id?: number | null;
  /** Elle yazılan plaka; havuzdaki bir araçla eşleşirse o araca bağlanır. */
  plaka?: string | null;
  baslangic_km?: number | null;
  bitis_km?: number | null;
}

export const teknikServisApi = {
  formVerileri: () => api.get<FormVerileri>(`${TS}/isler/form-verileri`),
  liste: (s: IsSuzgeci, limit: number, offset: number): Promise<Sayfa<IsSatiri>> => {
    const p = suzgecParametreleri(s);
    p.set("limit", String(limit));
    p.set("offset", String(offset));
    return api.getSayfa<IsSatiri>(`${TS}/isler?${p}`);
  },
  excelYolu: (s: IsSuzgeci) => `${TS}/isler.xlsx?${suzgecParametreleri(s)}`,
  mukerrerKontrol: (p: { seri: string[]; musteri_id?: number; adres_id?: number; haric_id?: number }) => {
    const q = new URLSearchParams();
    p.seri.forEach((s) => q.append("seri", s));
    if (p.musteri_id) q.set("musteri_id", String(p.musteri_id));
    if (p.adres_id) q.set("adres_id", String(p.adres_id));
    if (p.haric_id) q.set("haric_id", String(p.haric_id));
    return api.get<MukerrerSonucu>(`${TS}/isler/mukerrer-kontrol?${q}`);
  },
  getir: (id: number) => api.get<IsDetayi>(isYolu(id)),
  roleMontaj: (id: number) => api.get<RoleMontajDurumu>(`${isYolu(id)}/role-montaj`),
  cihazBilgisi: (id: number) => api.get<CihazBilgisiDurumu>(`${isYolu(id)}/cihaz-bilgisi`),
  cihazBilgisiKaydet: (
    id: number,
    govde: { seri_no?: string | null; frekans?: Record<string, unknown> | null; version: number | null },
  ) => api.put<CihazBilgisiDurumu>(`${isYolu(id)}/cihaz-bilgisi`, govde),
  /** Açılış formu marka/model açılır listesi (2026-11-30). */
  /** Birimin cihaz tipi önerileri (2026-12-04); listede olmayan elle yazılır. */
  cihazTipleri: (birim?: string) =>
    api.get<string[]>(`${TS}/isler/cihaz-tipleri` + (birim ? `?birim=${encodeURIComponent(birim)}` : "")),
  markaModelleri: (birim?: string) =>
    api.get<{ marka: string; modeller: string[] }[]>(
      `${TS}/isler/marka-modelleri` + (birim ? `?birim=${encodeURIComponent(birim)}` : ""),
    ),
  kutukCihazlari: (birim: string, musteriId: number, adresId?: number | null) =>
    api.get<KutukCihazi[]>(
      `${TS}/isler/kutuk-cihazlari?birim=${encodeURIComponent(birim)}&musteri_id=${musteriId}` +
        (adresId ? `&adres_id=${adresId}` : ""),
    ),
  roleMontajKaydet: (id: number, degerler: Record<string, unknown>, version: number | null) =>
    api.put<RoleMontajDurumu>(`${isYolu(id)}/role-montaj`, { degerler, version }),
  ac: (g: IsGirdisi) => api.post<IsDetayi>(`${TS}/isler`, g),
  /** Güvenlik toplu bakım: her cihaz için AYRI iş emri (2026-12-03). */
  topluBakim: (
    g: IsGirdisi & {
      gruplar: {
        marka: string;
        model: string;
        adet: number;
        cihaz_turu?: string;
        bakim_sablonu?: string;
        notlar: (string | null)[];
      }[];
    },
  ) => api.post<{ adet: number; isler: { id: number; so_no: string }[] }>(`${TS}/isler/toplu-bakim`, g),
  /** Bakım açılışı: cihaz türleri ve fiyat listesindeki modeller. */
  topluBakimKatalogu: () =>
    api.get<{
      turler: { kod: string; ad: string; formlu: boolean }[];
      modeller: { tur: string; marka: string; model: string }[];
    }>(`${TS}/isler/toplu-bakim/katalog`),
  /** Toplu bakımda tayin edilebilecekler: takım liderleri önce (planlama yetkisi istemez). */
  topluBakimAdaylari: (birim: string) =>
    api.get<{ id: number; ad: string; saha_rolu: string; takim_lideri: boolean }[]>(
      `${TS}/isler/toplu-bakim/tayin-adaylari?birim=${encodeURIComponent(birim)}`,
    ),
  uzaktanCozuldu: (g: UzaktanGirdisi) => api.post<IsDetayi>(`${TS}/isler/uzaktan-cozuldu`, g),
  /** Kütükten toplu "Servis işi aç": seçili her ekipman için bir iş (E03-11). */
  ekipmandanAc: (g: {
    ekipman_idler: number[];
    tur: string;
    konu: string;
    talep_kanali: string;
    oncelik?: string;
    aciklama?: string | null;
    iletisim_ad?: string | null;
    iletisim_telefon?: string | null;
    mukerrer_gec?: boolean;
  }) =>
    api.post<{ acilan: number; isler: { id: number; so_no: string; equipment_id: number }[] }>(
      `${TS}/isler/ekipmandan`,
      g,
    ),
  guncelle: (id: number, g: Record<string, unknown>) => api.patch<IsDetayi>(isYolu(id), g),
  programlamaGuncelle: (id: number, g: ProgramlamaGirdisi) =>
    api.put<IsDetayi>(`${isYolu(id)}/programlama`, g),
  programlamaSiparisleri: (musteriId?: number, q?: string) => {
    const p = new URLSearchParams();
    if (musteriId) p.set("musteri_id", String(musteriId));
    if (q) p.set("q", q);
    return api.get<SiparisSecenegi[]>(`${TS}/programlama/siparisler?${p}`);
  },
  programlamaTemsilcileri: () => api.get<{ id: number; ad: string }[]>(`${TS}/programlama/temsilciler`),
  seriler: (id: number, seriler: string[], gerekce?: string, seri_okumalari?: SeriOkumasi[]) =>
    api.put<IsDetayi>(`${isYolu(id)}/seriler`, { seriler, gerekce, seri_okumalari }),
  /** KARARLAR 2026-11-20 §1: saha ulaşımı ve araç km. */
  ulasim: (id: number) => api.get<UlasimBilgisi>(`${isYolu(id)}/ulasim`),
  ulasimYaz: (id: number, g: UlasimGirdisi) => api.put<UlasimBilgisi>(`${isYolu(id)}/ulasim`, g),
  durum: (id: number, hedef: string, beklenen_durum?: string, gerekce?: string) =>
    api.post<IsDetayi>(`${isYolu(id)}/durum`, { hedef, beklenen_durum, gerekce }),
  kapat: (id: number, beklenen_durum?: string, gerekce?: string) =>
    api.post<IsDetayi>(`${isYolu(id)}/kapat`, { beklenen_durum, gerekce }),
  iptal: (id: number, gerekce: string, beklenen_durum?: string) =>
    api.post<IsDetayi>(`${isYolu(id)}/iptal`, { gerekce, beklenen_durum }),
  /** Şef tamamlanmış/kapatılmış işi İşlemde ya da Planlamada durumuna çeker (2026-12-25). */
  geriAl: (id: number, version: number, hedef: string, gerekce: string) =>
    api.post<IsDetayi>(`${isYolu(id)}/geri-al`, { version, hedef, gerekce }),
  /** M1.7: arızanın devamı için kapanmış işe bağlı YENİ iş açılır. */
  bagliYeniIs: (id: number, g: BagliIsGirdisi) =>
    api.post<IsDetayi>(`${isYolu(id)}/bagli-yeni-is`, g),
  /** D3.4/G4.6: tamamlanan işe kalite onayı (kendi çalıştığı işe verilemez). */
  kaliteOnayi: (id: number, version: number, not?: string) =>
    api.post<IsDetayi>(`${isYolu(id)}/kalite-onayi`, { version, not }),
  /**
   * Kalite reddi / geri gönderme (§7.3): gerekçe ≥10; iş İŞLEMDE (kayıt
   * düzeltmesi) ya da PLANLAMADA (yeniden ziyaret) döner. 400 kısa gerekçe,
   * 403 görevler ayrılığı, 409 sürüm/onaylı/faturalı/atölye işi.
   */
  kaliteReddi: (id: number, version: number, gerekce: string, hedef: "ISLEMDE" | "PLANLAMADA") =>
    api.post<IsDetayi>(`${isYolu(id)}/kalite-reddi`, { version, gerekce, hedef }),
  /** Toplu kalite onayı (§7.3): her iş kendi `version`'ıyla; uymayanlar `atlanan`da. */
  topluKaliteOnayi: (isler: { id: number; version: number }[], not?: string) =>
    api.post<TopluKaliteSonucu>(`${TS}/isler/toplu-kalite-onayi`, { isler, not }),
  /** İş Emri Onayı toplu onayı: her işe onaylayanın sıradaki adımı (lider onayı ya da son onay/kapatma). */
  topluOnay: (isler: { id: number; version: number }[], not?: string) =>
    api.post<TopluKaliteSonucu>(`${TS}/isler/toplu-onay`, { isler, not }),
  /** Listeden toplu durum (yalnız genel saha durumları; her iş ayrı sınanır). */
  topluDurum: (isler: { id: number; version: number }[], hedef: string) =>
    api.post<TopluDurumSonucu>(`${TS}/isler/toplu-durum`, { isler, hedef }),
  /** Yönetici/şef yanlış "Yola çıktım"ı geri alır (§7.4): YOLA_CIKILDI → PLANLANDI. */
  yolaCikisGeriAl: (id: number, version: number, gerekce: string) =>
    api.post<IsDetayi>(`${isYolu(id)}/yola-cikis-geri-al`, { version, gerekce }),
  /** `beklenen_durum` ekranda görülen durum: tamamlanmış/kapatılmış işi şef böyle askıya alır. */
  beklet: (
    id: number,
    g: { neden: string; aciklama?: string; beklenen_bitis_at?: string | null; beklenen_durum?: string },
  ) =>
    api.post<IsDetayi>(`${isYolu(id)}/bekleme`, g),
  beklemeyiBitir: (id: number, not?: string) =>
    api.post<IsDetayi>(`${isYolu(id)}/bekleme/bitir`, { not }),
  beklemeler: (id: number) =>
    api.get<{ beklemeler: BeklemeSatiri[]; toplam_dk: number }>(`${isYolu(id)}/beklemeler`),
  sonuc: (id: number, g: SonucGirdisi) => api.post<IsDetayi>(`${isYolu(id)}/sonuc`, g),
  gecmis: (id: number) => api.get<Olay[]>(`${isYolu(id)}/gecmis`),
  /** Aynı cari + lokasyondaki önceki işler (2026-12-04). */
  oncekiIsler: (id: number, sinir = 20) =>
    api.get<
      {
        id: number;
        so_no: string;
        birim: string;
        tur: string;
        tur_adi: string;
        status: string;
        durum_adi: string;
        konu: string;
        tarih: string | null;
        sonuc: string | null;
        sonuc_adi: string | null;
        yapilan_islem: string | null;
        erisim: boolean;
      }[]
    >(`${isYolu(id)}/onceki-isler?sinir=${sinir}`),
  notEkle: (id: number, metin: string) => api.post<Olay>(`${isYolu(id)}/notlar`, { metin }),
  /** Cihazın notu/şikâyeti/durumu/onarım bilgisi (2026-11-24). */
  cihazNotuKaydet: (id: number, seriId: number, g: CihazBilgisi & { seri_no?: string }) =>
    api.patch<IsSerisi>(`${isYolu(id)}/cihazlar/${seriId}`, g),
  /** Cihazın Servis Bakım Formu (Güvenlik, 2026-12-03). */
  bakimFormuKaydet: (
    id: number,
    seriId: number,
    g: { sablon: string; maddeler: BakimFormuKaydi["maddeler"]; not?: string; seri_no?: string; ayni_modele: boolean },
  ) => api.put<{ yazilan: number[]; tamam: boolean }>(`${isYolu(id)}/cihazlar/${seriId}/bakim-formu`, g),
  ekip: (id: number) => api.get<EkipUyesi[]>(`${isYolu(id)}/ekip`),
  ata: (id: number, atamalar: AtamaSatiri[]) =>
    api.put<EkipUyesi[]>(`${isYolu(id)}/atama`, { atamalar }),
  /** Tekli tayin + yetkinlik uyarıları (TS-198; uyarı tayini engellemez). */
  ataUyarili: (id: number, atamalar: AtamaSatiri[]) =>
    api
      .putBaslikli<EkipUyesi[]>(`${isYolu(id)}/atama`, { atamalar }, "X-Atama-Uyarilari")
      .then(({ veri, ek }) => ({ ekip: veri, uyarilar: ek })),
  topluAta: (is_idler: number[], atamalar: AtamaSatiri[], mod: "EKLE" | "DEGISTIR") =>
    api.put<{ guncellenen: number; uyarilar?: string[] }>(`${TS}/isler/toplu-atama`, {
      is_idler,
      atamalar,
      mod,
    }),
  onaylar: (id: number) => api.get<Onay[]>(`${isYolu(id)}/onaylar`),
  onayAl: (id: number, g: OnayGirdisi) => api.post<Onay>(`${isYolu(id)}/onay`, g),
  ziyaretOnayi: (is_idler: number[], g: OnayGirdisi) =>
    api.post<Onay[]>(`${TS}/isler/ziyaret-onayi`, { ...g, is_idler }),
  servisFormuYolu: (id: number) => `${isYolu(id)}/servis-formu.pdf`,
  /** Güvenlik: Teknik Servis Formu / Servis Bakım Formu (kâğıt düzeni, 2026-12-03). */
  guvenlikFormuYolu: (id: number) => `${isYolu(id)}/guvenlik-formu.pdf`,
  teknikServisFormu: (id: number) =>
    api.get<TeknikServisFormu & { form_no: string | null; kayitli: boolean }>(`${isYolu(id)}/teknik-servis-formu`),
  teknikServisFormuKaydet: (id: number, g: TeknikServisFormu) =>
    api.put<TeknikServisFormu>(`${isYolu(id)}/teknik-servis-formu`, g),
  /** Bakım fişi (PB / plansız bakım) ve onarım fişi (arıza / atölye) — S6. */
  bakimFisiYolu: (id: number, fiyatli = false) =>
    `${isYolu(id)}/bakim-fisi.pdf${fiyatli ? "?fiyatli=true" : ""}`,
  onarimFisiYolu: (id: number, fiyatli = false) =>
    `${isYolu(id)}/onarim-fisi.pdf${fiyatli ? "?fiyatli=true" : ""}`,
  ziyaretFormuYolu: (idler: number[]) =>
    `${TS}/isler/ziyaret-formu.pdf?${idler.map((i) => `is_id=${i}`).join("&")}`,
  arizaNedenleri: (birim: string) =>
    api.get<ArizaNedeni[]>(`${TS}/tanimlar/ariza-nedenleri?${new URLSearchParams({ birim })}`),
  panel: (donem: string) =>
    api.get<PanelOzeti>(`${TS}/panel?${new URLSearchParams({ donem })}`),
};

/**
 * Ekranda çizilen imzayı (canvas PNG) işin eki olarak yükler; ek kimliğini
 * döner. Ek türü canlı `IMZA` (`MUSTERI_IMZASI` açılmaz). Onay ayrı istekte
 * bu kimlikle kaydedilir — ek ile onay ayrı tutulur ki onay değişmez kalsın.
 */
/** Ekli dosya yükler (form gövdesi); hata metni sunucudan. */
async function dosyaGonder<T>(yol: string, dosya: File, hata: string): Promise<T> {
  const govde = new FormData();
  govde.append("file", dosya);
  const res = await fetch(yol, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-Requested-With": "fetch" },
    body: govde,
  });
  if (!res.ok) {
    let mesaj = `${hata} (${res.status})`;
    try {
      const g = await res.json();
      if (typeof g?.detail === "string") mesaj = g.detail;
    } catch {
      /* gövde JSON değil */
    }
    throw new Error(mesaj);
  }
  return (await res.json()) as T;
}

/** Excel'in ilk sütunundaki seri numaraları (kayıt yazmaz; formu doldurur). */
export async function seriExcelOku(dosya: File): Promise<string[]> {
  const r = await dosyaGonder<{ seriler: string[] }>(`${TS}/seri-excel`, dosya, "Excel okunamadı");
  return r.seriler;
}

/** Codeplug dosyasını işin konfigürasyon eki olarak yükler (ham, yalnız indirilir). */
export async function codeplugYukle(soId: number, dosya: File): Promise<void> {
  await dosyaGonder(`/api/ekler/service_orders/${soId}?kind=KONFIGURASYON`, dosya, "Codeplug yüklenemedi");
}

export async function imzaYukle(soId: number, png: Blob): Promise<number> {
  const govde = new FormData();
  govde.append("file", new File([png], "imza.png", { type: "image/png" }));
  const res = await fetch(`/api/ekler/service_orders/${soId}?kind=IMZA`, {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-Requested-With": "fetch" },
    body: govde,
  });
  if (!res.ok) {
    let mesaj = `İmza yüklenemedi (${res.status})`;
    try {
      const g = await res.json();
      if (typeof g?.detail === "string") mesaj = g.detail;
    } catch {
      /* gövde JSON değil */
    }
    throw new Error(mesaj);
  }
  return ((await res.json()) as { id: number }).id;
}
