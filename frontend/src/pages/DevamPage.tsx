/**
 * İnsan Kaynakları › Devam Takibi (PDKS aşama 1).
 *
 * - Kişi kendi ayını, yönetici doğrudan bağlılarını, İK (`pdks.yonet`)
 *   herkesi görür (K5).
 * - Kapılar sekmesi (`pdks.yonet`): kapıdaki QR'ı bir kez okutup tanıtır;
 *   metin saklanmaz, özeti eşleştirilir.
 */
import { DeleteOutlined, PrinterOutlined, QrcodeOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, Collapse, DatePicker, Form, Input, Modal, Popconfirm, QRCode, Select, Space, Table, Tabs, Tag, Tooltip, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";

import type { ApiError } from "../api/client";
import { DURUM_RENGI, kapiQrAdresi, pdksApi, type GunDurumu, type GunOzeti, type PdksKapisi } from "../api/pdks";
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

/** Kapıya asılacak QR sayfasını yeni pencerede açıp yazdırır (A5, tek sayfa). */
function qrYazdir(kapiAdi: string, kanvas: HTMLCanvasElement | null) {
  if (!kanvas) return;
  const resim = kanvas.toDataURL("image/png");
  const w = window.open("", "_blank", "width=720,height=960");
  if (!w) return;
  const kacis = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] ?? c);
  w.document.write(`<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><title>${kacis(kapiAdi)} — PDKS QR</title>
<style>
@page { size: A5 portrait; margin: 12mm; }
body { font-family: Archivo, Arial, sans-serif; text-align: center; color: #1b2a4a; margin: 0; }
.logo { height: 64px; margin: 8mm 0 6mm; }
.qr { width: 92mm; height: 92mm; image-rendering: pixelated; }
h1 { font-size: 20pt; margin: 6mm 0 2mm; }
p { font-size: 13pt; margin: 2mm 0; }
.kapi { font-size: 11pt; color: #5b6b86; margin-top: 6mm; }
</style></head><body>
<img class="logo" src="${window.location.origin}/brand/denge-grup.svg" alt="">
<div><img class="qr" src="${resim}" alt="QR"></div>
<h1>İşe giriş ve çıkışta okutun</h1>
<p>Telefonunuzun kamerasını QR'a tutun, açılan ERP sayfasında düğmeye dokunun.</p>
<div class="kapi">${kacis(kapiAdi)}</div>
<script>window.onload = () => { window.print(); };</script>
</body></html>`);
  w.document.close();
}

function KapiQrPenceresi({ kapi, onKapat }: { kapi: PdksKapisi | null; onKapat: () => void }) {
  const adres = kapi?.qr_kodu ? kapiQrAdresi(kapi.qr_kodu) : "";
  return (
    <Modal
      open={!!kapi}
      title={kapi ? `${kapi.ad} — kapı QR'ı` : ""}
      onCancel={onKapat}
      footer={[
        <Button key="k" onClick={onKapat}>
          Kapat
        </Button>,
        <Button
          key="y"
          type="primary"
          icon={<PrinterOutlined />}
          onClick={() => kapi && qrYazdir(kapi.ad, document.querySelector<HTMLCanvasElement>("#pdks-kapi-qr canvas"))}
        >
          Yazdır
        </Button>,
      ]}
    >
      {kapi && (
        <Space orientation="vertical" align="center" style={{ width: "100%" }}>
          <div id="pdks-kapi-qr">
            <QRCode value={adres} size={260} type="canvas" errorLevel="M" bordered={false} />
          </div>
          <Typography.Text type="secondary" copyable={{ text: adres }} style={{ fontSize: 12 }}>
            {adres}
          </Typography.Text>
          <Typography.Paragraph type="secondary" style={{ textAlign: "center", marginBottom: 0 }}>
            Telefonun kendi kamerasıyla okutulunca ERP açılır; kişi oturum açıksa tek dokunuşla giriş ya da çıkış yapar.
            ERP'deki Mesai düğmesinden okutmak da çalışır.
          </Typography.Paragraph>
        </Space>
      )}
    </Modal>
  );
}

function Kapilar() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{ ad: string; qr: string }>();
  const [yeniForm] = Form.useForm<{ ad: string }>();
  const [kamera, setKamera] = useState(false);
  const [gosterilen, setGosterilen] = useState<PdksKapisi | null>(null);
  const liste = useQuery({ queryKey: ["pdks-kapilar"], queryFn: pdksApi.kapilar });
  const olustur = useMutation({
    mutationFn: (ad: string) => pdksApi.kapiOlustur(ad),
    onSuccess: (k) => {
      message.success(`${k.ad} için QR oluşturuldu`);
      yeniForm.resetFields();
      void qc.invalidateQueries({ queryKey: ["pdks-kapilar"] });
      setGosterilen({ id: k.id, ad: k.ad, qr_kodu: k.qr_kodu, tanitildi: new Date().toISOString() });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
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
    <Space orientation="vertical" style={{ width: "100%" }} size="middle">
      <Card size="small" title="Yeni kapı QR'ı (telefon kamerasıyla okutulur)">
        <Typography.Paragraph type="secondary">
          ERP bu kapı için bir QR üretir; yazdırıp kapıya asın. Personel telefonunun kamerasıyla okuttuğunda ERP açılır,
          günün ilk okutması mesai başlangıcı, sonraki mesai bitişi olur. Ofis ağı dışından okutulan kayıtlar işaretlenir
          (Ayarlar › Erişim yeri).
        </Typography.Paragraph>
        <Form form={yeniForm} layout="inline" onFinish={(v) => olustur.mutate(v.ad)}>
          <Form.Item name="ad" rules={[{ required: true, min: 2, message: "Kapı adı" }]}>
            <Input placeholder="Kapı adı (ör. Merkez ofis giriş)" style={{ width: 260 }} maxLength={80} />
          </Form.Item>
          <Button type="primary" htmlType="submit" icon={<QrcodeOutlined />} loading={olustur.isPending}>
            QR oluştur
          </Button>
        </Form>
      </Card>
      <Table
        size="small"
        rowKey="id"
        loading={liste.isLoading}
        dataSource={liste.data ?? []}
        pagination={false}
        locale={{ emptyText: "Henüz kapı yok" }}
        columns={[
          { title: "Kapı", dataIndex: "ad" },
          {
            title: "QR",
            key: "tur",
            render: (_: unknown, r: PdksKapisi) =>
              r.qr_kodu ? <Tag color="blue">ERP QR'ı · kamerayla</Tag> : <Tag>Mevcut QR · yalnız ERP içinden</Tag>,
          },
          { title: "Eklendi", dataIndex: "tanitildi", render: (v: string) => dayjs(v).format("DD.MM.YYYY") },
          {
            title: "",
            key: "x",
            align: "right",
            render: (_: unknown, r: PdksKapisi) => (
              <Space size={4}>
                {r.qr_kodu && (
                  <Button size="small" icon={<PrinterOutlined />} onClick={() => setGosterilen(r)}>
                    QR / Yazdır
                  </Button>
                )}
                <Popconfirm title={`${r.ad} kaldırılsın mı? Kapıdaki QR artık kabul edilmez.`} onConfirm={() => kaldir.mutate(r.id)}>
                  <Button size="small" type="text" danger icon={<DeleteOutlined />} aria-label="Kaldır" />
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      <Collapse
        size="small"
        items={[
          {
            key: "mevcut",
            label: "Kapıdaki mevcut QR'ı tanıt (yalnız ERP'deki Mesai düğmesinden okutulur)",
            children: (
              <Form form={form} layout="inline" onFinish={(v) => tanit.mutate(v)}>
                <Form.Item name="ad" rules={[{ required: true, min: 2, message: "Kapı adı" }]}>
                  <Input placeholder="Kapı adı" style={{ width: 220 }} maxLength={80} />
                </Form.Item>
                <Form.Item name="qr" rules={[{ required: true, message: "QR'ı okutun" }]}>
                  <Space.Compact>
                    <Input.Password placeholder="QR içeriği" style={{ width: 200 }} visibilityToggle />
                    <Button icon={<QrcodeOutlined />} onClick={() => setKamera(true)} aria-label="Kamerayla okut" />
                  </Space.Compact>
                </Form.Item>
                <Button htmlType="submit" loading={tanit.isPending}>
                  Tanıt
                </Button>
              </Form>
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
      <KapiQrPenceresi kapi={gosterilen} onKapat={() => setGosterilen(null)} />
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
