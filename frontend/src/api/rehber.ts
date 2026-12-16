/** Şirket rehberi ve organizasyon şeması (İK ekleri, 2026-12-16). */
import { api } from "./client";
import { cokParcali } from "./ikBelgeler";

export interface RehberKisisi {
  id: number;
  ad: string;
  unvan: string | null;
  birimler: string[];
  birincil_birim: string | null;
  sirketler: { kod: string; ad: string }[];
  yonetici_id: number | null;
  dahili_no: string | null;
  is_cep: string | null;
  email: string | null;
}

export interface SemaSorunu {
  id: number;
  ad: string;
  unvan: string | null;
  birincil_birim: string | null;
  yonetici_id: number | null;
  kod: "YONETICISIZ" | "AYRILMIS_YONETICI" | "DONGU";
  aciklama: string;
}

export interface RehberAktarimSonucu {
  satir: number;
  guncellenecek: { id: number; ad: string; eski: Record<string, string | null>; yeni: Record<string, string> }[];
  degismeyen: number;
  eslesmeyen: { excel_satiri: number; kisi: string }[];
  hatali: { excel_satiri: number; kisi: string; hata: string }[];
  mukerrer_dahili: { dahili_no: string; kisiler: string[] }[];
  uygulandi: boolean;
}

export const rehberApi = {
  liste: () => api.get<RehberKisisi[]>("/api/rehber"),
  sorunlar: () => api.get<SemaSorunu[]>("/api/rehber/sorunlar"),
  iceAktar: (dosya: File, uygula: boolean) => {
    const f = new FormData();
    f.append("file", dosya);
    return cokParcali<RehberAktarimSonucu>(`/api/rehber/ice-aktar?uygula=${uygula}`, f);
  },
};

/** 05321234567 → 0532 123 45 67 */
export function cepBicimi(cep: string | null): string {
  if (!cep || cep.length !== 11) return cep ?? "";
  return `${cep.slice(0, 4)} ${cep.slice(4, 7)} ${cep.slice(7, 9)} ${cep.slice(9)}`;
}
