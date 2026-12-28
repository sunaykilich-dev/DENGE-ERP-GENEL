/** Giden WhatsApp mesajları: kime, ne, ne oldu. Mesai ve araç ekranları ortak kullanır. */
import { useQuery } from "@tanstack/react-query";
import { Table, Tag, Typography } from "antd";
import dayjs from "dayjs";

import type { WhatsappMesaji } from "../api/mesaiBildirim";

const RENK: Record<WhatsappMesaji["durum"], string> = {
  BEKLIYOR: "blue",
  GONDERILIYOR: "blue",
  GONDERILDI: "green",
  HATA: "red",
  DENEME: "default",
  NUMARA_YOK: "orange",
  SURESI_GECTI: "orange",
};

export default function WhatsappMesajlari({ anahtar, getir }: { anahtar: string; getir: () => Promise<WhatsappMesaji[]> }) {
  const veri = useQuery({ queryKey: [anahtar], queryFn: getir });
  return (
    <Table<WhatsappMesaji>
      size="small"
      rowKey="id"
      loading={veri.isLoading}
      dataSource={veri.data ?? []}
      pagination={{ pageSize: 25, hideOnSinglePage: true }}
      scroll={{ x: 640 }}
      locale={{ emptyText: "Henüz mesaj yok" }}
      columns={[
        { title: "Zaman", dataIndex: "an", width: 120, render: (v: string) => dayjs(v).format("DD.MM.YY HH:mm") },
        { title: "Kime", dataIndex: "kisi", width: 170 },
        { title: "Mesaj", dataIndex: "metin" },
        {
          title: "Durum",
          dataIndex: "durum_adi",
          width: 200,
          render: (v: string, r) => (
            <>
              <Tag color={RENK[r.durum]}>{v}</Tag>
              {r.hata && (
                <Typography.Text type="secondary" style={{ display: "block", fontSize: 12 }}>
                  {r.hata}
                </Typography.Text>
              )}
            </>
          ),
        },
      ]}
    />
  );
}
