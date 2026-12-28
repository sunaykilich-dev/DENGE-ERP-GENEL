/** Mesaiye geç kalma bildirimi ve savunma süreci (2026-12-28). */
import { api } from "./client";

export type SavunmaDurumu = "BEKLIYOR" | "VERILDI" | "IMTINA" | "GM_ONAYINDA" | "FESIH_ONAYLANDI" | "KAPATILDI";

export interface GecGun {
  gun: string;
  giris: string;
  dk: number;
}

export interface Savunma {
  id: number;
  version: number;
  user_id: number;
  ad: string;
  kendi: boolean;
  donem_adi: string;
  gec_gunler: GecGun[];
  durum: SavunmaDurumu;
  durum_adi: string;
  talep_metni: string;
  gonderildi_at: string;
  son_tarih: string;
  savunma_metni: string | null;
  savunma_at: string | null;
  imtina_metni: string | null;
  teblig_tarihi: string | null;
  /** Aşağıdakiler kişinin kendisine gönderilmez. */
  goruldu_at?: string | null;
  ulasti?: boolean;
  ik_notu?: string | null;
  gm_notu?: string | null;
  gm_karar_at?: string | null;
  gm_karar_veren?: string | null;
}

export interface MesaiAyarlari {
  pdks_mesai_baslangic: string;
  pdks_mesai_bitis: string;
  pdks_tolerans_dk: number;
  mesai_bildirim_acik: boolean;
  mesai_bildirim_saat_1: string;
  mesai_bildirim_saat_2: string;
  mesai_savunma_acik: boolean;
  mesai_savunma_esik_gun: number;
  mesai_savunma_sure_gun: number;
  savunma_talep_metni: string;
  savunma_imtina_metni: string;
}

export interface AyOzeti {
  satirlar: { user_id: number; ad: string; gun_sayisi: number; toplam_dk: number; gunler: GecGun[] }[];
  takip_edilen: number;
  pdks_kullanmayan: { id: number; ad: string }[];
  numarasiz: { id: number; ad: string }[];
  esik: number;
}

export interface WhatsappMesaji {
  id: number;
  kisi: string;
  an: string;
  metin: string;
  durum: "BEKLIYOR" | "GONDERILIYOR" | "GONDERILDI" | "HATA" | "DENEME" | "NUMARA_YOK" | "SURESI_GECTI";
  durum_adi: string;
  hata: string | null;
}

const KOK = "/api/mesai-bildirim";

export const mesaiBildirimApi = {
  ay: (yil: number, ay: number) => api.get<AyOzeti>(`${KOK}/ay?yil=${yil}&ay=${ay}`),
  ayarlar: () =>
    api.get<{ degerler: MesaiAyarlari; whatsapp_acik: boolean; whatsapp_hazir: boolean; yer_tutucular: string[] }>(
      `${KOK}/ayarlar`,
    ),
  ayarYaz: (v: Partial<MesaiAyarlari>) => api.patch(`${KOK}/ayarlar`, v),
  tatiller: () => api.get<{ id: number; gun: string; ad: string }[]>(`${KOK}/tatiller`),
  tatilEkle: (gun: string, ad: string) => api.post(`${KOK}/tatiller`, { gun, ad }),
  tatilSil: (id: number) => api.delete<void>(`${KOK}/tatiller/${id}`),
  muafiyetler: () => api.get<{ id: number; user_id: number; ad: string; neden: string }[]>(`${KOK}/muafiyetler`),
  muafiyetEkle: (user_id: number, neden: string) => api.post(`${KOK}/muafiyetler`, { user_id, neden }),
  muafiyetSil: (id: number) => api.delete<void>(`${KOK}/muafiyetler/${id}`),
  mesajlar: () => api.get<WhatsappMesaji[]>(`${KOK}/mesajlar`),
  sablonlar: () => api.get<{ ad: string; baslik: string; metin: string }[]>(`${KOK}/sablonlar`),
  deneme: () => api.post<{ mesaj: string }>(`${KOK}/whatsapp-deneme`),
  savunmalar: () => api.get<Savunma[]>(`${KOK}/savunma`),
  savunmaIslem: (id: number, islem: string, govde?: object) => api.post<Savunma>(`${KOK}/savunma/${id}/${islem}`, govde),
  yaziYolu: (id: number, tur: "talep" | "imtina") => `${KOK}/savunma/${id}/yazi?tur=${tur}`,
};
