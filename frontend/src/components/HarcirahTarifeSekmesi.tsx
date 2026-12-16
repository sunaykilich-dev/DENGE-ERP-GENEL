/**
 * Harcırah tarifesi ve il grupları (Servis Maliyeti sekmesi, 2026-12-16).
 *
 * Tarife = il grubu × kademe için günlük harcırah ve gece konaklama; ayrıca
 * şirket aracı km başı maliyeti. Satır değiştirilmez: yeni tutar yeni bir
 * başlangıç tarihiyle eklenir, önceki satır bir gün öncesinde kapanır.
 * Yazma `maliyet.yaz`.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Form,
  Input,
  InputNumber,
  Modal,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useMemo, useState } from "react";

import { useAuth } from "../auth/AuthContext";
import { ApiError } from "../api/client";
import {
  harcirahApi,
  type HarcirahTarifesi,
  type IlGrubu,
  type Kademe,
  type TarifeKalemi,
} from "../api/harcirah";
import { tl } from "../api/servisMaliyet";
import { IL_SECENEKLERI } from "./IlSecici";

interface TarifeFormu {
  kalem: TarifeKalemi;
  il_grubu_id?: number;
  kademe?: Kademe;
  tutar: number;
  gecerlilik: Dayjs;
  gerekce?: string;
}

const tarih = (d: string | null) => (d ? dayjs(d).format("DD.MM.YYYY") : "—");

export default function HarcirahTarifeSekmesi() {
  const { yetkili } = useAuth();
  const yazar = yetkili("maliyet.yaz");
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<TarifeFormu>();
  const [ekle, setEkle] = useState(false);
  const [duzenlenenGrup, setDuzenlenenGrup] = useState<IlGrubu | null>(null);
  const [iller, setIller] = useState<string[]>([]);
  const [eskiler, setEskiler] = useState(false);

  const secenekler = useQuery({ queryKey: ["harcirah", "secenekler"], queryFn: harcirahApi.secenekler });
  const tarifeler = useQuery({ queryKey: ["harcirah", "tarifeler"], queryFn: harcirahApi.tarifeler });
  const gruplar = useQuery({ queryKey: ["harcirah", "il-gruplari"], queryFn: harcirahApi.ilGruplari });

  const tarifeEkle = useMutation({
    mutationFn: (v: TarifeFormu) =>
      harcirahApi.tarifeEkle({
        kalem: v.kalem,
        il_grubu_id: v.kalem === "KM" ? null : v.il_grubu_id,
        kademe: v.kalem === "KM" ? null : v.kademe,
        tutar: v.tutar,
        gecerlilik: v.gecerlilik.format("YYYY-MM-DD"),
        gerekce: v.gerekce || null,
      }),
    onSuccess: () => {
      message.success("Tarife eklendi");
      setEkle(false);
      void qc.invalidateQueries({ queryKey: ["harcirah"] });
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : String(e)),
  });
  const grupYaz = useMutation({
    mutationFn: () => harcirahApi.ilGrubuYaz(duzenlenenGrup!.id, iller),
    onSuccess: () => {
      message.success("İl grubu kaydedildi");
      setDuzenlenenGrup(null);
      void qc.invalidateQueries({ queryKey: ["harcirah"] });
    },
    onError: (e) => message.error(e instanceof ApiError ? e.message : String(e)),
  });

  const bugun = dayjs().format("YYYY-MM-DD");
  const gosterilen = useMemo(
    () => (tarifeler.data ?? []).filter((t) => eskiler || !t.valid_to || t.valid_to >= bugun),
    [tarifeler.data, eskiler, bugun],
  );

  // Eksik kombinasyonlar: bugün geçerli tarifesi olmayan (grup × kademe × kalem).
  const eksikler = useMemo(() => {
    const gecerli = (tarifeler.data ?? []).filter(
      (t) => t.valid_from <= bugun && (!t.valid_to || t.valid_to >= bugun),
    );
    const var_ = new Set(gecerli.map((t) => `${t.kalem}|${t.il_grubu_id ?? ""}|${t.kademe ?? ""}`));
    const sonuc: string[] = [];
    if (!var_.has("KM||")) sonuc.push("Şirket aracı km başı maliyeti");
    for (const g of gruplar.data ?? []) {
      for (const k of secenekler.data?.kademeler ?? []) {
        for (const kalem of ["GUNLUK", "KONAKLAMA"] as const) {
          if (!var_.has(`${kalem}|${g.id}|${k.kod}`)) {
            sonuc.push(`${kalem === "GUNLUK" ? "Günlük" : "Konaklama"} – ${g.ad} / ${k.ad}`);
          }
        }
      }
    }
    return sonuc;
  }, [tarifeler.data, gruplar.data, secenekler.data, bugun]);

  const kalem = Form.useWatch("kalem", form);

  return (
    <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
      {eksikler.length > 0 && !tarifeler.isLoading && (
        <Alert
          type="warning"
          showIcon
          title={`Bugün geçerli tarifesi olmayan ${eksikler.length} kalem var; bu kalemler görevlendirmede hesaplanamaz.`}
          description={eksikler.slice(0, 8).join(" · ") + (eksikler.length > 8 ? " …" : "")}
        />
      )}
      <Card
        size="small"
        title="Harcırah tarifesi"
        extra={
          <Space>
            <Button size="small" type={eskiler ? "primary" : "default"} onClick={() => setEskiler((v) => !v)}>
              Kapanmış tarifeler
            </Button>
            {yazar && (
              <Button
                type="primary"
                size="small"
                onClick={() => {
                  form.resetFields();
                  form.setFieldsValue({ kalem: "GUNLUK", gecerlilik: dayjs() });
                  setEkle(true);
                }}
              >
                Tarife ekle
              </Button>
            )}
          </Space>
        }
      >
        <Table<HarcirahTarifesi>
          rowKey="id"
          size="small"
          loading={tarifeler.isLoading}
          dataSource={gosterilen}
          pagination={false}
          scroll={{ x: 820 }}
          locale={{ emptyText: "Henüz tarife yok" }}
          columns={[
            { title: "Kalem", dataIndex: "kalem_adi" },
            { title: "İl grubu", dataIndex: "il_grubu", render: (v) => v ?? "—" },
            { title: "Kademe", dataIndex: "kademe_adi", render: (v) => v ?? "—" },
            { title: "Tutar", dataIndex: "tutar", align: "right", render: (v) => tl(v) },
            { title: "Başlangıç", dataIndex: "valid_from", render: tarih },
            {
              title: "Bitiş",
              dataIndex: "valid_to",
              render: (v: string | null) => (v ? tarih(v) : <Tag color="green">Açık</Tag>),
            },
            { title: "Gerekçe", dataIndex: "gerekce", render: (v) => v ?? "" },
            { title: "Giren", dataIndex: "giren", render: (v) => v ?? "" },
          ]}
        />
      </Card>
      <Card size="small" title="İl grupları">
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          Tarife il başına değil gruba göredir. Listede olmayan iller varsayılan gruba düşer.
        </Typography.Paragraph>
        <Table<IlGrubu>
          rowKey="id"
          size="small"
          pagination={false}
          loading={gruplar.isLoading}
          dataSource={gruplar.data ?? []}
          columns={[
            { title: "Grup", dataIndex: "ad", width: 160 },
            {
              title: "İller",
              render: (_, g) =>
                g.varsayilan ? (
                  <Typography.Text type="secondary">Başka gruba eklenmemiş bütün iller</Typography.Text>
                ) : (
                  g.iller.join(", ") || "—"
                ),
            },
            ...(yazar
              ? [
                  {
                    title: "",
                    width: 100,
                    render: (_: unknown, g: IlGrubu) =>
                      g.varsayilan ? null : (
                        <Button
                          size="small"
                          onClick={() => {
                            setIller(g.iller);
                            setDuzenlenenGrup(g);
                          }}
                        >
                          Düzenle
                        </Button>
                      ),
                  },
                ]
              : []),
          ]}
        />
      </Card>

      <Modal
        open={ekle}
        title="Harcırah tarifesi ekle"
        okText="Ekle"
        cancelText="Vazgeç"
        onCancel={() => setEkle(false)}
        onOk={() => void form.validateFields().then((v) => tarifeEkle.mutate(v))}
        confirmLoading={tarifeEkle.isPending}
        destroyOnHidden
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          Aynı kalemin açık tarifesi, yeni başlangıçtan bir gün önce kapanır. Geçmiş görevlendirmeler
          kayıtlı tutarlarıyla kalır.
        </Typography.Paragraph>
        <Form form={form} layout="vertical">
          <Form.Item name="kalem" label="Kalem" rules={[{ required: true }]}>
            <Select
              options={(secenekler.data?.kalemler ?? []).map((k) => ({ value: k.kod, label: k.ad }))}
            />
          </Form.Item>
          {kalem !== "KM" && (
            <Space.Compact block>
              <Form.Item
                name="il_grubu_id"
                label="İl grubu"
                rules={[{ required: true, message: "Seçin" }]}
                style={{ width: "50%" }}
              >
                <Select options={(gruplar.data ?? []).map((g) => ({ value: g.id, label: g.ad }))} />
              </Form.Item>
              <Form.Item
                name="kademe"
                label="Kademe"
                rules={[{ required: true, message: "Seçin" }]}
                style={{ width: "50%" }}
              >
                <Select
                  options={(secenekler.data?.kademeler ?? []).map((k) => ({ value: k.kod, label: k.ad }))}
                />
              </Form.Item>
            </Space.Compact>
          )}
          <Space wrap>
            <Form.Item name="tutar" label="Tutar (₺)" rules={[{ required: true, message: "Girin" }]}>
              <InputNumber min={0} precision={2} style={{ width: 180 }} />
            </Form.Item>
            <Form.Item name="gecerlilik" label="Geçerlilik başlangıcı" rules={[{ required: true }]}>
              <DatePicker format="DD.MM.YYYY" />
            </Form.Item>
          </Space>
          <Form.Item name="gerekce" label="Gerekçe">
            <Input maxLength={300} placeholder="Ör. 2027 yılı güncellemesi" />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        open={duzenlenenGrup !== null}
        title={`İl grubu: ${duzenlenenGrup?.ad ?? ""}`}
        okText="Kaydet"
        cancelText="Vazgeç"
        onCancel={() => setDuzenlenenGrup(null)}
        onOk={() => grupYaz.mutate()}
        confirmLoading={grupYaz.isPending}
        destroyOnHidden
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          Başka gruptaki bir il seçilirse bu gruba taşınır.
        </Typography.Paragraph>
        <Select
          mode="multiple"
          style={{ width: "100%" }}
          value={iller}
          onChange={setIller}
          options={IL_SECENEKLERI}
          optionFilterProp="label"
        />
      </Modal>
    </Space>
  );
}
