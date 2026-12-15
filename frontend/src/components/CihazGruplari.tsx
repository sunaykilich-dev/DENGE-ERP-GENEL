/**
 * Seri numarası sonra girilecek toplu cihazlar (2026-12-03 sahip kararı).
 * 2026-12-15: Haberleşme'de seri açılışta cihaz satırında girilebilir (Güvenlik
 * normal işteki gibi); boş bırakılan cihazın serisi kapanışta istenir.
 *
 * - `CihazGruplariAlani`: açılış formunda cihaz türü + marka/model + adet (+ Güvenlik
 *   Bakım işinde bakım formu türü). Adet yazılınca aşağıda o kadar cihaz kartı
 *   açılır; her kart bir cihazdır (not girilebilir). Seriler kapanışta girilir.
 *   Değerler `cihaz_gruplari.<anahtar>` altında tutulur (Form.List değil:
 *   marka/model alanları tam yol kullanır, liste içinde bozuluyordu).
 * - `SeriGirisPenceresi`: serisi girilmemiş cihazlara toplu seri girişi.
 */
import { BarcodeOutlined, DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import {
  App,
  AutoComplete,
  Button,
  Card,
  Col,
  Form,
  Input,
  type InputRef,
  InputNumber,
  Modal,
  Row,
  Select,
  Space,
  Typography,
} from "antd";
import { useEffect, useRef, useState } from "react";

import { teknikServisApi, type IsSerisi } from "../api/teknikServis";
import { KameraDugmesi } from "./barkod/KameraOkuyucu";
import { useOkuyucuAlgilama, type OkumaKaynagi } from "./barkod/okuyucuAlgilama";
import { CihazTipiAlani, MarkaModelAlanlari } from "./MarkaModelSecici";

export const BAKIM_SABLONLARI = [
  { value: "KAPI_DEDEKTORU", label: "Kapı tipi metal dedektör" },
  { value: "XRAY", label: "X-Ray cihazı" },
];

export interface CihazGrubu {
  cihaz_turu?: string;
  /** 2026-12-04: listede görünen cihaz tipi (Güvenlik'te türün adı). */
  cihaz_tipi?: string;
  marka?: string;
  model?: string;
  adet?: number;
  sablon?: string;
  cihazlar?: { notlar?: string; seri_no?: string; seri_kaynak?: OkumaKaynagi }[];
}

const XRAY_IPUCLARI = ["X-RAY", "XRAY", "X RAY", "RAPISCAN", "HEIMANN", "SMITHS", "NUCTECH", "ASTROPHYSICS"];
/** X-Ray tünel ölçülü model numaraları (POWERGUARD 100100 PLUS, 5030, 6040 …). */
const XRAY_MODEL_OLCULERI = ["5030", "6040", "6550", "8065", "10080", "100100", "150180"];

/** Bakım formu türü tahmini (sunucu `sablon_tahmin` ile aynı kural). */
export function sablonTahmin(marka?: string | null, model?: string | null): string {
  const m = `${marka ?? ""} ${model ?? ""}`.toLocaleUpperCase("tr");
  const rakamlar = m.match(/\d+/g) ?? [];
  return XRAY_IPUCLARI.some((i) => m.includes(i)) || rakamlar.some((r) => XRAY_MODEL_OLCULERI.includes(r))
    ? "XRAY"
    : "KAPI_DEDEKTORU";
}

const AZAMI_ADET = 200;

/** Açılış formu bölümü (2026-12-04 sahip isteği: Bakım Açılışı ekranındaki gibi
 * tek satırda cihaz türü + marka + model + adet; Güvenlik'te tür ve marka/model
 * bakım kataloğundan gelir, diğer birimlerde marka/model listesinden).
 * `bakimFormlu`: Güvenlik Bakım işi (form türü sorulur). */
/** Cihaz satırındaki seri kutusu (2026-12-04): el okuyucu/kamera = OKUTMA,
 * elle yazılan = ELLE; kaynak `seri_kaynak` alanına yazılır. Enter sonraki
 * satırın seri kutusuna geçer. */
function SatirSeriKutusu({
  value,
  onChange,
  onKaynak,
}: {
  value?: string;
  onChange?: (v?: string) => void;
  onKaynak: (k: OkumaKaynagi) => void;
}) {
  const { olaylar, kaynak } = useOkuyucuAlgilama();
  return (
    <Space.Compact style={{ width: "100%" }}>
      <Input
        data-satir-seri
        prefix={<BarcodeOutlined />}
        maxLength={200}
        placeholder="Seri (okutun ya da yazın; boşsa kapanışta)"
        value={value}
        {...olaylar}
        onChange={(e) => {
          onChange?.(e.target.value || undefined);
          onKaynak("ELLE");
        }}
        onPressEnter={(e) => {
          e.preventDefault();
          onKaynak(kaynak(e.currentTarget.value, e.timeStamp));
          const tum = [...document.querySelectorAll<HTMLInputElement>("input[data-satir-seri]")];
          tum[tum.indexOf(e.currentTarget) + 1]?.focus();
        }}
        allowClear
        autoComplete="off"
      />
      <KameraDugmesi
        onOkundu={(m) => {
          onChange?.(m.trim());
          onKaynak("OKUTMA");
        }}
      />
    </Space.Compact>
  );
}

export function CihazGruplariAlani({
  birim,
  bakimFormlu,
  satirdaSeri: satirdaSeriProp = false,
}: {
  birim?: string;
  bakimFormlu: boolean;
  /** Güvenlik normal iş: seri üstteki okutma kutusu yerine cihaz satırında. */
  satirdaSeri?: boolean;
}) {
  const form = Form.useFormInstance();
  // Haberleşme: üstteki okutma kutusu durur, ayrıca satırda da seri girilir.
  const satirdaSeri = satirdaSeriProp || (birim === "HABERLESME" && !bakimFormlu);
  const [anahtarlar, setAnahtarlar] = useState<string[]>([]);
  const sayac = useRef(0);
  const degerler: Record<string, CihazGrubu> | undefined = Form.useWatch("cihaz_gruplari", form);
  const toplam = anahtarlar.reduce(
    (t, k) =>
      t + (degerler?.[k]?.marka?.trim() && degerler?.[k]?.model?.trim() ? Math.min(degerler[k].adet ?? 0, AZAMI_ADET) : 0),
    0,
  );
  const guvenlik = birim === "GUVENLIK";
  const katalog = useQuery({
    queryKey: ["toplu-bakim-katalog"],
    queryFn: teknikServisApi.topluBakimKatalogu,
    enabled: guvenlik,
    staleTime: 5 * 60_000,
  });
  const turler = katalog.data?.turler ?? [];
  const ara = (i: string, o?: { value?: string }) =>
    (o?.value ?? "").toLocaleUpperCase("tr").includes(i.toLocaleUpperCase("tr"));

  const ekle = () => {
    sayac.current += 1;
    const k = `g${sayac.current}`;
    form.setFieldValue(["cihaz_gruplari", k], { adet: 1 });
    setAnahtarlar((a) => [...a, k]);
  };
  const sil = (k: string) => {
    const tum = { ...form.getFieldValue("cihaz_gruplari") };
    delete tum[k];
    form.setFieldValue("cihaz_gruplari", tum);
    setAnahtarlar((a) => a.filter((x) => x !== k));
  };
  // Satırda seri varken (üstte okutma kutusu yok) ilk cihaz grubu hazır açılır.
  // 2026-12-04: birim seçilince (her birimde) ilk cihaz grubu Bakım Açılışı'ndaki
  // gibi hazır açılır; boş bırakılan grup zorunlu değildir, gönderilmez.
  useEffect(() => {
    if (birim && !anahtarlar.length) ekle();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [birim]);

  return (
    <Form.Item
      label={bakimFormlu ? "Bakımı yapılacak cihazlar" : satirdaSeri ? "Cihazlar" : "Seri numarası sonra girilecek cihazlar"}
      extra={
        bakimFormlu
          ? "Marka ve modeli seçip adedi yazın; HER CİHAZ İÇİN AYRI İŞ EMRİ açılır ve her birinde Servis Bakım Formu doldurulur. X-Ray'de seri kapanışta zorunlu, kapı dedektöründe değil."
          : satirdaSeri
            ? "Cihaz türü, marka, model ve adedi girin; her cihazın satırında seriyi okutun ya da yazın. Seri boş bırakılırsa kapanışta girilir — seri girilmeden iş kapatılamaz."
            : "Cihaz türü, marka, model ve adedi girin; seçili cari altında o kadar cihaz kartı açılır. Seriler kapanışta girilir — seri girilmeden iş kapatılamaz."
      }
    >
      <Space orientation="vertical" style={{ width: "100%" }} size={8}>
        {anahtarlar.map((k) => {
          const g = degerler?.[k];
          const adet = Math.min(g?.adet ?? 0, AZAMI_ADET);
          // Doldurulmaya başlanan grup zorunlu; dokunulmamış hazır grup değil.
          const dolu = !!(
            g?.cihaz_turu ||
            g?.cihaz_tipi?.trim() ||
            g?.marka?.trim() ||
            g?.model?.trim() ||
            g?.cihazlar?.some((c) => c?.seri_no?.trim() || c?.notlar?.trim())
          );
          const tur = turler.find((t) => t.kod === g?.cihaz_turu);
          const modeller = (katalog.data?.modeller ?? []).filter((m) => !g?.cihaz_turu || m.tur === g.cihaz_turu);
          const markalar = [...new Set(modeller.map((m) => m.marka))];
          return (
            <Card
              key={k}
              size="small"
              title={[tur?.ad ?? g?.cihaz_tipi, g?.marka, g?.model].filter(Boolean).join(" · ") || "Cihaz grubu"}
              extra={<Button size="small" type="text" danger icon={<DeleteOutlined />} onClick={() => sil(k)} />}
            >
              {guvenlik ? (
                <Row gutter={12}>
                  <Col xs={24} sm={6}>
                    <Form.Item name={["cihaz_gruplari", k, "cihaz_turu"]} label="Cihaz türü" rules={[{ required: dolu, message: "Tür seçin" }]}>
                      <Select
                        placeholder="Seçin"
                        loading={katalog.isLoading}
                        options={turler.map((t) => ({ value: t.kod, label: t.ad }))}
                        onChange={(kod?: string) => {
                          // Listede görünen cihaz tipi türün adıdır ("Diğer" boş kalır).
                          const ad = turler.find((t) => t.kod === kod)?.ad;
                          form.setFieldValue(["cihaz_gruplari", k, "cihaz_tipi"], kod && kod !== "DIGER" ? ad : undefined);
                          form.setFieldValue(["cihaz_gruplari", k, "marka"], undefined);
                          form.setFieldValue(["cihaz_gruplari", k, "model"], undefined);
                        }}
                      />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={6}>
                    <Form.Item name={["cihaz_gruplari", k, "marka"]} label="Marka" rules={[{ required: dolu, whitespace: true, message: "Marka girin" }]}>
                      <AutoComplete options={markalar.map((m) => ({ value: m }))} filterOption={ara} placeholder="Seçin ya da yazın" />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={8}>
                    <Form.Item name={["cihaz_gruplari", k, "model"]} label="Model" rules={[{ required: dolu, whitespace: true, message: "Model girin" }]}>
                      <AutoComplete
                        options={modeller.filter((m) => !g?.marka || m.marka === g.marka).map((m) => ({ value: m.model }))}
                        filterOption={ara}
                        placeholder="Seçin ya da yazın"
                      />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={4}>
                    <Form.Item name={["cihaz_gruplari", k, "adet"]} label="Adet" rules={[{ required: dolu, message: "Adet" }]}>
                      <InputNumber min={1} max={AZAMI_ADET} precision={0} style={{ width: "100%" }} />
                    </Form.Item>
                  </Col>
                </Row>
              ) : (
                <Row gutter={12}>
                  <Col xs={24} sm={6}>
                    <CihazTipiAlani onek={["cihaz_gruplari", k]} birim={birim} />
                  </Col>
                  <Col xs={24} sm={14}>
                    <MarkaModelAlanlari onek={["cihaz_gruplari", k]} birim={birim} zorunlu={dolu} />
                  </Col>
                  <Col xs={24} sm={4}>
                    <Form.Item name={["cihaz_gruplari", k, "adet"]} label="Adet" rules={[{ required: dolu, message: "Adet" }]}>
                      <InputNumber min={1} max={AZAMI_ADET} precision={0} style={{ width: "100%" }} />
                    </Form.Item>
                  </Col>
                </Row>
              )}
              {bakimFormlu && (
                <Row gutter={12}>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name={["cihaz_gruplari", k, "sablon"]}
                      label="Bakım formu"
                      extra="Kapanışta bu cihazlar için açılacak Servis Bakım Formu."
                    >
                      <Select
                        allowClear
                        placeholder={`Otomatik: ${BAKIM_SABLONLARI.find((s) => s.value === sablonTahmin(g?.marka, g?.model))?.label}`}
                        options={BAKIM_SABLONLARI}
                      />
                    </Form.Item>
                  </Col>
                </Row>
              )}
              {adet > 0 &&
                Array.from({ length: adet }, (_, i) => (
                  <Row key={i} gutter={8} align="middle" style={{ marginBottom: 4 }}>
                    <Col xs={24} sm={6}>
                      <Typography.Text>
                        Cihaz {i + 1}
                        {!satirdaSeri && <Typography.Text type="secondary"> · seri kapanışta</Typography.Text>}
                      </Typography.Text>
                    </Col>
                    {satirdaSeri && (
                      <Col xs={24} sm={9}>
                        <Form.Item name={["cihaz_gruplari", k, "cihazlar", i, "seri_no"]} style={{ marginBottom: 0 }}>
                          <SatirSeriKutusu
                            onKaynak={(kaynak) => form.setFieldValue(["cihaz_gruplari", k, "cihazlar", i, "seri_kaynak"], kaynak)}
                          />
                        </Form.Item>
                      </Col>
                    )}
                    <Col xs={24} sm={satirdaSeri ? 9 : 18}>
                      <Form.Item name={["cihaz_gruplari", k, "cihazlar", i, "notlar"]} style={{ marginBottom: 0 }}>
                        <Input maxLength={4000} placeholder="Cihaz notu (yer, kat, kapı vb. — isteğe bağlı)" />
                      </Form.Item>
                    </Col>
                  </Row>
                ))}
            </Card>
          );
        })}
        <Button type="dashed" icon={<PlusOutlined />} onClick={ekle}>
          Marka/model ile cihaz ekle
        </Button>
        {toplam > 0 && (
          <Typography.Text type="secondary">
            Bu cari altında toplam {toplam} cihaz açılacak{satirdaSeri ? "" : "; serileri kapanışta girilecek"}.
          </Typography.Text>
        )}
      </Space>
    </Form.Item>
  );
}

export interface SerisizCihaz {
  marka: string;
  model: string;
  cihaz_tipi?: string;
  bakim_sablonu?: string;
  notlar?: string;
}

export interface SeriliCihaz {
  seri_no: string;
  kaynak: OkumaKaynagi;
  marka: string;
  model: string;
  cihaz_tipi?: string;
  notlar?: string;
}

/** Satırda serisi girilmiş cihazlar (Güvenlik normal iş, 2026-12-04). */
export function seriliCihazlar(gruplar?: Record<string, CihazGrubu>): SeriliCihaz[] {
  const sonuc: SeriliCihaz[] = [];
  for (const g of Object.values(gruplar ?? {})) {
    const marka = g?.marka?.trim();
    const model = g?.model?.trim();
    const adet = Math.min(g?.adet ?? 0, AZAMI_ADET);
    if (!marka || !model) continue;
    for (let i = 0; i < adet; i++) {
      const c = g.cihazlar?.[i];
      const seri = c?.seri_no?.trim();
      if (!seri) continue;
      const notlar = c?.notlar?.trim();
      const cihaz_tipi = g.cihaz_tipi?.trim();
      sonuc.push({
        seri_no: seri,
        kaynak: c?.seri_kaynak ?? "ELLE",
        marka,
        model,
        ...(cihaz_tipi ? { cihaz_tipi } : {}),
        ...(notlar ? { notlar } : {}),
      });
    }
  }
  return sonuc;
}

/** Formdaki grupları cihaz cihaz gövdeye çevirir (marka, model ve adedi dolu,
 * satırda serisi girilmemiş olanlar). */
export function serisizCihazlarGovdesi(gruplar?: Record<string, CihazGrubu>, bakimFormlu = false): SerisizCihaz[] {
  const sonuc: SerisizCihaz[] = [];
  for (const g of Object.values(gruplar ?? {})) {
    const marka = g?.marka?.trim();
    const model = g?.model?.trim();
    const adet = Math.min(g?.adet ?? 0, AZAMI_ADET);
    if (!marka || !model || adet < 1) continue;
    for (let i = 0; i < adet; i++) {
      if (g.cihazlar?.[i]?.seri_no?.trim()) continue;
      const notlar = g.cihazlar?.[i]?.notlar?.trim();
      const cihaz_tipi = g.cihaz_tipi?.trim();
      sonuc.push({
        marka,
        model,
        ...(cihaz_tipi ? { cihaz_tipi } : {}),
        ...(bakimFormlu ? { bakim_sablonu: g.sablon ?? sablonTahmin(marka, model) } : {}),
        ...(notlar ? { notlar } : {}),
      });
    }
  }
  return sonuc;
}

/** Toplu bakım ucu için gruplar (her cihaz ayrı iş emri olur; not sırası = cihaz sırası). */
export function topluBakimGruplari(gruplar?: Record<string, CihazGrubu>) {
  return Object.values(gruplar ?? {})
    .filter((g) => g?.marka?.trim() && g?.model?.trim() && (g.adet ?? 0) > 0)
    .map((g) => {
      const adet = Math.min(g.adet ?? 0, AZAMI_ADET);
      return {
        marka: g.marka!.trim(),
        model: g.model!.trim(),
        adet,
        bakim_sablonu: g.sablon ?? sablonTahmin(g.marka, g.model),
        notlar: Array.from({ length: adet }, (_, i) => g.cihazlar?.[i]?.notlar?.trim() || null),
      };
    });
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
