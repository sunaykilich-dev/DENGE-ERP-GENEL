/**
 * Saha personeli yol harcırahı (2026-12-16) — sunucu: `backend/app/api/harcirah.py`.
 * Görevlendirme servis işine bağlıdır; tarife il grubu × personel kademesi.
 */
import { api } from "./client";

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
