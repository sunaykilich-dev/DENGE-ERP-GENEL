/**
 * Liste ekranının Excel çıktısı (2026-12-16): ekrandaki süzgeçle sunucudan
 * indirilir; dışa aktarma izni yoksa görünmez (sunucu da 403 verir).
 */
import { FileExcelOutlined } from "@ant-design/icons";
import { Button, Tooltip } from "antd";

import { useAuth } from "../auth/AuthContext";

type Deger = string | number | boolean | null | undefined;

export function excelAdresi(yol: string, suzgec: Record<string, Deger> = {}): string {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(suzgec)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `${yol}?${s}` : yol;
}

export default function ExcelDugmesi({
  yol,
  suzgec,
  etiket = "Excel",
}: {
  yol: string;
  suzgec?: Record<string, Deger>;
  etiket?: string;
}) {
  const { yetkili } = useAuth();
  if (!yetkili("rapor.disaaktar") && !yetkili("servis_rapor.disaaktar")) return null;
  return (
    <Tooltip title="Ekrandaki süzgeçle Excel'e aktar (en çok 10.000 satır)">
      <Button icon={<FileExcelOutlined />} href={excelAdresi(yol, suzgec)} target="_blank">
        {etiket}
      </Button>
    </Tooltip>
  );
}
