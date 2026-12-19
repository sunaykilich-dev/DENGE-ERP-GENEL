import { useQuery } from "@tanstack/react-query";
import {
  Button,
  Card,
  Col,
  Drawer,
  Empty,
  Input,
  Row,
  Segmented,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import dayjs from "dayjs";
import { useMemo, useState } from "react";

import { api } from "../api/client";
import Statistic from "../components/Statistic";

/**
 * Bir montaj noktasının bütün işleri — "bu noktaya hangi araçta ne
 * yaptırdık, hangisi ödendi". Döküm yalnız ödenecek kalemleri taşıdığı için
 * burada ödenmeyecek ve karar bekleyen kalemler de görünür; her kalemin
 * hangi dökümde olduğu yanında yazar.
 */

interface DokumBagi {
  id: number;
  donem: string;
  durum: string;
}

interface Kalem {
  id: number;
  eylem: string;
  rol: string | null;
  is_tipi: string;
  urun: string | null;
  imei: string | null;
  seri_no: string | null;
  odeme: string;
  neden: string | null;
  tutar: string;
  dokum: DokumBagi | null;
}

interface Is {
  id: number;
  wo_no: string;
  tip: string;
  durum: string;
  tarih: string | null;
  donem: string;
  plaka: string | null;
  sase: string | null;
  musteri: string | null;
  km: number | null;
  yol_tutari: string;
  notlar: string | null;
  kalemler: Kalem[];
}

interface Yanit {
  partner_id: number;
  unvan: string;
  donemler: string[];
  ozet: {
    is_emri: number;
    plaka: number;
    kalem: number;
    odenecek_kalem: number;
    odenmeyecek_kalem: number;
    karar_bekleyen: number;
    tutar: string;
    yol_tutari: string;
    genel_toplam: string;
  };
  dokumler: {
    id: number;
    donem: string;
    durum: string;
    brut: number;
    net: number;
  }[];
  isler: Is[];
}

/** Düz tablo satırı: bir kalem + ait olduğu iş emri. */
interface KalemSatiri extends Kalem {
  is: Is;
}

interface PlakaGrubu {
  plaka: string;
  musteri: string | null;
  isler: Is[];
  kalem: number;
  tutar: number;
  son: string | null;
}

export const TIP_ADI: Record<string, string> = {
  ATS_MONTAJ: "ATS montajı",
  OBD_ATS_MONTAJ: "OBD'li ATS montajı",
  DASHCAM_MONTAJ: "Dashcam montajı",
  HARICI_KAMERA_MONTAJ: "Harici kamera montajı",
  SOKUM: "Söküm",
  SOK_TAK: "Sök-tak",
  DEGISIM: "Değişim",
  ARIZA: "Arıza",
  KESIF: "Keşif",
};

const tl = (v: string | number | null | undefined) =>
  v == null
    ? "—"
    : `${Number(v).toLocaleString("tr-TR", { minimumFractionDigits: 2 })} ₺`;

const tarih = (v: string | null) => (v ? dayjs(v).format("DD.MM.YYYY") : "—");

const PLAKASIZ = "(plaka yok)";

const ODEME: Record<string, { ad: string; renk: string }> = {
  ODENECEK: { ad: "Ödenecek", renk: "green" },
  ODENMEYECEK: { ad: "Ödenmeyecek", renk: "default" },
  KARAR_BEKLIYOR: { ad: "Karar bekliyor", renk: "orange" },
};

const NEDEN: Record<string, string> = {
  KENDI_SATISI: "kendi satışı",
  MUSTERIDEN_TAHSIL: "müşteriden tahsil",
  GARANTI_KAPSAMI: "garanti kapsamı",
  HATALI_MONTAJ: "hatalı montaj",
  DIGER: "diğer",
};

const DURUM_RENGI: Record<string, string> = {
  TASLAK: "default",
  ONAY_BEKLIYOR: "gold",
  ONAYLANDI: "blue",
  ITIRAZDA: "red",
  ODEME_BEKLIYOR: "cyan",
  ODENDI: "green",
};

// Kod değerlerinin ekrandaki adları. Listede olmayan değer (ileride
// eklenen bir durum) alt çizgisiz küçük harfle yazılır.
const AD: Record<string, string> = {
  TASLAK: "taslak",
  ONAY_BEKLIYOR: "onay bekliyor",
  ONAYLANDI: "onaylandı",
  ITIRAZDA: "itirazda",
  ODEME_BEKLIYOR: "ödeme bekliyor",
  ODENDI: "ödendi",
  MONTAJ: "montaj",
  SOKUM: "söküm",
  SOK_TAK: "sök-tak",
  DEGISIM: "değişim",
  ARIZA: "arıza",
  KESIF: "keşif",
  BAKIM: "bakım",
  TAKILDI: "takıldı",
  SOKULDU: "söküldü",
  DEGISTIRILDI: "değiştirildi",
  KONTROL: "kontrol",
};

const yazi = (v: string) =>
  AD[v] ?? v.replaceAll("_", " ").toLocaleLowerCase("tr-TR");

function kalemTutari(k: Kalem) {
  return k.odeme === "ODENECEK" ? Number(k.tutar) : 0;
}

export default function MontajNoktasiIsleri({
  partnerId,
  onClose,
  onDokumAc,
  baslangicDonemi,
  zIndex,
}: {
  partnerId: number | null;
  onClose: () => void;
  /** Panelden açılınca o dönemle başlasın. */
  baslangicDonemi?: string;
  zIndex?: number;
  /** Verilirse döküm etiketleri tıklanınca o döküm açılır. */
  onDokumAc?: (id: number) => void;
}) {
  const [donem, setDonem] = useState<string | undefined>(baslangicDonemi);
  const [ara, setAra] = useState("");
  const [odeme, setOdeme] = useState<string>("HEPSI");
  // Çekmece her açılışta temiz ve çağıranın dönemiyle başlasın.
  const [acilan, setAcilan] = useState<number | null>(null);
  if (partnerId !== acilan) {
    setAcilan(partnerId);
    setDonem(baslangicDonemi);
    setAra("");
    setOdeme("HEPSI");
  }

  const sorgu = useQuery({
    queryKey: ["hakedis-nokta", partnerId, donem],
    queryFn: () =>
      api.get<Yanit>(
        `/api/hakedis/montaj-noktasi/${partnerId}${donem ? `?donem=${donem}` : ""}`,
      ),
    enabled: partnerId != null,
  });
  const y = sorgu.data;

  // Arama plaka, şase, IMEI, seri no, iş emri no ve müşteride; ödeme
  // filtresi kalem bazında. Bir iş emrinin hiçbir kalemi kalmazsa iş de düşer.
  const isler = useMemo(() => {
    const q = ara.trim().toLocaleUpperCase("tr-TR").replaceAll(" ", "");
    return (y?.isler ?? [])
      .map((i) => {
        const isEslesir =
          !q ||
          [i.plaka, i.sase, i.wo_no, i.musteri].some((v) =>
            (v ?? "")
              .toLocaleUpperCase("tr-TR")
              .replaceAll(" ", "")
              .includes(q),
          );
        const kalemler = i.kalemler.filter(
          (k) =>
            (odeme === "HEPSI" || k.odeme === odeme) &&
            (isEslesir ||
              [k.imei, k.seri_no].some((v) => (v ?? "").includes(q))),
        );
        return { ...i, kalemler };
      })
      .filter((i) => i.kalemler.length > 0);
  }, [y, ara, odeme]);

  const disaAktar = (tur: "pdf" | "excel") => {
    const q = new URLSearchParams();
    if (donem) q.set("donem", donem);
    if (odeme !== "HEPSI") q.set("odeme", odeme);
    if (ara.trim()) q.set("ara", ara.trim());
    const qs = q.toString();
    return `/api/hakedis/montaj-noktasi/${partnerId}/${tur}${qs ? `?${qs}` : ""}`;
  };

  const plakalar = useMemo(() => {
    const gruplar = new Map<string, PlakaGrubu>();
    for (const i of isler) {
      const anahtar = i.plaka ?? PLAKASIZ;
      const g = gruplar.get(anahtar) ?? {
        plaka: anahtar,
        musteri: i.musteri,
        isler: [],
        kalem: 0,
        tutar: 0,
        son: null,
      };
      g.isler.push(i);
      g.kalem += i.kalemler.length;
      g.tutar += i.kalemler.reduce((t, k) => t + kalemTutari(k), 0);
      if (i.tarih && (!g.son || i.tarih > g.son)) g.son = i.tarih;
      g.musteri ??= i.musteri;
      gruplar.set(anahtar, g);
    }
    return [...gruplar.values()].sort((a, b) =>
      (b.son ?? "").localeCompare(a.son ?? ""),
    );
  }, [isler]);

  const duzListe: KalemSatiri[] = useMemo(
    () => isler.flatMap((i) => i.kalemler.map((k) => ({ ...k, is: i }))),
    [isler],
  );

  const dokumEtiketi = (d: DokumBagi | null, odemeDurumu: string) => {
    if (!d)
      return odemeDurumu === "ODENECEK" ? (
        <Tooltip title="Henüz hiçbir dökümde değil — Dökümler sekmesinden oluşturulur">
          <Tag color="orange">dökümde değil</Tag>
        </Tooltip>
      ) : (
        <Typography.Text type="secondary">—</Typography.Text>
      );
    return (
      <Tag
        color={DURUM_RENGI[d.durum]}
        style={onDokumAc ? { cursor: "pointer" } : undefined}
        onClick={onDokumAc ? () => onDokumAc(d.id) : undefined}
      >
        <span className="mono">{d.donem}</span> · {yazi(d.durum)}
      </Tag>
    );
  };

  const odemeEtiketi = (k: Kalem) => (
    <Space size={2} wrap>
      <Tag color={ODEME[k.odeme]?.renk}>{ODEME[k.odeme]?.ad ?? k.odeme}</Tag>
      {k.neden && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {NEDEN[k.neden] ?? k.neden}
        </Typography.Text>
      )}
    </Space>
  );

  const cihazKimligi = (k: Kalem) =>
    k.imei || k.seri_no ? (
      <span className="mono">{k.imei ?? k.seri_no}</span>
    ) : (
      <Typography.Text type="secondary">—</Typography.Text>
    );

  // Bir plakanın içindeki ziyaretler ve her ziyaretin kalemleri.
  const plakaDetayi = (g: PlakaGrubu) => (
    <Space orientation="vertical" size={12} style={{ width: "100%" }}>
      {g.isler.map((i) => (
        <div key={i.id}>
          <Space size={8} wrap style={{ marginBottom: 6 }}>
            <strong>{tarih(i.tarih)}</strong>
            <span className="mono">{i.wo_no}</span>
            <Tag>{yazi(i.tip)}</Tag>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              dönem <span className="mono">{i.donem}</span>
              {i.km != null && ` · ${i.km.toLocaleString("tr-TR")} km`}
              {Number(i.yol_tutari) > 0 && ` · yol ${tl(i.yol_tutari)}`}
            </Typography.Text>
          </Space>
          <Table<Kalem>
            rowKey="id"
            size="small"
            pagination={false}
            dataSource={i.kalemler}
            columns={[
              {
                title: "İşlem",
                width: 170,
                render: (_, k) => (
                  <Space orientation="vertical" size={0}>
                    <span>{TIP_ADI[k.is_tipi] ?? yazi(k.is_tipi)}</span>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {yazi(k.eylem)}
                    </Typography.Text>
                  </Space>
                ),
              },
              { title: "Ürün", dataIndex: "urun", render: (v) => v ?? "—" },
              {
                title: "IMEI / seri no",
                width: 160,
                render: (_, k) => cihazKimligi(k),
              },
              { title: "Ödeme", width: 150, render: (_, k) => odemeEtiketi(k) },
              {
                title: "Tutar",
                width: 100,
                className: "tutar",
                render: (_, k) =>
                  k.odeme === "ODENECEK" ? (
                    tl(k.tutar)
                  ) : (
                    <Typography.Text type="secondary" delete>
                      {tl(k.tutar)}
                    </Typography.Text>
                  ),
              },
              {
                title: "Döküm",
                width: 140,
                render: (_, k) => dokumEtiketi(k.dokum, k.odeme),
              },
            ]}
          />
          {i.notlar && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              Not: {i.notlar}
            </Typography.Text>
          )}
        </div>
      ))}
    </Space>
  );

  return (
    <Drawer
      title={y ? y.unvan : "Montaj noktası"}
      open={partnerId != null}
      size={1000}
      zIndex={zIndex}
      onClose={onClose}
      loading={sorgu.isLoading}
      extra={
        <Space>
          {/* Dışa aktarılan, ekranda görülenle aynı: dönem, arama, ödeme. */}
          <Button href={disaAktar("pdf")} target="_blank" disabled={!y}>
            PDF
          </Button>
          <Button href={disaAktar("excel")} disabled={!y}>
            Excel
          </Button>
          <Select
            style={{ width: 150 }}
            value={donem ?? ""}
            onChange={(v) => setDonem(v || undefined)}
            options={[
              { value: "", label: "Tüm dönemler" },
              ...(y?.donemler ?? []).map((d) => ({ value: d, label: d })),
            ]}
          />
        </Space>
      }
    >
      {y && (
        <Space orientation="vertical" size={16} style={{ width: "100%" }}>
          <Row gutter={[12, 12]}>
            {(
              [
                ["İş emri", y.ozet.is_emri],
                ["Plaka", y.ozet.plaka],
                ["Kalem", y.ozet.kalem],
              ] as const
            ).map(([ad, v]) => (
              <Col key={ad} xs={8} md={4}>
                <Card size="small">
                  <Statistic
                    title={ad}
                    value={v}
                    valueStyle={{ fontSize: 18 }}
                  />
                </Card>
              </Col>
            ))}
            <Col xs={24} md={12}>
              <Card size="small">
                <Statistic
                  title={
                    Number(y.ozet.yol_tutari) > 0
                      ? `Ödenecek (${tl(y.ozet.tutar)} iş + ${tl(y.ozet.yol_tutari)} yol)`
                      : "Ödenecek"
                  }
                  value={y.ozet.genel_toplam}
                  formatter={(v) => tl(Number(v))}
                  valueStyle={{ fontSize: 18 }}
                />
              </Card>
            </Col>
          </Row>

          {(y.ozet.karar_bekleyen > 0 || y.ozet.odenmeyecek_kalem > 0) && (
            <Typography.Text type="secondary">
              {y.ozet.odenecek_kalem} kalem ödenecek
              {y.ozet.odenmeyecek_kalem > 0 &&
                `, ${y.ozet.odenmeyecek_kalem} ödenmeyecek`}
              {y.ozet.karar_bekleyen > 0 && (
                <>
                  ,{" "}
                  <Typography.Text type="warning">
                    {y.ozet.karar_bekleyen} karar bekliyor
                  </Typography.Text>
                </>
              )}
              .
            </Typography.Text>
          )}

          {y.dokumler.length > 0 && (
            <Space size={[4, 8]} wrap>
              <Typography.Text type="secondary">Dökümler:</Typography.Text>
              {y.dokumler.map((d) => (
                <Tag
                  key={d.id}
                  color={DURUM_RENGI[d.durum]}
                  style={onDokumAc ? { cursor: "pointer" } : undefined}
                  onClick={onDokumAc ? () => onDokumAc(d.id) : undefined}
                >
                  <span className="mono">{d.donem}</span> · {yazi(d.durum)} ·{" "}
                  {tl(d.net)}
                </Tag>
              ))}
            </Space>
          )}

          <Space wrap>
            <Input.Search
              allowClear
              placeholder="Plaka, şase, IMEI, iş emri no, müşteri"
              style={{ width: 320 }}
              value={ara}
              onChange={(e) => setAra(e.target.value)}
            />
            <Segmented
              value={odeme}
              onChange={(v) => setOdeme(String(v))}
              options={[
                { value: "HEPSI", label: "Hepsi" },
                { value: "ODENECEK", label: "Ödenecek" },
                { value: "ODENMEYECEK", label: "Ödenmeyecek" },
                { value: "KARAR_BEKLIYOR", label: "Karar bekliyor" },
              ]}
            />
          </Space>

          {isler.length === 0 ? (
            <Empty description="Bu filtreyle iş yok" />
          ) : (
            <Tabs
              items={[
                {
                  key: "plaka",
                  label: `Plakaya göre (${plakalar.length})`,
                  children: (
                    <Table<PlakaGrubu>
                      rowKey="plaka"
                      size="small"
                      dataSource={plakalar}
                      pagination={{ pageSize: 25, showSizeChanger: false }}
                      expandable={{
                        expandedRowRender: plakaDetayi,
                        expandRowByClick: true,
                      }}
                      columns={[
                        {
                          title: "Plaka",
                          dataIndex: "plaka",
                          width: 130,
                          render: (v: string) =>
                            v === PLAKASIZ ? (
                              <Typography.Text type="secondary">
                                {v}
                              </Typography.Text>
                            ) : (
                              <strong className="mono">{v}</strong>
                            ),
                        },
                        {
                          title: "Müşteri",
                          dataIndex: "musteri",
                          render: (v) => v ?? "—",
                        },
                        {
                          title: "Yapılan işlem",
                          render: (_, g) => {
                            const sayac = new Map<string, number>();
                            for (const i of g.isler)
                              for (const k of i.kalemler)
                                sayac.set(
                                  k.is_tipi,
                                  (sayac.get(k.is_tipi) ?? 0) + 1,
                                );
                            return (
                              <Space size={[4, 4]} wrap>
                                {[...sayac].map(([t, n]) => (
                                  <Tag key={t}>
                                    {TIP_ADI[t] ?? yazi(t)}
                                    {n > 1 && ` ×${n}`}
                                  </Tag>
                                ))}
                              </Space>
                            );
                          },
                        },
                        {
                          title: "Ziyaret",
                          width: 70,
                          className: "mono",
                          render: (_, g) => g.isler.length,
                        },
                        {
                          title: "Son işlem",
                          width: 100,
                          render: (_, g) => tarih(g.son),
                        },
                        {
                          title: "Ödenecek",
                          dataIndex: "tutar",
                          width: 110,
                          className: "tutar",
                          render: (v: number) => tl(v),
                        },
                      ]}
                    />
                  ),
                },
                {
                  key: "liste",
                  label: `Tüm işlemler (${duzListe.length})`,
                  children: (
                    <Table<KalemSatiri>
                      rowKey="id"
                      size="small"
                      dataSource={duzListe}
                      pagination={{ pageSize: 50, showSizeChanger: false }}
                      columns={[
                        {
                          title: "Tarih",
                          width: 95,
                          render: (_, k) => tarih(k.is.tarih),
                        },
                        {
                          title: "Plaka",
                          width: 110,
                          render: (_, k) => (
                            <span className="mono">{k.is.plaka ?? "—"}</span>
                          ),
                        },
                        {
                          title: "İş emri",
                          width: 140,
                          render: (_, k) => (
                            <span className="mono">{k.is.wo_no}</span>
                          ),
                        },
                        {
                          title: "İşlem",
                          render: (_, k) =>
                            TIP_ADI[k.is_tipi] ?? yazi(k.is_tipi),
                        },
                        {
                          title: "Ürün",
                          dataIndex: "urun",
                          render: (v) => v ?? "—",
                        },
                        {
                          title: "IMEI / seri no",
                          width: 150,
                          render: (_, k) => cihazKimligi(k),
                        },
                        {
                          title: "Ödeme",
                          width: 140,
                          render: (_, k) => odemeEtiketi(k),
                        },
                        {
                          title: "Tutar",
                          width: 100,
                          className: "tutar",
                          render: (_, k) =>
                            k.odeme === "ODENECEK" ? tl(k.tutar) : "—",
                        },
                        {
                          title: "Döküm",
                          width: 130,
                          render: (_, k) => dokumEtiketi(k.dokum, k.odeme),
                        },
                      ]}
                    />
                  ),
                },
              ]}
            />
          )}
        </Space>
      )}
    </Drawer>
  );
}
