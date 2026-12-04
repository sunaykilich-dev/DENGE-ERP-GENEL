/**
 * Önceki işler sayfası (2026-12-04 sahip isteği): bir işin cari + lokasyonunda
 * daha önce açılmış işler (en çok 200). İşi açabilen herkes görür; açamadığı
 * işin numarası link olmadan yazılır. Kaynak: GET /isler/{id}/onceki-isler.
 */
import { ArrowLeftOutlined, HistoryOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Button, Card, Space, Table, Tag, Tooltip, Typography } from "antd";
import dayjs from "dayjs";
import { Link, useNavigate, useParams } from "react-router-dom";

import { teknikServisApi } from "../api/teknikServis";

type Satir = Awaited<ReturnType<typeof teknikServisApi.oncekiIsler>>[number];

export default function OncekiIslerPage() {
  const { id } = useParams();
  const isId = Number(id);
  const navigate = useNavigate();
  const is_ = useQuery({ queryKey: ["is", isId], queryFn: () => teknikServisApi.getir(isId), enabled: !!isId });
  const liste = useQuery({
    queryKey: ["onceki-isler", isId, 200],
    queryFn: () => teknikServisApi.oncekiIsler(isId, 200),
    enabled: !!isId,
  });
  const d = is_.data;
  const yer = [d?.musteri?.title ?? d?.customer_name_raw, d?.lokasyon?.ad].filter(Boolean).join(" · ");
  return (
    <Card
      title={
        <Space>
          <HistoryOutlined />
          Önceki işler{d ? ` — ${d.so_no}` : ""}
        </Space>
      }
      extra={
        <Button icon={<ArrowLeftOutlined />} onClick={() => navigate(`/servis-isleri/${isId}`)}>
          İşe dön
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        {yer || "Cari"}
        {d && !d.lokasyon ? " (lokasyon girilmemiş: carinin bütün lokasyonları)" : ""} · {liste.data?.length ?? 0} iş
      </Typography.Paragraph>
      <Table<Satir>
        rowKey="id"
        size="small"
        loading={liste.isLoading}
        dataSource={liste.data ?? []}
        pagination={{ pageSize: 25, hideOnSinglePage: true }}
        scroll={{ x: 900 }}
        columns={[
          {
            title: "İş No",
            dataIndex: "so_no",
            width: 170,
            render: (v: string, x) =>
              x.erisim ? (
                <Link to={`/servis-isleri/${x.id}`} className="mono">
                  {v}
                </Link>
              ) : (
                <Tooltip title="Bu işi açma yetkiniz yok">
                  <Typography.Text className="mono">{v}</Typography.Text>
                </Tooltip>
              ),
          },
          {
            title: "Tarih",
            dataIndex: "tarih",
            width: 100,
            render: (v: string | null) => (v ? dayjs(v).format("DD.MM.YYYY") : ""),
          },
          { title: "Tür", dataIndex: "tur_adi", width: 110 },
          {
            title: "Durum",
            dataIndex: "durum_adi",
            width: 130,
            render: (v: string, x) => (
              <Tag
                color={["KAPATILDI", "TAMAMLANDI"].includes(x.status) ? "green" : x.status === "IPTAL" ? "default" : "orange"}
              >
                {v}
              </Tag>
            ),
          },
          { title: "Konu", dataIndex: "konu" },
          {
            title: "Sonuç / yapılan işlem",
            dataIndex: "yapilan_islem",
            render: (v: string | null, x) =>
              x.sonuc_adi ? (
                <span>
                  <strong>{x.sonuc_adi}</strong>
                  {v ? `: ${v}` : ""}
                </span>
              ) : (
                <Typography.Text type="secondary">—</Typography.Text>
              ),
          },
        ]}
      />
    </Card>
  );
}
