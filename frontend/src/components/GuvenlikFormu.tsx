/**
 * Güvenlik Sistemleri formları (2026-12-03 / 2026-12-04 sahip kararları).
 *
 * Güvenlik işinde onarım/bakım fişi ve genel servis formu yerine Denge kâğıt
 * formları: Bakım işinde "Servis Bakım Formu", diğer işlerde "Teknik Servis
 * Formu" (PR.07-FR.08; numara = iş emri no). Formda doldurulacak kutu yok:
 * bütün bilgiler işten gelir, şirket formu düzeninde PDF indirilir. Bakımda
 * cihaz maddeleri cihaz kartındaki "Bakım formu"ndan girilir.
 */
import { FilePdfOutlined } from "@ant-design/icons";
import { Button } from "antd";

import { teknikServisApi } from "../api/teknikServis";

export function guvenlikFormluMu(birim?: string | null): boolean {
  return birim === "GUVENLIK";
}

export function guvenlikFormAdi(tur?: string | null): string {
  return tur === "PLANSIZ_BAKIM" || tur === "PB" ? "Servis Bakım Formu" : "Teknik Servis Formu";
}

export default function GuvenlikFormuDugmeleri({
  isId,
  tur,
  etiket = true,
}: {
  isId: number;
  tur: string;
  etiket?: boolean;
}) {
  const ad = guvenlikFormAdi(tur);
  return (
    <Button icon={<FilePdfOutlined />} href={teknikServisApi.guvenlikFormuYolu(isId)} target="_blank" aria-label={ad}>
      {etiket ? `${ad} (PDF)` : ""}
    </Button>
  );
}
