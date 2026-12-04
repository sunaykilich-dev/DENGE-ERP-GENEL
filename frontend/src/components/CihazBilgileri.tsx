/**
 * Servis işinde cihaz başına bilgi (2026-11-24 sahip kararı).
 *
 * - "Müşteri şikâyeti" ve "Notlar" YALNIZ personel içindir (müşteri belgesine
 *   basılmaz) — alanlar "Yalnız personel" etiketiyle ayrılır.
 * - "Cihaz durumu" (seçim + açıklama) ve "Onarım bilgisi" onarım fişinde
 *   müşteriye gider.
 *
 * `CihazBilgisiAlanlari`: açılış formunda bir Form.List gibi kullanılır
 * (alan adı `["cihaz_bilgileri", anahtar, ...]`). `CihazlarBolumu`: iş
 * detayında cihaz listesi + düzenleme penceresi.
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, App, Button, Card, Col, Form, Input, Modal, Row, Select, Space, Tag, Typography } from "antd";
import { useEffect, useState } from "react";

import {
  CIHAZ_DURUMLARI,
  teknikServisApi,
  type CihazBilgisi,
  type IsSerisi,
} from "../api/teknikServis";
import { AksesuarSecici, aksesuarTemizle } from "./AksesuarSecici";
import BakimFormuPenceresi from "./BakimFormuPenceresi";
import { SeriGirisPenceresi } from "./CihazGruplari";
import { CihazTipiAlani, MarkaModelAlanlari } from "./MarkaModelSecici";

type KodAd = { kod: string; ad: string };

/** "Batarya × 1, Şarj yuvası × 2, Bel çantası × 1" (personel ekranı). */
function aksesuarMetni(liste: CihazBilgisi["aksesuarlar"], turler: KodAd[]): string | null {
  if (!liste?.length) return null;
  const ad = new Map(turler.map((t) => [t.kod, t.ad]));
  return liste
    .map((a) => `${a.kind === "DIGER" ? a.description : (ad.get(a.kind) ?? a.kind)} × ${a.qty}`)
    .join(", ");
}

const YALNIZ_PERSONEL = (
  <Tag color="default" style={{ marginLeft: 6, fontWeight: 400 }}>
    Yalnız personel
  </Tag>
);
const MUSTERIYE = (
  <Tag color="blue" style={{ marginLeft: 6, fontWeight: 400 }}>
    Onarım fişinde
  </Tag>
);

/** Birimin aksesuar kutucukları (2026-12-03: Güvenlik işinde telsiz aksesuarı yok). */
export function birimAksesuarlari(
  veri: { aksesuar_turleri?: KodAd[]; birim_aksesuarlari?: Record<string, string[]> } | undefined,
  birim?: string,
): KodAd[] {
  const hepsi = veri?.aksesuar_turleri ?? [];
  const izinli = birim ? veri?.birim_aksesuarlari?.[birim] : undefined;
  return izinli ? hepsi.filter((t) => izinli.includes(t.kod)) : hepsi;
}

/** Bir cihazın dört alanı; `onek` form içindeki yol (ör. ["cihaz_bilgileri", "SN1"]). */
export function CihazBilgisiAlanlari({
  onek,
  aksesuarTurleri,
  birim,
}: {
  onek: (string | number)[];
  /** Marka/model listesini işin birimine göre daraltır (2026-11-30). */
  birim?: string;
  /** Verilirse cihazla gelen aksesuar kutucukları da gösterilir (2026-11-25). */
  aksesuarTurleri?: KodAd[];
}) {
  return (
    <>
      <CihazTipiAlani onek={onek} birim={birim} />
      <MarkaModelAlanlari onek={onek} birim={birim} />
      <Row gutter={12}>
        <Col xs={24} sm={10}>
          <Form.Item name={[...onek, "cihaz_durumu"]} label={<>Cihaz durumu{MUSTERIYE}</>}>
            <Select
              allowClear
              placeholder="Seçin"
              options={CIHAZ_DURUMLARI.map((d) => ({ value: d.kod, label: d.ad }))}
            />
          </Form.Item>
        </Col>
        <Col xs={24} sm={14}>
          <Form.Item name={[...onek, "cihaz_durumu_aciklama"]} label="Durum açıklaması">
            <Input maxLength={500} placeholder="Ör. Kasada çizik, adaptörü yok" />
          </Form.Item>
        </Col>
      </Row>
      <Form.Item name={[...onek, "musteri_sikayeti"]} label={<>Müşteri şikâyeti{YALNIZ_PERSONEL}</>}>
        <Input.TextArea rows={2} maxLength={4000} />
      </Form.Item>
      <Form.Item name={[...onek, "notlar"]} label={<>Notlar{YALNIZ_PERSONEL}</>}>
        <Input.TextArea rows={2} maxLength={4000} />
      </Form.Item>
      <Form.Item name={[...onek, "onarim_bilgisi"]} label={<>Onarım bilgisi{MUSTERIYE}</>}>
        <Input.TextArea rows={2} maxLength={4000} placeholder="Yapılan onarım (sonradan da girilebilir)" />
      </Form.Item>
      {aksesuarTurleri && aksesuarTurleri.length > 0 && (
        <Form.Item name={[...onek, "aksesuarlar"]} label={<>Aksesuarlar{MUSTERIYE}</>}>
          <AksesuarSecici turler={aksesuarTurleri} />
        </Form.Item>
      )}
    </>
  );
}

function Satir({ etiket, deger }: { etiket: string; deger?: string | null }) {
  if (!deger) return null;
  return (
    <div>
      <Typography.Text type="secondary">{etiket}: </Typography.Text>
      <span style={{ whiteSpace: "pre-wrap" }}>{deger}</span>
    </div>
  );
}

/** İş detayında cihazlar: her cihazın bilgisi + düzenleme (iş kapanana kadar). */
export function CihazlarBolumu({
  isId,
  seriler,
  duzenlenebilir,
  onKaydedildi,
  birim,
  tur,
}: {
  isId: number;
  birim?: string;
  /** PB ve atölye işinde seri buradan değişmez (ekipman / atölye kabulü). */
  tur?: string;
  seriler: IsSerisi[];
  duzenlenebilir: boolean;
  onKaydedildi: () => void;
}) {
  const { message } = App.useApp();
  const [secili, setSecili] = useState<IsSerisi | null>(null);
  const [seriGirisi, setSeriGirisi] = useState(false);
  const [formCihazi, setFormCihazi] = useState<IsSerisi | null>(null);
  const [form] = Form.useForm<{ c: CihazBilgisi & { seri_no?: string } }>();
  const seriDuzenlenir = tur !== "PB" && tur !== "ATOLYE";
  const seriBekleyen = seriler.filter((s) => !s.seri_no);
  // 2026-12-03: Güvenlik bakımında cihaz başına Servis Bakım Formu.
  const formBekleyen = seriler.filter((s) => s.bakim_formu && !s.bakim_formu_tamam);
  const formVerileri = useQuery({
    queryKey: ["servis-form-verileri"],
    queryFn: teknikServisApi.formVerileri,
    staleTime: 5 * 60_000,
  });
  const turler = birimAksesuarlari(formVerileri.data, birim);

  useEffect(() => {
    if (secili) {
      form.setFieldsValue({
        c: {
          cihaz_durumu: secili.cihaz_durumu ?? undefined,
          cihaz_durumu_aciklama: secili.cihaz_durumu_aciklama ?? undefined,
          musteri_sikayeti: secili.musteri_sikayeti ?? undefined,
          notlar: secili.notlar ?? undefined,
          onarim_bilgisi: secili.onarim_bilgisi ?? undefined,
          aksesuarlar: (secili.aksesuarlar ?? []).map((a) => ({ ...a })),
          marka: secili.marka ?? undefined,
          model: secili.model ?? undefined,
          cihaz_tipi: secili.cihaz_tipi ?? undefined,
          seri_no: secili.seri_no ?? undefined,
        },
      });
    }
  }, [secili, form]);

  const kaydet = useMutation({
    mutationFn: (g: CihazBilgisi & { seri_no?: string }) => teknikServisApi.cihazNotuKaydet(isId, secili!.id, g),
    onSuccess: () => {
      message.success("Cihaz bilgisi kaydedildi");
      setSecili(null);
      onKaydedildi();
    },
    onError: (e: Error) => void message.error(e.message),
  });

  if (!seriler.length) return null;
  return (
    <>
      <Space orientation="vertical" style={{ width: "100%" }} size={8}>
        {seriBekleyen.length > 0 && (
          <Alert
            type="warning"
            showIcon
            message={`${seriBekleyen.length} cihazın seri numarası girilmedi; seriler girilmeden iş tamamlanamaz.`}
            action={
              duzenlenebilir &&
              seriDuzenlenir && (
                <Button size="small" type="primary" onClick={() => setSeriGirisi(true)}>
                  Serileri gir
                </Button>
              )
            }
          />
        )}
        {formBekleyen.length > 0 && (
          <Alert
            type="warning"
            showIcon
            message={`${formBekleyen.length} cihazın bakım formu doldurulmadı; formlar doldurulmadan iş tamamlanamaz.`}
            action={
              duzenlenebilir &&
              formVerileri.data?.bakim_formu && (
                <Button size="small" type="primary" onClick={() => setFormCihazi(formBekleyen[0])}>
                  Formu doldur
                </Button>
              )
            }
          />
        )}
        {seriler.map((s, i) => (
          <Card
            key={s.id}
            size="small"
            title={
              <Space size={6}>
                <span>Cihaz {i + 1}</span>
                {s.seri_no ? (
                  <Typography.Text className="mono">{s.seri_no}</Typography.Text>
                ) : (
                  <Tag color="orange">Seri girilmedi</Tag>
                )}
                {s.cihaz_durumu_adi && <Tag>{s.cihaz_durumu_adi}</Tag>}
                {s.bakim_formu && (
                  <Tag color={s.bakim_formu_tamam ? "green" : "orange"}>
                    {s.bakim_formu_tamam ? "Bakım formu dolu" : "Bakım formu bekliyor"}
                  </Tag>
                )}
              </Space>
            }
            extra={
              duzenlenebilir && (
                <Space size={4}>
                  {s.bakim_formu && formVerileri.data?.bakim_formu && (
                    <Button size="small" type={s.bakim_formu_tamam ? "default" : "primary"} onClick={() => setFormCihazi(s)}>
                      Bakım formu
                    </Button>
                  )}
                  <Button size="small" onClick={() => setSecili(s)}>
                    Düzenle
                  </Button>
                </Space>
              )
            }
          >
            <Satir etiket="Cihaz tipi" deger={s.cihaz_tipi} />
            <Satir etiket="Marka / model" deger={[s.marka, s.model].filter(Boolean).join(" ") || null} />
            <Satir etiket="Durum açıklaması" deger={s.cihaz_durumu_aciklama} />
            <Satir etiket="Müşteri şikâyeti" deger={s.musteri_sikayeti} />
            <Satir etiket="Notlar" deger={s.notlar} />
            <Satir etiket="Onarım bilgisi" deger={s.onarim_bilgisi} />
            <Satir etiket="Aksesuarlar" deger={aksesuarMetni(s.aksesuarlar, turler)} />
            {!s.marka &&
              !s.model &&
              !s.cihaz_tipi &&
              !s.cihaz_durumu_aciklama &&
              !s.musteri_sikayeti &&
              !s.notlar &&
              !s.onarim_bilgisi &&
              !s.aksesuarlar?.length && (
              <Typography.Text type="secondary">Bilgi girilmedi.</Typography.Text>
            )}
          </Card>
        ))}
      </Space>
      <Modal
        title={secili ? `Cihaz bilgisi — ${secili.seri_no ?? "seri girilmedi"}` : ""}
        open={!!secili}
        onCancel={() => setSecili(null)}
        onOk={() => form.submit()}
        okText="Kaydet"
        cancelText="Vazgeç"
        confirmLoading={kaydet.isPending}
        destroyOnHidden
        width={620}
      >
        <Form
          form={form}
          layout="vertical"
          onFinish={(v) => {
            // Boşaltılan alan da gönderilir (null) ki silinebilsin.
            const c = v.c ?? {};
            kaydet.mutate({
              cihaz_durumu: c.cihaz_durumu ?? null,
              cihaz_durumu_aciklama: c.cihaz_durumu_aciklama ?? null,
              musteri_sikayeti: c.musteri_sikayeti ?? null,
              notlar: c.notlar ?? null,
              onarim_bilgisi: c.onarim_bilgisi ?? null,
              aksesuarlar: aksesuarTemizle(c.aksesuarlar ?? []),
              marka: c.marka ?? null,
              model: c.model ?? null,
              cihaz_tipi: c.cihaz_tipi ?? null,
              // Seri yalnız değiştiyse gönderilir (2026-12-03: sonradan girilir/düzeltilir).
              ...(seriDuzenlenir && c.seri_no?.trim() && c.seri_no.trim() !== (secili?.seri_no ?? "")
                ? { seri_no: c.seri_no.trim() }
                : {}),
            });
          }}
        >
          <Form.Item
            name={["c", "seri_no"]}
            label="Seri no"
            extra={
              seriDuzenlenir
                ? "Gerçek seri gelince buradan girin ya da düzeltin; cihazın diğer bilgileri korunur."
                : "Bu işte seri ekipman kaydından / atölye kabulünden gelir."
            }
            rules={secili?.seri_no ? [{ required: true, whitespace: true, message: "Seri boş bırakılamaz" }] : []}
          >
            <Input maxLength={200} disabled={!seriDuzenlenir} placeholder="Seri numarası (barkod okutulabilir)" />
          </Form.Item>
          <CihazBilgisiAlanlari onek={["c"]} aksesuarTurleri={turler} birim={birim} />
        </Form>
      </Modal>
      {formCihazi && formVerileri.data?.bakim_formu && (
        <BakimFormuPenceresi
          isId={isId}
          cihaz={formCihazi}
          sozluk={formVerileri.data.bakim_formu}
          ayniModelSayisi={
            seriler.filter(
              (x) => x.id !== formCihazi.id && x.marka === formCihazi.marka && x.model === formCihazi.model,
            ).length
          }
          onKapat={() => setFormCihazi(null)}
          onBitti={() => {
            setFormCihazi(null);
            onKaydedildi();
          }}
        />
      )}
      {seriGirisi && (
        <SeriGirisPenceresi
          isId={isId}
          cihazlar={seriBekleyen}
          onKapat={() => setSeriGirisi(false)}
          onBitti={() => {
            setSeriGirisi(false);
            onKaydedildi();
          }}
        />
      )}
    </>
  );
}
