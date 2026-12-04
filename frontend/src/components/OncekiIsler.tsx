/**
 * Aynı cari + lokasyondaki önceki işler (2026-12-04 sahip isteği).
 *
 * İş detayına giren herkese (saha personeli, şef) hatırlatma: bu yerde daha
 * önce açılmış işler, iş emri numarası linkiyle. Kişinin açamadığı iş
 * (`erisim=false`) numarası link olmadan gösterilir.
 */
import { HistoryOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Space, Tag, Tooltip, Typography } from "antd";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";

import { teknikServisApi } from "../api/teknikServis";

const ILK = 5;

export default function OncekiIsler({ isId }: { isId: number }) {
  const q = useQuery({ queryKey: ["onceki-isler", isId], queryFn: () => teknikServisApi.oncekiIsler(isId) });
  const [hepsi, setHepsi] = useState(false);
  const liste = q.data ?? [];
  if (!liste.length) return null;
  const gorunen = hepsi ? liste : liste.slice(0, ILK);
  return (
    <Alert
      type="info"
      icon={<HistoryOutlined />}
      showIcon
      style={{ marginTop: 12 }}
      message={`Bu cari ve lokasyonda daha önce ${liste.length}${liste.length >= 20 ? "+" : ""} iş açıldı`}
      description={
        <Space orientation="vertical" size={4} style={{ width: "100%" }}>
          {gorunen.map((x) => (
            <div key={x.id} style={{ display: "flex", flexWrap: "wrap", gap: 6, alignItems: "baseline" }}>
              {x.erisim ? (
                <Link to={`/servis-isleri/${x.id}`} className="mono">
                  {x.so_no}
                </Link>
              ) : (
                <Tooltip title="Bu işi açma yetkiniz yok">
                  <Typography.Text className="mono">{x.so_no}</Typography.Text>
                </Tooltip>
              )}
              <Typography.Text type="secondary">{x.tarih ? dayjs(x.tarih).format("DD.MM.YYYY") : ""}</Typography.Text>
              <Tag>{x.tur_adi}</Tag>
              <Tag color={["KAPATILDI", "TAMAMLANDI"].includes(x.status) ? "green" : x.status === "IPTAL" ? "default" : "orange"}>
                {x.durum_adi}
              </Tag>
              <Typography.Text>{x.konu}</Typography.Text>
              {x.sonuc_adi && (
                <Typography.Text type="secondary">
                  — {x.sonuc_adi}
                  {x.yapilan_islem ? `: ${x.yapilan_islem}` : ""}
                </Typography.Text>
              )}
            </div>
          ))}
          {liste.length > ILK && (
            <Button type="link" size="small" style={{ padding: 0 }} onClick={() => setHepsi((h) => !h)}>
              {hepsi ? "Daha az göster" : `Tümünü göster (${liste.length})`}
            </Button>
          )}
        </Space>
      }
    />
  );
}
