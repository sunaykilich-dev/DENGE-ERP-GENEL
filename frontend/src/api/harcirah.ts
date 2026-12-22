/**
 * Saha personeli yol harcırahı (2026-12-16) — sunucu: `backend/app/api/harcirah.py`.
 * Görevlendirme servis işine bağlıdır; tarife il grubu × personel kademesi.
 */
import { api } from "./client";
import { cokParcali } from "./ikBelgeler";

const ON = "/api/teknik-servis/harcirah";

export type UlasimTuru = "SIRKET_ARACI" | "UCAK" | "OTOBUS" | "METRO" | "YOK";
export type Kademe = "TEKNISYEN" | "SEF" | "MUHENDIS";
export type TarifeKalemi = "GUNLUK" | "KONAKLAMA" | "KM";

export interface KodAd<K extends string = string> {
  kod: K;
  ad: string;
}

export interface HarcirahSecenekleri {
  kademeler: KodAd<Kademe>[];
  kalemler: KodAd<TarifeKalemi>[];
  ulasim_turleri: KodAd<UlasimTuru>[];
}

export interface GorevGirdisi {
  personel_idler: number[];
  il: string;
  lokasyon_metni?: string | null;
  gidis_tarihi: string;
  donus_tarihi: string;
  ulasim_turu: UlasimTuru;
  arac_km?: number | null;
  bilet_tutari?: number | null;
  diger_tutar?: number | null;
  diger_notu?: string | null;
  notlar?: string | null;
  version?: number | null;
}

export interface KisiHesabi {
  personel_id: number;
  personel: string;
  kademe: Kademe;
  kademe_adi: string;
  gun: number;
  gece: number;
  gunluk_birim: number;
  gunluk_toplam: number;
  konaklama_birim: number;
  konaklama_toplam: number;
  bilet: number;
  toplam: number;
}

export interface HesapOzeti {
  gunluk: number;
  konaklama: number;
  ulasim: number;
  arac: number;
  bilet: number;
  diger: number;
  toplam: number;
}

export interface Hesap {
  il: string;
  il_grubu: string | null;
  gun: number;
  gece: number;
  kisiler: KisiHesabi[];
  ozet: HesapOzeti;
  km_birim: number | null;
  arac_km: number | null;
}

export interface Gorevlendirme extends Hesap {
  id: number;
  version: number;
  is_id: number;
  lokasyon_metni: string | null;
  gidis_tarihi: string;
  donus_tarihi: string;
  ulasim_turu: UlasimTuru;
  ulasim_adi: string;
  bilet_tutari: number | null;
  diger_tutar: number | null;
  diger_notu: string | null;
  notlar: string | null;
  hesaplandi_at: string;
  durum: GorevDurumu;
  durum_adi: string;
  red_gerekcesi: string | null;
  red_adimi: GorevDurumu | null;
}

export interface IsGorevlendirmesi {
  gorevlendirme: Gorevlendirme | null;
  oneri: { il: string | null; lokasyon_metni: string | null };
}

export interface HarcirahTarifesi {
  id: number;
  kalem: TarifeKalemi;
  kalem_adi: string;
  il_grubu_id: number | null;
  il_grubu: string | null;
  kademe: Kademe | null;
  kademe_adi: string | null;
  tutar: number;
  valid_from: string;
  valid_to: string | null;
  gerekce: string | null;
  giren: string | null;
}

export interface IlGrubu {
  id: number;
  kod: string;
  ad: string;
  varsayilan: boolean;
  iller: string[];
}

// --- Onay, avans, masraf ve kapanış (2026-12-21) ---------------------------------

export type GorevDurumu =
  | "TASLAK"
  | "MUDUR_ONAYINDA"
  | "FINANS_ONAYINDA"
  | "ONAYLANDI"
  | "MASRAF_FINANSTA"
  | "KAPANDI";
export type MasrafKalemi = "KONAKLAMA" | "ULASIM" | "YAKIT" | "DIGER";

export const DURUM_RENGI: Record<GorevDurumu, string> = {
  TASLAK: "default",
  MUDUR_ONAYINDA: "gold",
  FINANS_ONAYINDA: "orange",
  ONAYLANDI: "blue",
  MASRAF_FINANSTA: "purple",
  KAPANDI: "green",
};

export interface Masraf {
  id: number;
  user_id: number;
  kalem: MasrafKalemi;
  kalem_adi: string;
  tarih: string;
  tutar: number;
  aciklama: string | null;
  dosya_adi: string;
  mime_type: string;
  red_gerekcesi: string | null;
  reddedildi_at: string | null;
  created_at: string;
}

export interface KisiOzeti {
  user_id: number;
  ad: string;
  kademe: Kademe;
  kademe_adi: string;
  planlanan_gun: number;
  gece: number;
  gun: number;
  gunluk_birim: number;
  gunluk_hak: number;
  masraf: number;
  reddedilen: number;
  hak: number;
  avans: number;
  avans_odendi_at: string | null;
  net: number;
  tahmini: number;
  masraf_gonderildi_at: string | null;
  iade_notu: string | null;
  odeme_at: string | null;
  masraflar?: Masraf[];
}

export interface GorevDetayi {
  id: number;
  version: number;
  is_id: number;
  so_no?: string;
  konu?: string;
  musteri?: string | null;
  il: string;
  lokasyon_metni: string | null;
  gidis_tarihi: string;
  donus_tarihi: string;
  ulasim_turu: UlasimTuru;
  ulasim_adi: string;
  durum: GorevDurumu;
  durum_adi: string;
  tahmini_toplam: number | null;
  mudur_onaylayan: string | null;
  mudur_onay_at: string | null;
  finans_onaylayan: string | null;
  finans_onay_at: string | null;
  red_gerekcesi: string | null;
  red_adimi: GorevDurumu | null;
  red_at: string | null;
  kapandi_at: string | null;
  tam: boolean;
  kisiler: KisiOzeti[];
  yetkiler: {
    ben: number;
    sef: boolean;
    mudur: boolean;
    finans: boolean;
    uye: boolean;
    masraf_girer: boolean;
  };
}

export interface GorevSatiri {
  id: number;
  is_id: number;
  so_no?: string;
  konu?: string;
  musteri?: string | null;
  il: string;
  gidis_tarihi: string;
  donus_tarihi: string;
  durum: GorevDurumu;
  durum_adi: string;
  kisi_sayisi: number;
  gonderen_sayisi: number;
  red_gerekcesi: string | null;
  tahmini_toplam?: number;
  gerceklesen_toplam?: number;
  odenmeyen_sayisi?: number;
  benim?: KisiOzeti;
}

export interface MasrafSecenekleri {
  kalemler: KodAd<MasrafKalemi>[];
  durumlar: KodAd<GorevDurumu>[];
}

const AK = "/api/harcirah";
const G = `${AK}/gorevlendirmeler`;

export const harcirahAkisApi = {
  secenekler: () => api.get<MasrafSecenekleri>(`${AK}/masraf-secenekleri`),
  liste: (kapsam: "benim" | "tum", durum?: GorevDurumu | null) => {
    const q = new URLSearchParams({ kapsam_: kapsam });
    if (durum) q.set("durum", durum);
    return api.get<GorevSatiri[]>(`${G}?${q}`);
  },
  detay: (id: number) => api.get<GorevDetayi>(`${G}/${id}`),
  onayaGonder: (id: number) =>
    api.post<GorevDetayi>(`${G}/${id}/onaya-gonder`, {}),
  geriAl: (id: number) => api.post<GorevDetayi>(`${G}/${id}/geri-al`, {}),
  mudurKarari: (id: number, onay: boolean, gerekce?: string) =>
    api.post<GorevDetayi>(`${G}/${id}/mudur-karari`, { onay, gerekce }),
  finansKarari: (id: number, onay: boolean, gerekce?: string) =>
    api.post<GorevDetayi>(`${G}/${id}/finans-karari`, { onay, gerekce }),
  avans: (id: number, uid: number, tutar: number | null) =>
    api.put<GorevDetayi>(`${G}/${id}/kisiler/${uid}/avans`, { tutar }),
  masrafEkle: (
    id: number,
    m: {
      kalem: MasrafKalemi;
      tarih: string;
      tutar: number;
      aciklama?: string | null;
    },
    fis: File,
  ) => {
    const f = new FormData();
    f.append("kalem", m.kalem);
    f.append("tarih", m.tarih);
    f.append("tutar", String(m.tutar));
    if (m.aciklama) f.append("aciklama", m.aciklama);
    f.append("fis", fis);
    return cokParcali<GorevDetayi>(`${G}/${id}/masraflar`, f);
  },
  masrafSil: (mid: number) => api.delete<GorevDetayi>(`${AK}/masraflar/${mid}`),
  fisAdresi: (mid: number) => `${AK}/masraflar/${mid}/fis`,
  masrafRed: (mid: number, gerekce: string | null, kaldir = false) =>
    api.post<GorevDetayi>(`${AK}/masraflar/${mid}/red`, { gerekce, kaldir }),
  masrafGonder: (id: number) =>
    api.post<GorevDetayi>(`${G}/${id}/masraf-gonder`, {}),
  iade: (id: number, uid: number, notu: string) =>
    api.post<GorevDetayi>(`${G}/${id}/kisiler/${uid}/iade`, { notu }),
  kapanisaGonder: (id: number, gercek_gunler: Record<number, number>) =>
    api.post<GorevDetayi>(`${G}/${id}/kapanisa-gonder`, { gercek_gunler }),
  kapanisKarari: (id: number, onay: boolean, gerekce?: string) =>
    api.post<GorevDetayi>(`${G}/${id}/kapanis-karari`, { onay, gerekce }),
  odeme: (id: number, uid: number, geri_al = false) =>
    api.post<GorevDetayi>(`${G}/${id}/kisiler/${uid}/odeme`, { geri_al }),
};

export const harcirahApi = {
  secenekler: () => api.get<HarcirahSecenekleri>(`${ON}/secenekler`),
  isin: (isId: number) => api.get<IsGorevlendirmesi>(`${ON}/isler/${isId}`),
  hesapla: (isId: number, g: GorevGirdisi) => api.post<Hesap>(`${ON}/isler/${isId}/hesapla`, g),
  kaydet: (isId: number, g: GorevGirdisi) => api.put<Gorevlendirme>(`${ON}/isler/${isId}`, g),
  sil: (isId: number) => api.delete<void>(`${ON}/isler/${isId}`),
  tarifeler: () => api.get<HarcirahTarifesi[]>(`${ON}/tarifeler`),
  tarifeEkle: (t: {
    kalem: TarifeKalemi;
    il_grubu_id?: number | null;
    kademe?: Kademe | null;
    tutar: number;
    gecerlilik: string;
    gerekce?: string | null;
  }) => api.post<{ id: number }>(`${ON}/tarifeler`, t),
  ilGruplari: () => api.get<IlGrubu[]>(`${ON}/il-gruplari`),
  ilGrubuYaz: (id: number, iller: string[]) =>
    api.put<IlGrubu[]>(`${ON}/il-gruplari`, { grup_id: id, iller }),
};
