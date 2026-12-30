/** PDKS aşama 1 (kararlar .yerel_notlar/PDKS_KARARLAR_2026-12-16.md). */
import { ApiError, api } from "./client";
import { konumAl } from "./servisZaman";

export type Yon = "GIRIS" | "CIKIS";
export type GunDurumu = "TAM" | "GEC" | "CIKIS_YOK" | "GIRIS_YOK" | "KAYIT_YOK" | "HAFTA_SONU" | "MESAI_DISI" | "IZINLI" | "TATIL";

export interface PdksKaydi {
  id: number;
  yon: Yon | "BILINMIYOR";
  yon_adi: string;
  an: string;
  saat: string;
  kaynak: string;
  kaynak_adi: string;
  kapi: string | null;
  /** Yalnız QR kaydında: kapıya uzaklıktan. BILINMIYOR = kapının konumu girilmemiş. */
  yer_etiketi: "SIRKET" | "DIS" | "BILINMIYOR" | null;
  uzaklik_m: number | null;
  konum_durumu: string | null;
  enlem?: number;
  boylam?: number;
}

export interface GunOzeti {
  gun: string;
  durum: GunDurumu;
  durum_adi: string;
  ilk_giris: string | null;
  son_cikis: string | null;
  gec_dk: number;
  calisilan_dk: number | null;
  sirket_disi_qr: boolean;
  kayit_sayisi: number;
  kayitlar?: PdksKaydi[];
}

export interface Bugun {
  gun: string;
  takip_edilir: boolean;
  sonraki_yon: Yon;
  aydinlatma_okundu: boolean;
  kayitlar: PdksKaydi[];
  ozet: GunOzeti;
}

export interface AyOzeti {
  kisi: { id: number; ad: string };
  mesai: { baslangic: string; bitis: string; tolerans_dk: number };
  gunler: GunOzeti[];
  sayac: Partial<Record<GunDurumu, number>>;
}

type MesaiSaati = AyOzeti["mesai"];

/** Tüm personelin bir günü. */
export interface GunToplu {
  gun: string;
  mesai: MesaiSaati;
  satirlar: (GunOzeti & { kisi: { id: number; ad: string } })[];
  sayac: Partial<Record<GunDurumu, number>>;
}

/** Tüm personelin ay özeti: kişi başına bir satır. */
export interface AyToplu {
  mesai: MesaiSaati;
  satirlar: {
    kisi: { id: number; ad: string };
    sayac: Partial<Record<GunDurumu, number>>;
    gelinen_gun: number;
    gec_dk: number;
    calisilan_dk: number;
  }[];
}

/** Tüm personelin haftası (pazartesi başlar); `gunler` bugüne kadardır. */
export interface HaftaToplu {
  ilk_gun: string;
  mesai: MesaiSaati;
  satirlar: (AyToplu["satirlar"][number] & { gunler: GunOzeti[] })[];
}

export const DURUM_RENGI: Record<GunDurumu, string> = {
  TAM: "green",
  GEC: "orange",
  CIKIS_YOK: "red",
  GIRIS_YOK: "red",
  KAYIT_YOK: "default",
  HAFTA_SONU: "default",
  MESAI_DISI: "blue",
  IZINLI: "purple",
  TATIL: "default",
};

/** 409 "önce aydınlatma metnini okuyun" mu? */
export function aydinlatmaGerekli(e: unknown): boolean {
  const d = (e instanceof ApiError ? e.govde : null) as { detail?: { neden?: string } } | null;
  return d?.detail?.neden === "AYDINLATMA_GEREKLI";
}

export interface PdksKapisi {
  id: number;
  ad: string;
  tanitildi: string;
  /** ERP'nin ürettiği QR'da kapı kodu; dışarıdan tanıtılan QR'da null. */
  qr_kodu: string | null;
  enlem: number | null;
  boylam: number | null;
  yaricap_m: number;
}

/** Telefon kamerasıyla okutulan kapı QR'ının adresi (bu ERP'nin kökünden). */
export function kapiQrAdresi(kod: string): string {
  return `${window.location.origin}/pdks/okut?k=${encodeURIComponent(kod)}`;
}

export const pdksApi = {
  bugun: () => api.get<Bugun>("/api/pdks/bugun"),
  /**
   * Konum basış anında bir kez okunur. QR'da zorunlu (30 Ara kararı; sunucu
   * konumsuz QR'ı reddeder), düğmede alınamazsa kayıt yine yapılır (K7).
   */
  basis: async (yon: Yon, qr_metni?: string) => {
    const konum = await konumAl(qr_metni ? 15_000 : undefined);
    return api.post<PdksKaydi>("/api/pdks/basis", { yon, qr_metni: qr_metni ?? null, konum });
  },
  aydinlatma: () => api.get<{ surum: string; metin: string; okundu: boolean }>("/api/pdks/aydinlatma"),
  aydinlatmaOkudum: () => api.post<{ okundu: boolean }>("/api/pdks/aydinlatma/okudum"),
  kisiler: () => api.get<{ id: number; ad: string }[]>("/api/pdks/kisiler"),
  ay: (yil: number, ay: number, kisi_id?: number) => {
    const p = new URLSearchParams({ yil: String(yil), ay: String(ay) });
    if (kisi_id) p.set("kisi_id", String(kisi_id));
    return api.get<AyOzeti>(`/api/pdks/ay?${p}`);
  },
  gun: (gun: string) => api.get<GunToplu>(`/api/pdks/gun?gun=${gun}`),
  hafta: (gun: string) => api.get<HaftaToplu>(`/api/pdks/hafta?gun=${gun}`),
  ayToplu: (yil: number, ay: number) => api.get<AyToplu>(`/api/pdks/ay-toplu?yil=${yil}&ay=${ay}`),
  kapilar: () => api.get<PdksKapisi[]>("/api/pdks/kapilar"),
  kapiKonumu: (id: number, v: { enlem: number; boylam: number; yaricap_m: number }) =>
    api.put<{ id: number; ad: string }>(`/api/pdks/kapilar/${id}/konum`, v),
  kapiOlustur: (ad: string) => api.post<{ id: number; ad: string; qr_kodu: string }>("/api/pdks/kapilar/yeni-qr", { ad }),
  kapiTanit: (ad: string, qr_metni: string) => api.post<{ id: number; ad: string }>("/api/pdks/kapilar", { ad, qr_metni }),
  kapiKaldir: (id: number) => api.delete<void>(`/api/pdks/kapilar/${id}`),
};
