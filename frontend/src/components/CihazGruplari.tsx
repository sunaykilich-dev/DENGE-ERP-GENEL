/**
 * Seri numarası olmadan toplu cihaz (2026-12-03 sahip kararı).
 *
 * - `CihazGruplariAlani`: açılış formunda marka/model + adet; her grup o kadar
 *   cihaz satırı açar ("Seri girilmedi"). Ör. IFM: 20 × POWERGUARD 5030A ve
 *   30 × kapı dedektörü.
 * - `SeriGirisPenceresi`: kapanıştan önce serisi girilmemiş cihazların
 *   serilerini tek pencerede girer; barkod okuyucu Enter'ı bir sonraki satıra
 *   geçirir. Seri girilmemiş cihaz varken iş tamamlanamaz (sunucu 409).
 */
import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import { App, Button, Card, Col, Form, Input, type InputRef, InputNumber, Modal, Row, Space, Typography } from "antd";
import { useRef, useState } from "react";

import { teknikServisApi, type IsSerisi } from "../api/teknikServis";
import { MarkaModelAlanlari } from "./MarkaModelSecici";

export interface CihazGrubu {
  marka?: string;
  model?: string;
  adet?: number;
}

/** Açılış formu: `cihaz_gruplari` Form.List'i. */
export function CihazGruplariAlani({ birim }: { birim?: string }) {
  const form = Form.useFormInstance();
  const gruplar: CihazGrubu[] | undefined = Form.useWatch("cihaz_gruplari", form);
  const toplam = (gruplar ?? []).reduce((t, g) => t + (g?.adet ?? 0), 0);
  return (
    <Form.Item
      label="Seri numarası sonra girilecek cihazlar"
      extra="Toplu bakım için: marka ve modeli seçip adedi yazın; o kadar cihaz satırı açılır. Seriler kapanışta girilir — seri girilmeden iş kapatılamaz."
    >
      <Form.List name="cihaz_gruplari">
        {(alanlar, { add, remove }) => (
          <Space orientation="vertical" style={{ width: "100%" }} size={8}>
            {alanlar.map((a) => (
              <Card
                key={a.key}
                size="small"
                extra={<Button size="small" type="text" danger icon={<DeleteOutlined />} onClick={() => remove(a.name)} />}
              >
                <MarkaModelAlanlari onek={["cihaz_gruplari", a.name]} birim={birim} />
                <Row gutter={12}>
                  <Col xs={12} sm={8}>
                    <Form.Item
                      name={[a.name, "adet"]}
                      label="Adet"
                      rules={[{ required: true, message: "Adet girin" }]}
                    >
                      <InputNumber min={1} max={200} precision={0} style={{ width: "100%" }} />
                    </Form.Item>
                  </Col>
                </Row>
                <GrupOnizleme grup={gruplar?.[a.name]} />
              </Card>
            ))}
            <Button type="dashed" icon={<PlusOutlined />} onClick={() => add({ adet: 1 })}>
              Marka/model ile cihaz ekle
            </Button>
            {toplam > 0 && <Typography.Text type="secondary">Toplam {toplam} cihaz açılacak; serileri kapanışta girilecek.</Typography.Text>}
          </Space>
        )}
      </Form.List>
    </Form.Item>
  );
}

function GrupOnizleme({ grup }: { grup?: CihazGrubu }) {
  const adet = grup?.adet ?? 0;
  if (!adet || !grup?.marka || !grup?.model) return null;
  const gosterilen = Math.min(adet, 5);
  return (
    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
      {Array.from({ length: gosterilen }, (_, i) => `Cihaz ${i + 1} · ${grup.marka} ${grup.model} · seri girilmedi`).join(" | ")}
      {adet > gosterilen ? ` … (+${adet - gosterilen})` : ""}
    </Typography.Text>
  );
}

/** Formdaki grupları gövdeye çevirir (marka, model ve adedi dolu olanlar). */
export function cihazGruplariGovdesi(gruplar?: CihazGrubu[]): { marka: string; model: string; adet: number }[] {
  return (gruplar ?? [])
    .filter((g) => g?.marka?.trim() && g?.model?.trim() && (g.adet ?? 0) > 0)
    .map((g) => ({ marka: g.marka!.trim(), model: g.model!.trim(), adet: g.adet! }));
}

/** Serisi girilmemiş cihazlara toplu seri girişi (barkod okuyucuyla satır satır). */
export function SeriGirisPenceresi({
  isId,
  cihazlar,
  onKapat,
  onBitti,
}: {
  isId: number;
  cihazlar: IsSerisi[];
  onKapat: () => void;
  onBitti: () => void;
}) {
  const { message } = App.useApp();
  const [degerler, setDegerler] = useState<Record<number, string>>({});
  const [bekliyor, setBekliyor] = useState(false);
  const girdiler = useRef<(InputRef | null)[]>([]);

  const kaydet = async () => {
    const dolu = cihazlar.filter((c) => degerler[c.id]?.trim());
    if (!dolu.length) {
      onKapat();
      return;
    }
    const tekrar = new Set<string>();
    for (const c of dolu) {
      const k = degerler[c.id].trim().toLocaleUpperCase("tr");
      if (tekrar.has(k)) {
        message.error(`'${degerler[c.id].trim()}' iki kez girildi`);
        return;
      }
      tekrar.add(k);
    }
    setBekliyor(true);
    let yazilan = 0;
    try {
      for (const c of dolu) {
        await teknikServisApi.cihazNotuKaydet(isId, c.id, { seri_no: degerler[c.id].trim() });
        yazilan += 1;
      }
      message.success(`${yazilan} cihazın serisi kaydedildi`);
      onBitti();
    } catch (e) {
      message.error(`${yazilan} seri kaydedildi; sonraki satırda hata: ${(e as Error).message}`);
      if (yazilan) onBitti();
    } finally {
      setBekliyor(false);
    }
  };

  return (
    <Modal
      open
      title={`Seri numaralarını gir (${cihazlar.length} cihaz)`}
      onCancel={onKapat}
      onOk={() => void kaydet()}
      okText="Kaydet"
      cancelText="Vazgeç"
      confirmLoading={bekliyor}
      destroyOnHidden
      width={620}
    >
      <Typography.Paragraph type="secondary">
        Barkodu okutun ya da yazıp Enter'a basın; imleç bir sonraki cihaza geçer. Boş bırakılan cihaz sonra girilebilir.
      </Typography.Paragraph>
      <Space orientation="vertical" style={{ width: "100%" }} size={6}>
        {cihazlar.map((c, i) => (
          <Row key={c.id} gutter={8} align="middle">
            <Col span={10}>
              <Typography.Text>
                Cihaz {i + 1}
                {c.marka || c.model ? ` · ${[c.marka, c.model].filter(Boolean).join(" ")}` : ""}
              </Typography.Text>
            </Col>
            <Col span={14}>
              <Input
                ref={(el) => {
                  girdiler.current[i] = el;
                }}
                autoFocus={i === 0}
                maxLength={200}
                placeholder="Seri numarası"
                value={degerler[c.id]}
                onChange={(e) => setDegerler((d) => ({ ...d, [c.id]: e.target.value }))}
                onPressEnter={(e) => {
                  e.preventDefault();
                  girdiler.current[i + 1]?.focus();
                }}
              />
            </Col>
          </Row>
        ))}
      </Space>
    </Modal>
  );
}
