import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  App,
  Button,
  Checkbox,
  Form,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import dayjs from "dayjs";
import { useState } from "react";

import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";

interface Tarife {
  id: number;
  partner_id: number | null;
  partner_title: string | null;
  work_type: string;
  product_group: string;
  unit_price: number;
  valid_from: string;
  valid_to: string | null;
  notes: string | null;
  genel: boolean;
  product_id: number | null;
  product_name: string | null;
}

interface Urun {
  id: number;
  code: string;
  name: string;
  type: string;
}

/** Ekrandaki bir satır: iş tipi × (tüm modeller | tek model). */
interface Satir {
  anahtar: string;
  tip: string;
  urunId: number | null;
  urunAdi: string | null;
  gecerli: Tarife | null;
  ozelMi: boolean;
}

/** Modal'ın ne için açıldığı. `yeniModel` = model seçilecek. */
interface Acik {
  tip: string;
  urunId: number | null;
  urunAdi: string | null;
  yeniModel: boolean;
}

// Fiyatı cihaza göre değişmeyen iş tipleri — model satırı önerilmez.
const MODELSIZ = new Set(["YOL_KM", "KESIF"]);

const IS_TIPI_ADI: Record<string, string> = {
  ATS_MONTAJ: "ATS montajı",
  OBD_ATS_MONTAJ: "OBD'li ATS montajı",
  DASHCAM_MONTAJ: "Dashcam montajı",
  HARICI_KAMERA_MONTAJ: "Harici kamera montajı",
  SOKUM: "Söküm",
  SOK_TAK: "Sök-tak",
  DEGISIM: "Değişim",
  ARIZA: "Arıza",
  KESIF: "Keşif",
  YOL_KM: "Yol (km başına)",
};

/**
 * Montaj noktasının iş tipi başına hak ediş fiyatı.
 *
 * Tarife TARİHLİDİR: fiyat değiştirmek satırı düzenlemek değil, yürürlüktekini
 * kapatıp yenisini açmaktır. Hak ediş çözümlemesi işin TAMAMLANMA tarihine
 * bakar, bu yüzden geçmiş aylar yeni fiyattan yeniden hesaplanmaz. Ekran bunu
 * gizlemez — "düzenle" değil "yeni fiyat" der.
 *
 * Noktaya özel fiyat yoksa GENEL tarife uygulanır ve öyle gösterilir; boş bir
 * liste "fiyat yok" izlenimi verirdi, oysa iş fiyatsız kalmıyor.
 */
export default function MontajTarifeleri({ hesapId }: { hesapId: number }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { yetkili } = useAuth();
  const [acik, setAcik] = useState<Acik | null>(null);
  const [form] = Form.useForm();

  const tarifeler = useQuery({
    queryKey: ["tarifeler", hesapId],
    queryFn: () =>
      api.get<Tarife[]>(`/api/tarifeler?montaj_noktasi_id=${hesapId}`),
  });
  const urunler = useQuery({
    queryKey: ["urunler-tarife"],
    queryFn: () => api.get<Urun[]>("/api/urunler?limit=20000"),
    staleTime: 300_000,
  });
  const isTipleri = useQuery({
    queryKey: ["tarife-is-tipleri"],
    queryFn: () => api.get<string[]>("/api/tarifeler/is-tipleri"),
  });

  const kaydet = useMutation({
    mutationFn: (v: Record<string, unknown>) => api.post("/api/tarifeler", v),
    onSuccess: () => {
      message.success("Yeni fiyat yürürlüğe girdi");
      setAcik(null);
      form.resetFields();
      qc.invalidateQueries({ queryKey: ["tarifeler"] });
      qc.invalidateQueries({ queryKey: ["tarife-onizle"] });
    },
    onError: (e: Error) => message.error(e.message),
  });
  const kaldir = useMutation({
    mutationFn: (id: number) => api.post(`/api/tarifeler/${id}/kapat`, {}),
    onSuccess: () => {
      message.success(
        "Model fiyatı kaldırıldı; tüm modeller fiyatı uygulanacak",
      );
      qc.invalidateQueries({ queryKey: ["tarifeler"] });
      qc.invalidateQueries({ queryKey: ["tarife-onizle"] });
    },
    onError: (e: Error) => void message.error(e.message),
  });

  const hepsi = tarifeler.data ?? [];
  const yururlukte = hepsi.filter((t) => !t.valid_to);
  const gecmis = hepsi.filter((t) => t.valid_to);

  // İş tipi başına "tüm modeller" satırı + fiyatı tanımlı her model için bir
  // satır. Model satırının fiyatı: noktaya özel model > genel model. Model
  // fiyatı yoksa o model "tüm modeller" fiyatını alır (satırı görünmez).
  const bul = (tip: string, urunId: number | null, genel: boolean) =>
    yururlukte.find(
      (t) =>
        t.work_type === tip &&
        (t.product_id ?? null) === urunId &&
        t.genel === genel,
    );
  const satirlar: Satir[] = (isTipleri.data ?? []).flatMap((tip) => {
    const ozel = bul(tip, null, false);
    const genel = bul(tip, null, true);
    const ana: Satir = {
      anahtar: tip,
      tip,
      urunId: null,
      urunAdi: null,
      gecerli: ozel ?? genel ?? null,
      ozelMi: Boolean(ozel),
    };
    const modeller = new Map<number, string>();
    yururlukte
      .filter((t) => t.work_type === tip && t.product_id != null)
      .forEach((t) =>
        modeller.set(t.product_id!, t.product_name ?? `#${t.product_id}`),
      );
    const alt: Satir[] = [...modeller.entries()]
      .sort((a, b) => a[1].localeCompare(b[1], "tr"))
      .map(([urunId, urunAdi]) => {
        const o = bul(tip, urunId, false);
        const g = bul(tip, urunId, true);
        return {
          anahtar: `${tip}:${urunId}`,
          tip,
          urunId,
          urunAdi,
          gecerli: o ?? g ?? null,
          ozelMi: Boolean(o),
        };
      });
    return [ana, ...alt];
  });

  const urunSecenekleri = (urunler.data ?? [])
    .filter((u) => u.type === "CIHAZ_SERILI")
    .sort((a, b) => a.name.localeCompare(b.name, "tr"))
    .map((u) => ({ value: u.id, label: u.name }));

  const tl = (v: number) =>
    `${Number(v).toLocaleString("tr-TR", { minimumFractionDigits: 2 })} ₺`;

  return (
    <Space orientation="vertical" size={12} style={{ width: "100%" }}>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        Fiyat değişince geçmiş işler ESKİ fiyattan hesaplanmaya devam eder; hak
        ediş işin tamamlanma tarihindeki tarifeyi kullanır.
      </Typography.Text>

      <Table<Satir>
        rowKey="anahtar"
        size="small"
        pagination={false}
        loading={tarifeler.isLoading}
        dataSource={satirlar}
        columns={[
          {
            title: "İş tipi / model",
            render: (_: unknown, s: Satir) =>
              s.urunId == null ? (
                <Typography.Text strong>
                  {IS_TIPI_ADI[s.tip] ?? s.tip.replaceAll("_", " ")}
                </Typography.Text>
              ) : (
                <span style={{ paddingLeft: 16 }}>
                  <Typography.Text type="secondary">↳ </Typography.Text>
                  {s.urunAdi}
                </span>
              ),
          },
          {
            title: "Birim fiyat",
            align: "right" as const,
            render: (_: unknown, s: Satir) =>
              s.gecerli ? (
                <span className="tutar">{tl(s.gecerli.unit_price)}</span>
              ) : (
                <Typography.Text type="secondary">tanımsız</Typography.Text>
              ),
          },
          {
            title: "Kaynak",
            render: (_: unknown, s: Satir) =>
              !s.gecerli ? (
                <Tag>—</Tag>
              ) : s.ozelMi ? (
                <Tag color="blue">bu noktaya özel</Tag>
              ) : (
                <Tooltip title="Bu nokta için özel fiyat tanımlı değil; genel tarife (tüm noktalar) uygulanıyor.">
                  <Tag>genel tarife</Tag>
                </Tooltip>
              ),
          },
          {
            title: "Yürürlük",
            render: (_: unknown, s: Satir) =>
              s.gecerli ? (
                <Typography.Text
                  type="secondary"
                  className="mono"
                  style={{ fontSize: 12, whiteSpace: "nowrap" }}
                >
                  {dayjs(s.gecerli.valid_from).format("DD.MM.YYYY")}
                </Typography.Text>
              ) : null,
          },
          ...(yetkili("hakedis.yaz")
            ? [
                {
                  title: "",
                  align: "right" as const,
                  render: (_: unknown, s: Satir) => (
                    <Space size={4}>
                      <Button
                        size="small"
                        onClick={() => {
                          setAcik({
                            tip: s.tip,
                            urunId: s.urunId,
                            urunAdi: s.urunAdi,
                            yeniModel: false,
                          });
                          form.setFieldsValue({
                            unit_price: s.gecerli?.unit_price ?? null,
                            genel: false,
                            notes: undefined,
                          });
                        }}
                      >
                        Yeni fiyat
                      </Button>
                      {s.urunId == null && !MODELSIZ.has(s.tip) && (
                        <Tooltip title="Bu iş tipinde belirli bir cihaz modeline farklı fiyat">
                          <Button
                            size="small"
                            onClick={() => {
                              setAcik({
                                tip: s.tip,
                                urunId: null,
                                urunAdi: null,
                                yeniModel: true,
                              });
                              form.setFieldsValue({
                                product_id: null,
                                unit_price: s.gecerli?.unit_price ?? null,
                                genel: false,
                                notes: undefined,
                              });
                            }}
                          >
                            + Model
                          </Button>
                        </Tooltip>
                      )}
                      {s.urunId != null && s.ozelMi && s.gecerli && (
                        <Popconfirm
                          title="Bu noktaya özel model fiyatı kaldırılsın mı?"
                          description="Geçmiş işler etkilenmez; bundan sonra genel ya da tüm modeller fiyatı uygulanır."
                          okText="Kaldır"
                          cancelText="Vazgeç"
                          onConfirm={() => kaldir.mutate(s.gecerli!.id)}
                        >
                          <Button size="small" danger type="text">
                            Kaldır
                          </Button>
                        </Popconfirm>
                      )}
                    </Space>
                  ),
                },
              ]
            : []),
        ]}
      />

      {gecmis.length > 0 && (
        <details>
          <summary
            style={{ cursor: "pointer", fontSize: 12, color: "#68758a" }}
          >
            Geçmiş fiyatlar ({gecmis.length})
          </summary>
          <Table
            rowKey="id"
            size="small"
            pagination={false}
            style={{ marginTop: 8 }}
            dataSource={gecmis}
            columns={[
              {
                title: "İş tipi",
                dataIndex: "work_type",
                render: (t: string) => IS_TIPI_ADI[t] ?? t.replaceAll("_", " "),
              },
              {
                title: "Model",
                dataIndex: "product_name",
                render: (v: string | null) => v ?? "tüm modeller",
              },
              {
                title: "Kapsam",
                dataIndex: "genel",
                render: (g: boolean) => (g ? "genel" : "bu nokta"),
              },
              {
                title: "Fiyat",
                dataIndex: "unit_price",
                align: "right" as const,
                render: (v: number) => (
                  <span className="tutar">{Number(v).toFixed(2)} ₺</span>
                ),
              },
              {
                title: "Dönem",
                render: (_: unknown, t: Tarife) => (
                  <span className="mono" style={{ fontSize: 12 }}>
                    {dayjs(t.valid_from).format("DD.MM.YYYY")} –{" "}
                    {t.valid_to ? dayjs(t.valid_to).format("DD.MM.YYYY") : "—"}
                  </span>
                ),
              },
              { title: "Not", dataIndex: "notes" },
            ]}
          />
        </details>
      )}

      <Modal
        open={acik !== null}
        title={
          acik
            ? `Yeni fiyat · ${IS_TIPI_ADI[acik.tip] ?? acik.tip}${
                acik.urunAdi
                  ? ` · ${acik.urunAdi}`
                  : acik.yeniModel
                    ? " · model"
                    : " · tüm modeller"
              }`
            : ""
        }
        okText="Yürürlüğe al"
        cancelText="Vazgeç"
        confirmLoading={kaydet.isPending}
        onCancel={() => setAcik(null)}
        onOk={() =>
          form.validateFields().then((v) =>
            kaydet.mutate({
              partner_id: v.genel ? null : hesapId,
              work_type: acik!.tip,
              product_id: acik!.yeniModel ? v.product_id : acik!.urunId,
              unit_price: v.unit_price,
              notes: v.notes || null,
            }),
          )
        }
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          Yeni fiyat bugünden itibaren (bugün tarihli işler dahil) geçerli olur;
          önceki günlerde tamamlanmış işler eski fiyattan hesaplanmaya devam
          eder. Aynı gün ikinci kez girilen fiyat o günün fiyatını düzeltir.
          Model fiyatı, aynı iş tipindeki "tüm modeller" fiyatından önce
          uygulanır.
        </Typography.Paragraph>
        <Form form={form} layout="vertical">
          {acik?.yeniModel && (
            <Form.Item
              name="product_id"
              label="Cihaz modeli"
              rules={[{ required: true, message: "Model seçin" }]}
            >
              <Select
                showSearch
                optionFilterProp="label"
                placeholder="Ör. H20P"
                loading={urunler.isLoading}
                options={urunSecenekleri}
              />
            </Form.Item>
          )}
          <Form.Item
            name="unit_price"
            label="Birim fiyat (₺)"
            rules={[{ required: true, message: "Fiyat girin" }]}
          >
            <InputNumber min={0} step={50} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item
            name="genel"
            valuePropName="checked"
            style={{ marginBottom: 12 }}
            extra="İşaretlenirse fiyat genel tarifeye yazılır; noktaya özel fiyatı olmayan bütün montaj noktalarında geçerli olur."
          >
            <Checkbox>Tüm montaj noktaları için (genel tarife)</Checkbox>
          </Form.Item>
          <Form.Item name="notes" label="Not (isteğe bağlı)">
            <input
              className="ant-input"
              placeholder="Ör. 2026 zammı, sözleşme revizyonu"
              maxLength={300}
            />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
