/**
 * Güvenlik Sistemleri formları (2026-12-03 sahip kararı).
 *
 * Güvenlik işinde onarım/bakım fişi ve genel servis formu yerine Denge kâğıt
 * formları: Bakım işinde "Servis Bakım Formu", diğer işlerde "Teknik Servis
 * Formu" (PR.07-FR.08, sıra no otomatik). "Formu doldur" kâğıttaki kutuları
 * (servis türü, saatler, yapılan işlem, sonuç, not) sistemde doldurur; ürün,
 * parça, firma, ekip ve imza işten gelir. Bakımda cihaz maddeleri cihaz
 * kartındaki "Bakım formu"ndan girilir.
 */
import { EditOutlined, FilePdfOutlined } from "@ant-design/icons";
import { useMutation, useQuery } from "@tanstack/react-query";
import { App, Button, Checkbox, Col, Form, Input, Modal, Radio, Row, Space, Tag } from "antd";
import { useEffect, useState } from "react";

import { teknikServisApi, type TeknikServisFormu } from "../api/teknikServis";

export function guvenlikFormluMu(birim?: string | null): boolean {
  return birim === "GUVENLIK";
}

export function guvenlikFormAdi(tur?: string | null): string {
  return tur === "PLANSIZ_BAKIM" || tur === "PB" ? "Servis Bakım Formu" : "Teknik Servis Formu";
}

export default function GuvenlikFormuDugmeleri({
  isId,
  tur,
  formNo,
  duzenlenebilir,
  etiket = true,
}: {
  isId: number;
  tur: string;
  formNo?: string | null;
  duzenlenebilir: boolean;
  etiket?: boolean;
}) {
  const [acik, setAcik] = useState(false);
  const ad = guvenlikFormAdi(tur);
  return (
    <>
      {formNo && <Tag className="mono">Form {formNo}</Tag>}
      {duzenlenebilir && (
        <Button icon={<EditOutlined />} onClick={() => setAcik(true)}>
          {etiket ? "Formu doldur" : ""}
        </Button>
      )}
      <Button icon={<FilePdfOutlined />} href={teknikServisApi.guvenlikFormuYolu(isId)} target="_blank" aria-label={ad}>
        {etiket ? ad : ""}
      </Button>
      {acik && <FormPenceresi isId={isId} ad={ad} onKapat={() => setAcik(false)} />}
    </>
  );
}

function FormPenceresi({ isId, ad, onKapat }: { isId: number; ad: string; onKapat: () => void }) {
  const { message } = App.useApp();
  const [form] = Form.useForm<TeknikServisFormu>();
  const veri = useQuery({ queryKey: ["teknik-servis-formu", isId], queryFn: () => teknikServisApi.teknikServisFormu(isId) });
  const sozluk = useQuery({ queryKey: ["servis-form-verileri"], queryFn: teknikServisApi.formVerileri, staleTime: 5 * 60_000 });
  useEffect(() => {
    if (veri.data) form.setFieldsValue(veri.data);
  }, [veri.data, form]);
  const kaydet = useMutation({
    mutationFn: (g: TeknikServisFormu) => teknikServisApi.teknikServisFormuKaydet(isId, g),
    onSuccess: () => {
      message.success(`${ad} kaydedildi`);
      onKapat();
    },
    onError: (e: Error) => void message.error(e.message),
  });
  const s = sozluk.data?.teknik_servis_formu;
  return (
    <Modal
      open
      title={`${ad}${veri.data?.form_no ? ` — Sıra no ${veri.data.form_no}` : ""}`}
      onCancel={onKapat}
      onOk={() => form.submit()}
      okText="Kaydet"
      cancelText="Vazgeç"
      confirmLoading={kaydet.isPending}
      destroyOnHidden
      width={680}
    >
      <Form
        form={form}
        layout="vertical"
        disabled={veri.isLoading}
        onFinish={(v) =>
          kaydet.mutate({
            servis_turleri: v.servis_turleri ?? [],
            baslangic_saati: v.baslangic_saati?.trim() || null,
            bitis_saati: v.bitis_saati?.trim() || null,
            yapilan_islem: v.yapilan_islem?.trim() || null,
            sonuc: v.sonuc ?? null,
            not: v.not?.trim() || null,
          })
        }
      >
        <Form.Item name="servis_turleri" label="Servis türü">
          <Checkbox.Group>
            <Space wrap size={[12, 4]}>
              {(s?.servis_turleri ?? []).map((t) => (
                <Checkbox key={t.kod} value={t.kod}>
                  {t.ad}
                </Checkbox>
              ))}
            </Space>
          </Checkbox.Group>
        </Form.Item>
        <Row gutter={12}>
          <Col span={12}>
            <Form.Item name="baslangic_saati" label="Başlangıç saati" extra="Süre kaydından önerilir.">
              <Input placeholder="09:30" maxLength={5} />
            </Form.Item>
          </Col>
          <Col span={12}>
            <Form.Item name="bitis_saati" label="Bitiş saati">
              <Input placeholder="11:00" maxLength={5} />
            </Form.Item>
          </Col>
        </Row>
        <Form.Item name="yapilan_islem" label="Yapılan işlem">
          <Input.TextArea rows={4} maxLength={4000} />
        </Form.Item>
        <Form.Item name="sonuc" label="Sonuç">
          <Radio.Group options={(s?.sonuclar ?? []).map((x) => ({ value: x.kod, label: x.ad }))} />
        </Form.Item>
        <Form.Item name="not" label="Not">
          <Input.TextArea rows={2} maxLength={2000} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
