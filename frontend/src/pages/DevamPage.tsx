/**
 * İnsan Kaynakları › Devam Takibi (PDKS aşama 1).
 *
 * - Kişi kendi ayını, yönetici doğrudan bağlılarını, İK (`pdks.yonet`)
 *   herkesi görür (K5).
 * - Kapılar sekmesi (`pdks.yonet`): kapıdaki QR'ı bir kez okutup tanıtır;
 *   metin saklanmaz, özeti eşleştirilir.
 */
import { DeleteOutlined, QrcodeOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, DatePicker, Form, Input, Popconfirm, Select, Space, Table, Tabs, Tag, Tooltip, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";

import type { ApiError } from "../api/client";
import { DURUM_RENGI, pdksApi, type GunDurumu, type GunOzeti } from "../api/pdks";
import { useAuth } from "../auth/AuthContext";
import KameraOkuyucu from "../components/barkod/KameraOkuyucu";

const { Text } = Typography;

const sure = (dk: number | null) => (dk == null ? "—" : `${Math.floor(dk / 60)} sa ${dk % 60} dk`);

const SAYAC_SIRASI: GunDurumu[] = ["TAM", "GEC", "CIKIS_YOK", "GIRIS_YOK", "KAYIT_YOK", "MESAI_DISI"];
const SAYAC_ADI: Record<GunDurumu, string> = {
  TAM: "Zamanında",
  GEC: "Geç",
  CIKIS_YOK: "Çıkış yok",
  GIRIS_YOK: "Giriş yok",
  KAYIT_YOK: "Kayıt yok",
  HAFTA_SONU: "Hafta sonu",
  MESAI_DISI: "Mesai dışı",
};

function DevamTablosu() {
  const { kullanici } = useAuth();
  const [ay, setAy] = useState<Dayjs>(dayjs());
  const [kisiId, setKisiId] = useState<number | undefined>(undefined);
  const kisiler = useQuery({ queryKey: ["pdks-kisiler"], queryFn: pdksApi.kisiler });
  const veri = useQuery({
    queryKey: ["pdks-ay", ay.year(), ay.month() + 1, kisiId],
    queryFn: () => pdksApi.ay(ay.year(), ay.month() + 1, kisiId),
  });
  const d = veri.data;

  return (
    <>
      <Space wrap style={{ marginBottom: 12 }}>
        {(kisiler.data?.length ?? 0) > 1 && (
          <Select
            showSearch
            optionFilterProp="label"
            style={{ width: 260 }}
            value={kisiId ?? kullanici?.id}
            onChange={(v) => setKisiId(v === kullanici?.id ? undefined : v)}
            options={(kisiler.data ?? []).map((k) => ({ value: k.id, label: k.ad }))}
          />
        )}
        <DatePicker
          picker="month"
          format="MMMM YYYY"
          allowClear={false}
          value={ay}
          onChange={(v) => v && setAy(v)}
          disabledDate={(v) => v.isAfter(dayjs(), "month")}
        />
        {d && (
          <Text type="secondary">
            Mesai {d.mesai.baslangic}–{d.mesai.bitis}, {d.mesai.tolerans_dk} dk tolerans
          </Text>
        )}
      </Space>
      {d && (
        <Space wrap style={{ marginBottom: 12 }}>
          {SAYAC_SIRASI.filter((s) => d.sayac[s]).map((s) => (
            <Tag key={s} color={DURUM_RENGI[s]}>
              {SAYAC_ADI[s]}: {d.sayac[s]}
            </Tag>
          ))}
        </Space>
      )}
      <Table<GunOzeti>
        size="small"
        rowKey="gun"
        loading={veri.isLoading}
        dataSource={d?.gunler ?? []}
        pagination={false}
        expandable={{
          rowExpandable: (r) => (r.kayitlar?.length ?? 0) > 0,
          expandedRowRender: (r) => (
            <Space orientation="vertical" size={2}>
              {r.kayitlar?.map((k) => (
                <Space key={k.id} size={6} wrap>
                  <Text className="mono">{k.saat}</Text>
                  {k.yon_adi}
                  <Text type="secondary">{k.kapi ?? k.kaynak_adi}</Text>
                  {k.ag_etiketi === "DIS" && <Tag color="gold">Ofis ağı dışı</Tag>}
                  {k.konum_durumu === "ALINAMADI" && <Tag>Konum alınamadı</Tag>}
                  {k.enlem != null && (
                    <a href={`https://www.google.com/maps?q=${k.enlem},${k.boylam}`} target="_blank" rel="noreferrer">
                      Konum
                    </a>
                  )}
                </Space>
              ))}
            </Space>
          ),
        }}
        columns={[
          { title: "Gün", dataIndex: "gun", render: (v: string) => dayjs(v).format("DD.MM ddd") },
          {
            title: "Durum",
            dataIndex: "durum",
            render: (v: GunDurumu, r) => (
              <Space size={4}>
                <Tag color={DURUM_RENGI[v]}>{r.durum_adi}</Tag>
                {r.gec_dk > 0 && <Text type="warning">{r.gec_dk} dk</Text>}
                {r.ofis_disi_qr && (
                  <Tooltip title="Kapı QR'ı ofis ağı dışından okutulmuş">
                    <Tag color="gold">QR · ağ dışı</Tag>
                  </Tooltip>
                )}
              </Space>
            ),
          },
          { title: "Giriş", dataIndex: "ilk_giris", render: (v: string | null) => <span className="mono">{v ?? "—"}</span> },
          { title: "Çıkış", dataIndex: "son_cikis", render: (v: string | null) => <span className="mono">{v ?? "—"}</span> },
          { title: "Süre", dataIndex: "calisilan_dk", responsive: ["sm"], render: sure },
        ]}
      />
    </>
  );
}

function Kapilar() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{ ad: string; qr: string }>();
  const [kamera, setKamera] = useState(false);
  const liste = useQuery({ queryKey: ["pdks-kapilar"], queryFn: pdksApi.kapilar });
  const tanit = useMutation({
    mutationFn: (v: { ad: string; qr: string }) => pdksApi.kapiTanit(v.ad, v.qr),
    onSuccess: (k) => {
      message.success(`${k.ad} tanıtıldı`);
      form.resetFields();
      void qc.invalidateQueries({ queryKey: ["pdks-kapilar"] });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  const kaldir = useMutation({
    mutationFn: pdksApi.kapiKaldir,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["pdks-kapilar"] }),
    onError: (e: ApiError) => void message.error(e.message),
  });

  return (
    <Space orientation="vertical" style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        title="Kapıdaki QR'ı bir kez okutup tanıtın. Personel aynı QR'ı Mesai düğmesinden okuttuğunda giriş-çıkış o kapıya yazılır. Ofis ağı dışından okutulan kayıtlar işaretlenir (Ayarlar › Erişim yeri)."
      />
      <Form form={form} layout="inline" onFinish={(v) => tanit.mutate(v)}>
        <Form.Item name="ad" rules={[{ required: true, min: 2, message: "Kapı adı" }]}>
          <Input placeholder="Kapı adı (ör. Merkez ofis giriş)" style={{ width: 240 }} maxLength={80} />
        </Form.Item>
        <Form.Item name="qr" rules={[{ required: true, message: "QR'ı okutun" }]}>
          <Input.Password
            placeholder="QR içeriği"
            style={{ width: 220 }}
            visibilityToggle
            addonAfter={<QrcodeOutlined onClick={() => setKamera(true)} aria-label="Kamerayla okut" />}
          />
        </Form.Item>
        <Button type="primary" htmlType="submit" loading={tanit.isPending}>
          Tanıt
        </Button>
      </Form>
      <Table
        size="small"
        rowKey="id"
        loading={liste.isLoading}
        dataSource={liste.data ?? []}
        pagination={false}
        locale={{ emptyText: "Henüz kapı tanıtılmadı" }}
        columns={[
          { title: "Kapı", dataIndex: "ad" },
          { title: "Tanıtıldı", dataIndex: "tanitildi", render: (v: string) => dayjs(v).format("DD.MM.YYYY") },
          {
            title: "",
            key: "x",
            render: (_: unknown, r: { id: number; ad: string }) => (
              <Popconfirm title={`${r.ad} kaldırılsın mı?`} onConfirm={() => kaldir.mutate(r.id)}>
                <Button size="small" type="text" danger icon={<DeleteOutlined />} aria-label="Kaldır" />
              </Popconfirm>
            ),
          },
        ]}
      />
      <KameraOkuyucu
        acik={kamera}
        baslik="Kapıdaki QR'ı kameraya gösterin"
        onKapat={() => setKamera(false)}
        onOkundu={(m) => {
          setKamera(false);
          form.setFieldValue("qr", m);
        }}
      />
    </Space>
  );
}

export default function DevamPage() {
  const { yetkili } = useAuth();
  const yonetir = yetkili("pdks.yonet");
  return (
    <Card title="Devam Takibi">
      <Tabs
        destroyOnHidden
        items={[
          { key: "devam", label: "Giriş-çıkış", children: <DevamTablosu /> },
          ...(yonetir ? [{ key: "kapilar", label: "Kapı QR'ları", children: <Kapilar /> }] : []),
        ]}
      />
    </Card>
  );
}
