/**
 * Depo lokasyonları ve alt stoklar (KARARLAR 2026-12-11 K1–K5).
 * Alt stok = lokasyon × şirket × amaç; liste kullanıcının GÖRDÜĞÜ alt stoklardır.
 */
import { api } from "./client";

export type Amac = "SATIS" | "KIRALIK" | "SERVIS_PARCA" | "DEMO" | "IKINCI_EL";

export const AMAC_ADLARI: Record<Amac, string> = {
  SATIS: "Satış",
  KIRALIK: "Kiralık",
  SERVIS_PARCA: "Servis parça",
  DEMO: "Demo / Numune",
  IKINCI_EL: "İkinci el",
};
export const AMAC_RENKLERI: Record<Amac, string> = {
  SATIS: "blue",
  KIRALIK: "purple",
  SERVIS_PARCA: "orange",
  DEMO: "cyan",
  IKINCI_EL: "default",
};
/** Mobilite ve Araç Takip'te yalnız Satış ve Demo (K9). */
export const MOBILITE_BIRIMLERI = ["MOBILITE", "ARAC_TAKIP"];

export interface Lokasyon {
  id: number;
  kod: string;
  ad: string;
  adres: string | null;
  merkez: boolean;
  is_active: boolean;
}

export interface AltStok {
  id: number;
  code: string;
  name: string;
  lokasyon: Lokasyon | null;
  arac: boolean;
  arac_sahibi: string | null;
  birim: string | null;
  birim_adi: string;
  sirket: string | null;
  sirket_adi: string;
  amac: Amac;
  amac_adi: string;
  is_active: boolean;
}

const URL = "/api/alt-stoklar";

export const altStokApi = {
  liste: (pasifler: boolean) => api.get<AltStok[]>(`${URL}?pasifler=${pasifler}`),
  lokasyonlar: () => api.get<Lokasyon[]>(`${URL}/lokasyonlar`),
  lokasyonEkle: (g: { kod: string; ad: string; adres?: string | null }) =>
    api.post<Lokasyon>(`${URL}/lokasyonlar`, g),
  lokasyonGuncelle: (id: number, g: Partial<Pick<Lokasyon, "ad" | "adres" | "is_active">>) =>
    api.patch<Lokasyon>(`${URL}/lokasyonlar/${id}`, g),
  ekle: (g: { lokasyon_id: number; birim: string; amac: Amac; code: string; name: string }) =>
    api.post<AltStok>(URL, g),
  guncelle: (id: number, g: { name?: string; is_active?: boolean; lokasyon_id?: number }) =>
    api.patch<AltStok>(`${URL}/${id}`, g),
};
