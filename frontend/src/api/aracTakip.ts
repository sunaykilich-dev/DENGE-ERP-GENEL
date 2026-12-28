/** Araç kullanım kuralları (2026-12-28). */
import { api } from "./client";
import type { WhatsappMesaji } from "./mesaiBildirim";

export interface AracIhlali {
  id: number;
  plaka: string;
  kisi: string | null;
  tur: string;
  tur_adi: string;
  gun: string;
  an: string;
  ayrinti: string;
}

export interface CikisBildirimi {
  id: number;
  plaka: string;
  bildiren: string | null;
  benim: boolean;
  baslangic: string;
  bitis: string;
  yer: string;
  neden: string;
}

export interface AracAyarlari {
  arac_bildirim_acik: boolean;
  arac_aksam_saati: string;
  arac_gece_saati: string;
  arac_sabah_saati: string;
  arac_cumartesi_saati: string;
  arac_gunluk_km_siniri: number;
  arac_izinli_iller: string[];
  arac_merkez_enlem: number | null;
  arac_merkez_boylam: number | null;
  arac_sehir_yaricap_km: number;
  arac_bildirim_yonetici_idleri: number[];
  arac_veri_saklama_gun: number;
}

const KOK = "/api/arac-takip";

export const aracTakipApi = {
  ihlaller: (ilk: string, son: string) => api.get<AracIhlali[]>(`${KOK}/ihlaller?ilk=${ilk}&son=${son}`),
  araclar: () => api.get<{ id: number; plaka: string; kisi: string | null }[]>(`${KOK}/araclar`),
  cikislar: () => api.get<CikisBildirimi[]>(`${KOK}/cikislar`),
  cikisEkle: (v: { arac_id: number; baslangic: string; bitis: string; yer: string; neden: string }) =>
    api.post<{ id: number }>(`${KOK}/cikislar`, v),
  cikisSil: (id: number) => api.delete<void>(`${KOK}/cikislar/${id}`),
  ayarlar: () =>
    api.get<{
      degerler: AracAyarlari;
      anahtar_var: boolean;
      whatsapp_acik: boolean;
      son_veri: string | null;
      kisiler: { id: number; ad: string }[];
    }>(`${KOK}/ayarlar`),
  ayarYaz: (v: Partial<AracAyarlari>) => api.patch(`${KOK}/ayarlar`, v),
  anahtarUret: () => api.post<{ anahtar: string }>(`${KOK}/anahtar`),
  mesajlar: () => api.get<WhatsappMesaji[]>(`${KOK}/mesajlar`),
};
