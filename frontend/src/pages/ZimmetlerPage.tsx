/**
 * İnsan Kaynakları › Zimmetler (İK ekleri 2026-12-16, Z1/Z2).
 *
 * - Zimmetlerim: kişinin kendi kalemleri (onay formu Belgelerim'e düşer).
 * - Ekibim: doğrudan bağlıların kalemleri (org şeması yöneticisi).
 * - Tümü (`zimmet.yonet`): zimmet ver, iade al, formu onaya gönder ya da
 *   ERP girişi olmayan personel için yazdır.
 */
import { MinusCircleOutlined, PlusOutlined, PrinterOutlined, SendOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";

import type { ApiError } from "../api/client";
import { rehberApi } from "../api/rehber";
import {
  IADE_DURUMLARI,
  ONAY_RENGI,
  zimmetApi,
  type IadeDurumu,
  type ZimmetKalemi,
  type ZimmetKapsami,
} from "../api/zimmet";
import { useAuth } from "../auth/AuthContext";

const { Text } = Typography;
const tarih = (x: string) => dayjs(x).format("DD.MM.YYYY");

interface VerFormu {
  user_id: number;
  teslim_tarihi: Dayjs;
  aciklama?: string;
  onaya_gonder: boolean;
  kalemler: { kategori_kod: string; tanim: string; seri_no?: string; adet: number; deger?: number | null }[];
}

function ZimmetVer({ acik, kapat }: { acik: boolean; kapat: () => void }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<VerFormu>();
  const kisiler = useQuery({ queryKey: ["rehber"], queryFn: rehberApi.liste, enabled: acik });
  const kategoriler = useQuery({ queryKey: ["zimmet-kategoriler"], queryFn: zimmetApi.kategoriler, enabled: acik });

  const ver = useMutation({
    mutationFn: (v: VerFormu) =>
      zimmetApi.ver({
        user_id: v.user_id,
        teslim_tarihi: v.teslim_tarihi.format("YYYY-MM-DD"),
        aciklama: v.aciklama || null,
        onaya_gonder: v.onaya_gonder,
        kalemler: v.kalemler.map((k) => ({
          kategori_kod: k.kategori_kod,
          tanim: k.tanim,
          seri_no: k.seri_no || null,
          adet: k.adet,
          deger: k.deger != null ? String(k.deger) : null,
        })),
      }),
    onSuccess: (s, v) => {
      void qc.invalidateQueries({ queryKey: ["zimmet"] });
      form.resetFields();
      kapat();
      if (s.form_hatasi) {
        modal.warning({
          title: `${s.teslim_no} kaydedildi, form gönderilemedi`,
          content: (
            <>
              <p>{s.form_hatasi}</p>
              <a href={zimmetApi.formYolu(s.teslim_id)} target="_blank" rel="noreferrer">
                <PrinterOutlined /> Formu yazdır
              </a>
            </>
          ),
        });
      } else {
        message.success(v.onaya_gonder ? `${s.teslim_no} kaydedildi, form personele onaya gitti` : `${s.teslim_no} kaydedildi`);
      }
    },
    onError: (e: ApiError) => void message.error(e.message),
  });

  return (
    <Modal
      open={acik}
      title="Zimmet ver"
      width={820}
      okText="Kaydet"
      onCancel={kapat}
      confirmLoading={ver.isPending}
      onOk={() => form.submit()}
      destroyOnHidden
    >
      <Form<VerFormu>
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={{ teslim_tarihi: dayjs(), onaya_gonder: true, kalemler: [{ adet: 1 }] }}
        onFinish={(v) => ver.mutate(v)}
      >
        <Space wrap style={{ width: "100%" }} align="start">
          <Form.Item name="user_id" label="Personel" rules={[{ required: true, message: "Personel seçin" }]}>
            <Select
              showSearch
              style={{ width: 300 }}
              optionFilterProp="label"
              loading={kisiler.isLoading}
              options={(kisiler.data ?? []).map((k) => ({ value: k.id, label: k.unvan ? `${k.ad} · ${k.unvan}` : k.ad }))}
            />
          </Form.Item>
          <Form.Item name="teslim_tarihi" label="Teslim tarihi" rules={[{ required: true }]}>
            <DatePicker format="DD.MM.YYYY" disabledDate={(d) => d.isAfter(dayjs(), "day")} />
          </Form.Item>
        </Space>
        <Form.List name="kalemler">
          {(alanlar, { add, remove }) => (
            <>
              {alanlar.map(({ key, name }) => (
                <Space key={key} align="start" wrap style={{ display: "flex" }}>
                  <Form.Item name={[name, "kategori_kod"]} rules={[{ required: true, message: "Tür" }]}>
                    <Select
                      placeholder="Tür"
                      style={{ width: 160 }}
                      options={(kategoriler.data ?? []).map((k) => ({ value: k.kod, label: k.ad }))}
                    />
                  </Form.Item>
                  <Form.Item name={[name, "tanim"]} rules={[{ required: true, min: 2, message: "Tanım" }]}>
                    <Input placeholder="Tanım (ör. iPhone 13, siyah)" style={{ width: 220 }} maxLength={200} />
                  </Form.Item>
                  <Form.Item name={[name, "seri_no"]}>
                    <Input placeholder="Seri no / IMEI / plaka" style={{ width: 170 }} className="mono" maxLength={100} />
                  </Form.Item>
                  <Form.Item name={[name, "adet"]} rules={[{ required: true }]}>
                    <InputNumber min={1} max={10000} style={{ width: 70 }} />
                  </Form.Item>
                  <Form.Item name={[name, "deger"]}>
                    <InputNumber min={0} placeholder="Değer ₺" style={{ width: 100 }} />
                  </Form.Item>
                  {alanlar.length > 1 && (
                    <Button type="text" icon={<MinusCircleOutlined />} onClick={() => remove(name)} aria-label="Kalemi çıkar" />
                  )}
                </Space>
              ))}
              <Button type="dashed" icon={<PlusOutlined />} onClick={() => add({ adet: 1 })}>
                Kalem ekle
              </Button>
            </>
          )}
        </Form.List>
        <Form.Item name="aciklama" label="Açıklama" style={{ marginTop: 12 }}>
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>
        <Form.Item name="onaya_gonder" valuePropName="checked" extra="Form personelin Belgelerim ekranına düşer; onaylar ya da itiraz eder.">
          <Checkbox>Zimmet formunu personele onaya gönder</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
  );
}

function IadeAl({ kalem, kapat }: { kalem: ZimmetKalemi | null; kapat: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{ durum: IadeDurumu; tarih: Dayjs; notu?: string }>();
  const iade = useMutation({
    mutationFn: (v: { durum: IadeDurumu; tarih: Dayjs; notu?: string }) =>
      zimmetApi.iade(kalem!.id, { durum: v.durum, tarih: v.tarih.format("YYYY-MM-DD"), notu: v.notu || null }),
    onSuccess: () => {
      message.success("İade alındı");
      void qc.invalidateQueries({ queryKey: ["zimmet"] });
      kapat();
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  return (
    <Modal
      open={!!kalem}
      title={kalem ? `İade al: ${kalem.tanim} (${kalem.kisi})` : ""}
      okText="İade al"
      onCancel={kapat}
      confirmLoading={iade.isPending}
      onOk={() => form.submit()}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" preserve={false} initialValues={{ durum: "SAGLAM", tarih: dayjs() }} onFinish={(v) => iade.mutate(v)}>
        <Form.Item name="durum" label="Durumu" rules={[{ required: true }]}>
          <Select options={IADE_DURUMLARI} />
        </Form.Item>
        <Form.Item name="tarih" label="İade tarihi" rules={[{ required: true }]}>
          <DatePicker format="DD.MM.YYYY" disabledDate={(d) => d.isAfter(dayjs(), "day")} />
        </Form.Item>
        <Form.Item noStyle shouldUpdate={(a, b) => a.durum !== b.durum}>
          {({ getFieldValue }) => (
            <Form.Item
              name="notu"
              label="Açıklama"
              rules={[{ required: getFieldValue("durum") !== "SAGLAM", message: "Hasarlı ya da kayıpta açıklama zorunlu" }]}
            >
              <Input.TextArea rows={3} maxLength={2000} />
            </Form.Item>
          )}
        </Form.Item>
      </Form>
    </Modal>
  );
}

function ZimmetTablosu({ kapsam, yonetir }: { kapsam: ZimmetKapsami; yonetir: boolean }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [durum, setDurum] = useState<"ACIK" | "IADE" | undefined>("ACIK");
  const [q, setQ] = useState("");
  const [iadeKalem, setIadeKalem] = useState<ZimmetKalemi | null>(null);
  const liste = useQuery({
    queryKey: ["zimmet", kapsam, durum, q],
    queryFn: () => zimmetApi.liste({ kapsam, durum, q: q.trim() || undefined }),
  });
  const gonder = useMutation({
    mutationFn: (teslimId: number) => zimmetApi.onayaGonder(teslimId),
    onSuccess: () => {
      message.success("Form personele onaya gönderildi");
      void qc.invalidateQueries({ queryKey: ["zimmet"] });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });

  return (
    <>
      <Space wrap style={{ marginBottom: 12 }}>
        {kapsam !== "benim" && (
          <Input.Search allowClear placeholder="Kişi, tanım ya da seri no" style={{ width: 260 }} onSearch={setQ} />
        )}
        <Select
          style={{ width: 160 }}
          value={durum ?? "HEPSI"}
          onChange={(v) => setDurum(v === "HEPSI" ? undefined : (v as "ACIK" | "IADE"))}
          options={[
            { value: "ACIK", label: "Üzerinde olanlar" },
            { value: "IADE", label: "İade alınanlar" },
            { value: "HEPSI", label: "Hepsi" },
          ]}
        />
        <Text type="secondary">{liste.data?.length ?? 0} kalem</Text>
      </Space>
      <Table<ZimmetKalemi>
        size="small"
        rowKey="id"
        loading={liste.isLoading}
        dataSource={liste.data ?? []}
        pagination={{ pageSize: 50, hideOnSinglePage: true, showSizeChanger: false }}
        columns={[
          ...(kapsam === "benim"
            ? []
            : [
                {
                  title: "Personel",
                  dataIndex: "kisi",
                  render: (v: string, r: ZimmetKalemi) => (
                    <Space size={4}>
                      {v}
                      {!r.kisi_calisiyor && <Tag color="red">Ayrıldı</Tag>}
                    </Space>
                  ),
                },
              ]),
          { title: "Tür", dataIndex: "kategori", responsive: ["md"] as const },
          {
            title: "Tanım",
            dataIndex: "tanim",
            render: (v: string, r: ZimmetKalemi) => (
              <Space orientation="vertical" size={0}>
                <span>
                  {v}
                  {r.adet > 1 && <Text type="secondary"> × {r.adet}</Text>}
                </span>
                {r.seri_no && (
                  <Text type="secondary" className="mono">
                    {r.seri_no}
                  </Text>
                )}
              </Space>
            ),
          },
          {
            title: "Teslim",
            dataIndex: "teslim_tarihi",
            responsive: ["sm"] as const,
            render: (v: string, r: ZimmetKalemi) => (
              <Space orientation="vertical" size={0}>
                {tarih(v)}
                <Text type="secondary" className="mono">
                  {r.teslim_no}
                </Text>
              </Space>
            ),
          },
          {
            title: "Onay",
            dataIndex: "onay_durumu",
            render: (v: ZimmetKalemi["onay_durumu"], r: ZimmetKalemi) => (
              <Tooltip title={r.itiraz_gerekcesi}>
                <Tag color={ONAY_RENGI[v]}>{r.onay_durumu_adi}</Tag>
              </Tooltip>
            ),
          },
          {
            title: "İade",
            dataIndex: "iade_tarihi",
            render: (v: string | null, r: ZimmetKalemi) =>
              v ? (
                <Tooltip title={[r.iade_alan, r.iade_notu].filter(Boolean).join(" · ")}>
                  <Tag color={r.iade_durumu === "SAGLAM" ? "green" : "red"}>
                    {r.iade_durumu_adi} · {tarih(v)}
                  </Tag>
                </Tooltip>
              ) : (
                <Text type="secondary">Üzerinde</Text>
              ),
          },
          ...(yonetir
            ? [
                {
                  title: "",
                  key: "islem",
                  render: (_: unknown, r: ZimmetKalemi) => (
                    <Space size={4} wrap>
                      {!r.iade_tarihi && (
                        <Button size="small" onClick={() => setIadeKalem(r)}>
                          İade al
                        </Button>
                      )}
                      {r.onay_durumu === "FORM_YOK" && (
                        <Button
                          size="small"
                          icon={<SendOutlined />}
                          loading={gonder.isPending && gonder.variables === r.teslim_id}
                          onClick={() => gonder.mutate(r.teslim_id)}
                        >
                          Onaya gönder
                        </Button>
                      )}
                      <Tooltip title="Islak imza için yazdır">
                        <Button
                          size="small"
                          icon={<PrinterOutlined />}
                          href={zimmetApi.formYolu(r.teslim_id)}
                          target="_blank"
                          aria-label="Formu yazdır"
                        />
                      </Tooltip>
                    </Space>
                  ),
                },
              ]
            : []),
        ]}
      />
      <IadeAl kalem={iadeKalem} kapat={() => setIadeKalem(null)} />
    </>
  );
}

export default function ZimmetlerPage() {
  const { yetkili } = useAuth();
  const yonetir = yetkili("zimmet.yonet");
  const [ver, setVer] = useState(false);
  const [sekme, setSekme] = useState<ZimmetKapsami>(yonetir ? "tum" : "benim");

  return (
    <Card
      title="Zimmetler"
      extra={
        yonetir && (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setVer(true)}>
            Zimmet ver
          </Button>
        )
      }
    >
      {sekme === "benim" && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          title="Onay bekleyen zimmet formlarınız Belgelerim ekranındadır."
        />
      )}
      <Tabs
        activeKey={sekme}
        onChange={(k) => setSekme(k as ZimmetKapsami)}
        destroyOnHidden
        items={[
          ...(yonetir ? [{ key: "tum", label: "Tümü", children: <ZimmetTablosu kapsam="tum" yonetir /> }] : []),
          { key: "benim", label: "Zimmetlerim", children: <ZimmetTablosu kapsam="benim" yonetir={false} /> },
          { key: "ekibim", label: "Ekibim", children: <ZimmetTablosu kapsam="ekibim" yonetir={yonetir} /> },
        ]}
      />
      <ZimmetVer acik={ver} kapat={() => setVer(false)} />
    </Card>
  );
}
