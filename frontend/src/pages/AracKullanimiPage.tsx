/**
 * İnsan Kaynakları › Araç Kullanımı (2026-12-28).
 *
 * - Herkes kendi aracının, yönetici ekibinin ihlallerini görür; şehir dışı ya da
 *   uzun yolu önceden bildirir.
 * - `arac_takip.yonet`: bütün ihlaller, mesajlar, kurallar ve bağlantı anahtarı.
 */
import { DeleteOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, DatePicker, Divider, Form, Input, InputNumber, Popconfirm, Select, Space, Switch, Table, Tabs, Tag, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useState } from "react";

import { aracTakipApi as at, type AracAyarlari, type AracIhlali, type CikisBildirimi } from "../api/aracTakip";
import type { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import SaatAlani from "../components/SaatAlani";
import WhatsappMesajlari from "../components/WhatsappMesajlari";

const TUR_RENGI: Record<string, string> = {
  MESAI_SONRASI: "orange",
  GECE: "red",
  HAFTA_SONU: "gold",
  SEHIR_DISI: "purple",
  GUNLUK_KM: "blue",
};

function Ihlaller() {
  const [ay, setAy] = useState<Dayjs>(dayjs());
  const ilk = ay.startOf("month").format("YYYY-MM-DD");
  const son = ay.endOf("month").format("YYYY-MM-DD");
  const veri = useQuery({ queryKey: ["arac-ihlaller", ilk], queryFn: () => at.ihlaller(ilk, son) });
  return (
    <>
      <DatePicker
        picker="month"
        format="MMMM YYYY"
        allowClear={false}
        value={ay}
        onChange={(v) => v && setAy(v)}
        disabledDate={(v) => v.isAfter(dayjs(), "month")}
        style={{ marginBottom: 12 }}
      />
      <Table<AracIhlali>
        size="small"
        rowKey="id"
        loading={veri.isLoading}
        dataSource={veri.data ?? []}
        pagination={{ pageSize: 25, hideOnSinglePage: true }}
        scroll={{ x: 600 }}
        locale={{ emptyText: "Bu ay kural dışı kullanım yok" }}
        columns={[
          { title: "Gün", dataIndex: "gun", render: (v: string) => dayjs(v).format("DD.MM ddd") },
          { title: "Plaka", dataIndex: "plaka", className: "mono" },
          { title: "Kullanan", dataIndex: "kisi", render: (v: string | null) => v ?? "Ortak araç" },
          { title: "Kural", dataIndex: "tur_adi", render: (v: string, r) => <Tag color={TUR_RENGI[r.tur]}>{v}</Tag> },
          { title: "Ayrıntı", dataIndex: "ayrinti" },
        ]}
      />
    </>
  );
}

function Cikislar() {
  const { message } = App.useApp();
  const { yetkili } = useAuth();
  const yonetir = yetkili("arac_takip.yonet");
  const qc = useQueryClient();
  const [form] = Form.useForm<{ arac_id: number; tarih: [Dayjs, Dayjs]; yer: string; neden: string }>();
  const araclar = useQuery({ queryKey: ["arac-takip-araclar"], queryFn: at.araclar });
  const liste = useQuery({ queryKey: ["arac-cikislar"], queryFn: at.cikislar });
  const yenile = () => void qc.invalidateQueries({ queryKey: ["arac-cikislar"] });
  const ekle = useMutation({
    mutationFn: at.cikisEkle,
    onSuccess: () => {
      message.success("Bildirim kaydedildi");
      form.resetFields();
      yenile();
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  const sil = useMutation({ mutationFn: at.cikisSil, onSuccess: yenile, onError: (e: ApiError) => void message.error(e.message) });
  return (
    <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
      <Card size="small" title="Şehir dışı ya da uzun yol bildir">
        <Form
          form={form}
          layout="vertical"
          style={{ maxWidth: 520 }}
          onFinish={(v) =>
            ekle.mutate({
              arac_id: v.arac_id,
              baslangic: v.tarih[0].format("YYYY-MM-DD"),
              bitis: v.tarih[1].format("YYYY-MM-DD"),
              yer: v.yer,
              neden: v.neden,
            })
          }
        >
          <Form.Item name="arac_id" label="Araç" rules={[{ required: true, message: "Araç seçin" }]}>
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="Plaka"
              options={(araclar.data ?? []).map((a) => ({ value: a.id, label: `${a.plaka}${a.kisi ? ` · ${a.kisi}` : " · ortak araç"}` }))}
            />
          </Form.Item>
          <Form.Item name="tarih" label="Gidiş – dönüş" rules={[{ required: true, message: "Tarih seçin" }]}>
            <DatePicker.RangePicker format="DD.MM.YYYY" disabledDate={(d) => !yonetir && d.isBefore(dayjs(), "day")} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="yer" label="Gidilecek yer" rules={[{ required: true, min: 2, message: "Yer yazın" }]}>
            <Input maxLength={120} />
          </Form.Item>
          <Form.Item name="neden" label="Neden" rules={[{ required: true, min: 3, message: "Neden yazın" }]}>
            <Input maxLength={300} />
          </Form.Item>
          <Button type="primary" htmlType="submit" loading={ekle.isPending}>
            Bildir
          </Button>
        </Form>
      </Card>
      <Table<CikisBildirimi>
        size="small"
        rowKey="id"
        loading={liste.isLoading}
        dataSource={liste.data ?? []}
        pagination={{ pageSize: 25, hideOnSinglePage: true }}
        scroll={{ x: 600 }}
        locale={{ emptyText: "Bildirim yok" }}
        columns={[
          {
            title: "Tarih",
            key: "t",
            render: (_, r) =>
              r.baslangic === r.bitis
                ? dayjs(r.baslangic).format("DD.MM.YYYY")
                : `${dayjs(r.baslangic).format("DD.MM")} – ${dayjs(r.bitis).format("DD.MM.YYYY")}`,
          },
          { title: "Plaka", dataIndex: "plaka", className: "mono" },
          { title: "Yer", dataIndex: "yer" },
          { title: "Neden", dataIndex: "neden" },
          { title: "Bildiren", dataIndex: "bildiren" },
          {
            title: "",
            key: "x",
            align: "right",
            render: (_, r) =>
              (yonetir || (r.benim && !dayjs(r.baslangic).isBefore(dayjs(), "day"))) && (
                <Popconfirm title="Bildirim silinsin mi?" onConfirm={() => sil.mutate(r.id)}>
                  <Button size="small" type="text" danger icon={<DeleteOutlined />} aria-label="Sil" />
                </Popconfirm>
              ),
          },
        ]}
      />
    </Space>
  );
}

function Kurallar() {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<AracAyarlari>();
  const veri = useQuery({ queryKey: ["arac-ayarlar"], queryFn: at.ayarlar });
  const d = veri.data;
  useEffect(() => {
    if (d) form.setFieldsValue(d.degerler);
  }, [d, form]);
  const yenile = () => void qc.invalidateQueries({ queryKey: ["arac-ayarlar"] });
  const kaydet = useMutation({
    mutationFn: at.ayarYaz,
    onSuccess: () => {
      message.success("Kurallar kaydedildi");
      yenile();
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  const anahtar = useMutation({
    mutationFn: at.anahtarUret,
    onSuccess: (a) => {
      yenile();
      modal.info({
        title: "Araç takip bağlantı anahtarı",
        width: 560,
        content: (
          <>
            <Typography.Paragraph copyable className="mono">
              {a.anahtar}
            </Typography.Paragraph>
            <Typography.Paragraph type="secondary">
              Yalnız şimdi görünür. Araç takip firmasına güvenli bir yoldan iletin.
            </Typography.Paragraph>
          </>
        ),
      });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  const adres = `${window.location.origin}/api/arac-takip/veri`;
  return (
    <Form form={form} layout="vertical" onFinish={(v) => kaydet.mutate(v)} disabled={veri.isLoading}>
      <Alert
        type="warning"
        showIcon
        style={{ marginBottom: 16 }}
        title="Açmadan önce personeli bilgilendirin"
        description="Bu takip mesai dışındaki konumu da işler. Araç kullananlara yazılı aydınlatma yapılmadan ve hukuk görüşü alınmadan açmayın."
      />
      <Space wrap size="large">
        <Form.Item name="arac_bildirim_acik" label="Araç takibi açık" valuePropName="checked">
          <Switch />
        </Form.Item>
        <SaatAlani ad="arac_aksam_saati" etiket="Hafta içi, sonrası uyarı" />
        <SaatAlani ad="arac_gece_saati" etiket="Gece başlangıcı" />
        <SaatAlani ad="arac_sabah_saati" etiket="Gece bitişi" />
        <SaatAlani ad="arac_cumartesi_saati" etiket="Cumartesi, sonrası uyarı" />
        <Form.Item name="arac_gunluk_km_siniri" label="Günlük km sınırı">
          <InputNumber min={1} max={2000} />
        </Form.Item>
      </Space>
      <Typography.Paragraph type="secondary">Pazar günü her kullanım uyarı üretir.</Typography.Paragraph>
      <Divider titlePlacement="start">Şehir dışı</Divider>
      <Typography.Paragraph type="secondary">
        Araç takip sistemi il adı gönderiyorsa il listesine, göndermiyorsa merkeze uzaklığa bakılır. İkisi de boşsa bu kural çalışmaz.
      </Typography.Paragraph>
      <Form.Item name="arac_izinli_iller" label="İzinli iller" style={{ maxWidth: 520 }}>
        <Select mode="tags" tokenSeparators={[","]} placeholder="ör. İstanbul" open={false} />
      </Form.Item>
      <Space wrap size="large">
        <Form.Item name="arac_merkez_enlem" label="Merkez enlem">
          <InputNumber min={35} max={43} step={0.0001} style={{ width: 140 }} />
        </Form.Item>
        <Form.Item name="arac_merkez_boylam" label="Merkez boylam">
          <InputNumber min={25} max={46} step={0.0001} style={{ width: 140 }} />
        </Form.Item>
        <Form.Item name="arac_sehir_yaricap_km" label="Yarıçap (km)">
          <InputNumber min={1} max={500} />
        </Form.Item>
      </Space>
      <Divider titlePlacement="start">Kime haber verilsin</Divider>
      <Form.Item
        name="arac_bildirim_yonetici_idleri"
        label="Ek yöneticiler"
        extra="Aracın kullanıcısına ve kendi yöneticisine zaten gider."
        style={{ maxWidth: 520 }}
      >
        <Select mode="multiple" optionFilterProp="label" options={(d?.kisiler ?? []).map((k) => ({ value: k.id, label: k.ad }))} />
      </Form.Item>
      <Form.Item name="arac_veri_saklama_gun" label="Ham konum verisi kaç gün saklansın">
        <InputNumber min={1} max={365} />
      </Form.Item>
      <Button type="primary" htmlType="submit" loading={kaydet.isPending}>
        Kaydet
      </Button>
      <Divider titlePlacement="start">Araç takip bağlantısı</Divider>
      <Typography.Paragraph>
        Adres: <Typography.Text copyable>{adres}</Typography.Text>
        <br />
        Son veri: {d?.son_veri ? dayjs(d.son_veri).format("DD.MM.YYYY HH:mm") : "henüz gelmedi"}
      </Typography.Paragraph>
      <Popconfirm
        title={d?.anahtar_var ? "Yeni anahtar üretilsin mi? Eskisi hemen geçersiz olur." : "Bağlantı anahtarı üretilsin mi?"}
        onConfirm={() => anahtar.mutate()}
      >
        <Button loading={anahtar.isPending}>{d?.anahtar_var ? "Anahtarı yenile" : "Anahtar üret"}</Button>
      </Popconfirm>
    </Form>
  );
}

export default function AracKullanimiPage() {
  const { yetkili } = useAuth();
  return (
    <Card title="Araç Kullanımı">
      <Tabs
        destroyOnHidden
        items={[
          { key: "ihlal", label: "Kural dışı kullanım", children: <Ihlaller /> },
          { key: "cikis", label: "Şehir dışı bildirimi", children: <Cikislar /> },
          ...(yetkili("arac_takip.yonet")
            ? [
                { key: "mesaj", label: "Mesajlar", children: <WhatsappMesajlari anahtar="arac-mesajlar" getir={at.mesajlar} /> },
                { key: "kural", label: "Kurallar", children: <Kurallar /> },
              ]
            : []),
        ]}
      />
    </Card>
  );
}
