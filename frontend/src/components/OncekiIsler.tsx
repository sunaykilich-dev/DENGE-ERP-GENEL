/**
 * Aynı cari + lokasyondaki önceki işler — iş detayında TEK SATIR hatırlatma
 * (2026-12-04 sahip isteği). Ayrıntı ayrı sayfada (`/servis-isleri/:id/onceki-isler`).
 */
import { HistoryOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert } from "antd";
import { Link } from "react-router-dom";

import { teknikServisApi } from "../api/teknikServis";

export default function OncekiIsler({ isId }: { isId: number }) {
  const q = useQuery({ queryKey: ["onceki-isler", isId, 20], queryFn: () => teknikServisApi.oncekiIsler(isId) });
  const n = q.data?.length ?? 0;
  if (!n) return null;
  return (
    <Alert
      type="info"
      icon={<HistoryOutlined />}
      showIcon
      style={{ marginTop: 12 }}
      message={
        <span>
          Bu cari ve lokasyonda daha önce {n}
          {n >= 20 ? "+" : ""} iş açıldı ·{" "}
          <Link to={`/servis-isleri/${isId}/onceki-isler`}>Ayrıntıları gör</Link>
        </span>
      }
    />
  );
}
