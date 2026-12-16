/** Personel zimmeti (İK ekleri 2026-12-16, Z1/Z2). */
import { api } from "./client";

export type ZimmetKapsami = "benim" | "ekibim" | "tum";
export type OnayDurumu = "FORM_YOK" | "ONAY_BEKLIYOR" | "ONAYLANDI" | "ITIRAZ";
export type IadeDurumu = "SAGLAM" | "HASARLI" | "KAYIP";

export interface ZimmetKalemi {
  id: number;
  teslim_id: number;
  teslim_no: string;
  teslim_tarihi: string;
  kisi_id: number;
  kisi: string;
  kisi_calisiyor: boolean;
  kategori_kod: string;
  kategori: string;
  tanim: string;
  seri_no: string | null;
  adet: number;
  deger: string | null;
  cihaz_id: number | null;
  arac_id: number | null;
  onay_durumu: OnayDurumu;
  onay_durumu_adi: string;
  itiraz_gerekcesi: string | null;
  iade_tarihi: string | null;
  iade_durumu: IadeDurumu | null;
  iade_durumu_adi: string | null;
  iade_notu: string | null;
  iade_alan: string | null;
}

export interface ZimmetKalemGirdisi {
  kategori_kod: string;
  tanim: string;
  seri_no?: string | null;
  adet: number;
  deger?: string | null;
}

export interface ZimmetSuzgeci {
  kapsam: ZimmetKapsami;
  kisi_id?: number;
  durum?: "ACIK" | "IADE";
  q?: string;
}

export const ONAY_RENGI: Record<OnayDurumu, string> = {
  FORM_YOK: "default",
  ONAY_BEKLIYOR: "orange",
  ONAYLANDI: "green",
  ITIRAZ: "red",
};

export const IADE_DURUMLARI: { value: IadeDurumu; label: string }[] = [
  { value: "SAGLAM", label: "Sağlam" },
  { value: "HASARLI", label: "Hasarlı" },
  { value: "KAYIP", label: "Kayıp" },
];

export const zimmetApi = {
  kategoriler: () => api.get<{ kod: string; ad: string }[]>("/api/zimmet/kategoriler"),
  liste: (s: ZimmetSuzgeci) => {
    const p = new URLSearchParams({ kapsam: s.kapsam });
    if (s.kisi_id) p.set("kisi_id", String(s.kisi_id));
    if (s.durum) p.set("durum", s.durum);
    if (s.q) p.set("q", s.q);
    return api.get<ZimmetKalemi[]>(`/api/zimmet?${p}`);
  },
  ver: (g: {
    user_id: number;
    teslim_tarihi: string;
    aciklama?: string | null;
    kalemler: ZimmetKalemGirdisi[];
    onaya_gonder: boolean;
  }) => api.post<{ teslim_id: number; teslim_no: string; form_hatasi: string | null }>("/api/zimmet/teslimler", g),
  onayaGonder: (teslimId: number) => api.post<{ ik_belge_id: number }>(`/api/zimmet/teslimler/${teslimId}/onaya-gonder`),
  formYolu: (teslimId: number) => `/api/zimmet/teslimler/${teslimId}/form`,
  iade: (id: number, g: { durum: IadeDurumu; tarih: string; notu?: string | null }) =>
    api.post<{ id: number }>(`/api/zimmet/${id}/iade`, g),
};
