/**
 * Devam Takibi › Kapı QR'ları: kapının yeri ve kabul edilen uzaklık.
 * QR okutan telefonun kapıya uzaklığı buna göre ölçülür (30 Ara 2026).
 */
import { AimOutlined } from "@ant-design/icons";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Form, Input, InputNumber, Modal, Space, Typography } from "antd";
import { useState } from "react";

import type { ApiError } from "../api/client";
import { pdksApi, type PdksKapisi } from "../api/pdks";
import { konumAl } from "../api/servisZaman";

/** Google Haritalar'dan kopyalanan "39.920770, 32.854110" biçimi. */
export function koordinatCoz(metin: string): { enlem: number; boylam: number } | null {
  const m = /^\s*\(?\s*(-?\d{1,2}(?:\.\d+)?)\s*[,;\s]\s*(-?\d{1,3}(?:\.\d+)?)\s*\)?\s*$/.exec(metin);
  if (!m) return null;
  const [enlem, boylam] = [Number(m[1]), Number(m[2])];
  return Math.abs(enlem) <= 90 && Math.abs(boylam) <= 180 ? { enlem, boylam } : null;
}

interface Alanlar {
  yer: string;
  yaricap_m: number;
}

export default function KapiKonumPenceresi({ kapi, onKapat }: { kapi: PdksKapisi; onKapat: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<Alanlar>();
  const [okunuyor, setOkunuyor] = useState(false);
  const [dogruluk, setDogruluk] = useState<number | null>(null);
  const yer = koordinatCoz(Form.useWatch("yer", form) ?? "");
  const kaydet = useMutation({
    mutationFn: (v: Alanlar) => pdksApi.kapiKonumu(kapi.id, { ...koordinatCoz(v.yer)!, yaricap_m: v.yaricap_m }),
    onSuccess: () => {
      message.success(`${kapi.ad} konumu kaydedildi`);
      void qc.invalidateQueries({ queryKey: ["pdks-kapilar"] });
      onKapat();
    },
    onError: (e: ApiError) => void message.error(e.message),
  });

  const buradanAl = async () => {
    setOkunuyor(true);
    const k = await konumAl(15_000);
    setOkunuyor(false);
    if (k.enlem == null || k.boylam == null) {
      void message.error("Konum alınamadı. Tarayıcının konum iznini açıp yeniden deneyin.");
      return;
    }
    setDogruluk(Math.round(k.dogruluk_m ?? 0));
    form.setFieldValue("yer", `${k.enlem.toFixed(6)}, ${k.boylam.toFixed(6)}`);
  };

  return (
    <Modal
      open
      title={`${kapi.ad} — konum`}
      okText="Kaydet"
      cancelText="Vazgeç"
      confirmLoading={kaydet.isPending}
      onCancel={onKapat}
      onOk={() => form.submit()}
    >
      <Typography.Paragraph type="secondary">
        QR okutan kişinin telefonu bu noktaya seçilen uzaklıktan yakınsa kayıt şirket içi sayılır.
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          yer: kapi.enlem != null ? `${kapi.enlem}, ${kapi.boylam}` : "",
          yaricap_m: kapi.yaricap_m,
        }}
        onFinish={(v) => kaydet.mutate(v)}
      >
        <Form.Item
          name="yer"
          label="Konum (enlem, boylam)"
          extra="Google Haritalar'da kapıya sağ tıklayıp çıkan sayıları kopyalayabilirsiniz."
          rules={[
            {
              validator: (_, v: string) =>
                koordinatCoz(v ?? "") ? Promise.resolve() : Promise.reject(new Error("Örnek: 39.920770, 32.854110")),
            },
          ]}
        >
          <Input placeholder="39.920770, 32.854110" />
        </Form.Item>
        <Space wrap style={{ marginBottom: 16 }}>
          <Button icon={<AimOutlined />} loading={okunuyor} onClick={() => void buradanAl()}>
            Kapıdayım, konumumu al
          </Button>
          {yer && (
            <a href={`https://www.google.com/maps?q=${yer.enlem},${yer.boylam}`} target="_blank" rel="noreferrer">
              Haritada gör
            </a>
          )}
        </Space>
        {dogruluk != null && dogruluk > 50 && (
          <Alert
            type="warning"
            showIcon
            style={{ marginBottom: 16 }}
            title={`Bu okuma ${dogruluk} metre sapabilir. Telefonla ve açık alanda alın ya da haritadan kopyalayın.`}
          />
        )}
        <Form.Item
          name="yaricap_m"
          label="Kabul edilen uzaklık (metre)"
          extra="Bina içinde GPS saptığı için 100 metrenin altı önerilmez."
          rules={[{ required: true, message: "50 ile 2000 arasında" }]}
        >
          <InputNumber min={50} max={2000} step={50} precision={0} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
