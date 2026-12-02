/**
 * Kiralama ekranlarında seçilebilir birimler (2026-12-02).
 *
 * Kiralama dışı birimler (Mobilite, Araç Takip) hiç çıkmaz; kalanlar
 * `menuBirimleri` ile süzülür: etkin şirketin birimleri ∩ kullanıcının
 * kapsamı — sunucunun `kapsam` kuralıyla aynı tanım. Önceden form kullanıcının
 * ham birim üyeliğine bakıyordu: kapsamı "Tümü" olan ama birim üyeliği
 * Mobilite olan kullanıcıda Birim listesi boş kalıyor, kiralama açılamıyordu;
 * envanter ekranı ise başka şirketin birimini de gösterip sunucuda 403 alıyordu.
 */
import { useSirket } from "../auth/SirketContext";
import { BIRIM_ETIKETLERI, BIRIM_KODLARI } from "../api/personel";
import { KIRALAMA_DISI_BIRIMLER } from "../api/kiralama";

export const KIRALAMA_BIRIMLERI = BIRIM_KODLARI.filter((b) => !KIRALAMA_DISI_BIRIMLER.includes(b));

export function useKiralamaBirimleri(): { value: string; label: string }[] {
  const { menuBirimleri } = useSirket();
  return KIRALAMA_BIRIMLERI.filter((b) => !menuBirimleri || menuBirimleri.has(b)).map((b) => ({
    value: b,
    label: BIRIM_ETIKETLERI[b] ?? b,
  }));
}
