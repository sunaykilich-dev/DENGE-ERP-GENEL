/**
 * Kiralık Envanter — cihazlar, depo bakiyeleri, toplu hareketler, katalog
 * (TS-111, TS-115, TS-118, TS-121, TS-122; TS-102 kiralama tarafı).
 *
 * - Envanter yalnız `hareket_yaz()` üzerinden değişir: giriş, transfer, kontrol,
 *   bulundu, hurda uçları hareket yazar; düzenleme formu durum/depo/ürün/birim
 *   göndermez (sunucu 400). Hareket defteri ekleme-yalnızdır.
 * - Depo seçicileri yalnız `kiralama_deposu=true` depoları listeler.
 * - Dönüş kontrolünde UYGUN dışındaki sonuçta açıklama zorunludur; arızalı seri
 *   cihaz için atölye kaydı açılabilir (atölye kabulü D2-B'ye bağlıdır).
 * - Toplu giriş: önizleme hiçbir şey yazmaz; onay aynı dosyanın sha256'sıyla
 *   gönderilir, dosya değiştiyse sunucu 409 döner.
 * - `?uzun=1` uzun süredir kontrolde bekleyenleri açar (uyarı bağlantısı).
 * - TS-195: "Depo sayımı" (onaysız fark hiçbir şeyi değiştirmez) ve
 *   "Raporlar" (`servis_rapor.gor`) sekmeleri.
 */
import { DownOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Col,
  Descriptions,
  Drawer,
  Dropdown,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Radio,
  Row,
  Select,
  Space,
  Switch,
  Table,
  Tabs,
  Tag,
  Typography,
  Upload,
} from "antd";
import dayjs from "dayjs";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { api } from "../api/client";
import {
  CIKIS_KAYNAK_DURUMLARI,
  CIKIS_NEDEN_ADLARI,
  type CihazSatiri,
  type EnvanterSinifi,
  type EnvanterSuzgeci,
  GIRIS_DURUMLARI,
  HAREKET_ADLARI,
  type CihazKarti,
  type HareketOut,
  HURDA_KAYNAK_DURUMLARI,
  type KatalogOut,
  KIRALIK_DURUM_ADLARI,
  KIRALIK_DURUM_RENKLERI,
  kiralamaApi,
  KONTROL_KAYNAK_DURUMLARI,
  KONTROL_SONUC_ADLARI,
  type TopluOnizleme,
  type BakiyeSatiri,
} from "../api/kiralama";
import { useKiralamaBirimleri } from "../components/kiralamaBirimleri";
import { BIRIM_ETIKETLERI } from "../api/personel";
import { useAuth } from "../auth/AuthContext";
import KarekodEtiketiDugmesi from "../components/KarekodEtiketi";
import KiralamaRaporlari from "../components/KiralamaRaporlari";
import KiralikSayim from "../components/KiralikSayim";
import Statistic from "../components/Statistic";

const SAYFA_BOYU = 50;
/**
 * Envanter işlemlerinin TEK adı: başlıktaki "Diğer işlemler" menüsü (seri
 * takipsiz ürün, adetle) ile tablo seçim çubuğu (seçili seri takipli cihazlar)
 * aynı pencereyi açar; iki yerde farklı adla görünmesi aynı işi iki ayrı iş
 * gibi gösteriyordu (UI/UX denetimi T9).
 */
const ISLEM_ADLARI = {
  toplu: "Excel'den toplu giriş",
  transfer: "Ürün transferi",
  kontrol: "Dönüş kontrolü",
  bulundu: "Bulundu",
  hurda: "Hurdaya ayır",
  cikis: "Envanterden çıkar (satış / yedek parça)",
  birlestir: "Depoları birleştir",
} as const;
const zaman = (d?: string | null) => (d ? dayjs(d).format("DD.MM.YYYY HH:mm") : "—");
const hataMesaji = (e: unknown) => (e as Error).message;

export function DurumEtiketi({ durum }: { durum: string | null | undefined }) {
  if (!durum) return <>—</>;
  return <Tag color={KIRALIK_DURUM_RENKLERI[durum]}>{KIRALIK_DURUM_ADLARI[durum] ?? durum}</Tag>;
}

function suzgecOku(p: URLSearchParams): EnvanterSuzgeci {
  return {
    q: p.get("q") ?? undefined,
    durum: p.get("durum") ?? undefined,
    depo_id: p.get("depo_id") ? Number(p.get("depo_id")) : undefined,
    product_id: p.get("product_id") ? Number(p.get("product_id")) : undefined,
    birim: p.get("birim") ?? undefined,
    uzun: p.get("uzun") === "1" || p.get("uzun") === "true" ? true : undefined,
  };
}

function suzgecYaz(s: EnvanterSuzgeci, sekme?: string | null): URLSearchParams {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(s)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    p.set(k, v === true ? "1" : String(v));
  }
  if (sekme) p.set("sekme", sekme);
  return p;
}

/** Kiralık Envanter yalnız kiralık (teknik servis) depolarını; Kiralama Depo
 * sekmesi ikinci el depolarını kullanır (2026-12-04). */
function useDepolar(sinif: EnvanterSinifi = "KIRALIK") {
  return useQuery({ queryKey: ["kiralama-depolar", sinif], queryFn: () => kiralamaApi.depolar(sinif) });
}

function useKatalog() {
  return useQuery({ queryKey: ["kiralama-katalog-tum"], queryFn: () => kiralamaApi.katalog(undefined, true) });
}

export default function KiralikEnvanterPage() {
  const { yetkili } = useAuth();
  const qc = useQueryClient();
  const [arama, setArama] = useSearchParams();
  const sekme = arama.get("sekme") ?? "cihaz";
  const envanterci = yetkili("kiralama.envanter");

  const tazele = () => {
    for (const k of ["kiralik", "kiralik-bakiye", "kiralik-toplu-hareket", "kiralik-kart", "kiralama-katalog-tum", "kiralik-hazir"])
      void qc.invalidateQueries({ queryKey: [k] });
  };

  const bakiyeler = useQuery({ queryKey: ["kiralik-bakiye", "KIRALIK"], queryFn: () => kiralamaApi.bakiyeler("KIRALIK") });
  // 2026-12-04: sayaçlar yalnız ana cihazı (seri takipli telsiz vb.) sayar;
  // aksesuar (toplu: batarya, klips, şarj yuvası…) adetleri dahil değildir.
  const sayac = useMemo(() => {
    const t: Record<string, number> = {};
    for (const b of bakiyeler.data ?? []) if (b.seri_takipli) t[b.durum] = (t[b.durum] ?? 0) + b.adet;
    return t;
  }, [bakiyeler.data]);

  return (
    <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
      <Row gutter={[12, 12]}>
        {["HAZIR", "KONTROLDE", "HAZIR_DEGIL", "KIRADA", "ATOLYEDE", "KAYIP"].map((d) => (
          <Col key={d} xs={12} sm={8} lg={4}>
            <Card
              size="small"
              hoverable
              loading={bakiyeler.isLoading}
              onClick={() => setArama(suzgecYaz({ durum: d }, "cihaz"))}
            >
              <Statistic title={KIRALIK_DURUM_ADLARI[d]} value={sayac[d] ?? 0} />
            </Card>
          </Col>
        ))}
        <Col span={24}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Sayılar yalnız ana cihazlardır (seri takipli); aksesuar adetleri Depo bakiyeleri sekmesindedir. İkinci el
            malzeme Kiralama Depo ekranındadır.
          </Typography.Text>
        </Col>
      </Row>

      <Card title="Kiralık Envanter" extra={envanterci && <EnvanterIslemleri onBitti={tazele} />}>
        <Tabs
          activeKey={sekme}
          onChange={(s) => setArama(suzgecYaz({}, s))}
          items={[
            { key: "cihaz", label: "Seri cihazlar", children: <CihazSekmesi onDegisti={tazele} /> },
            { key: "bakiye", label: "Depo bakiyeleri", children: <BakiyeSekmesi /> },
            { key: "hareket", label: "Toplu ürün hareketleri", children: <TopluHareketSekmesi /> },
            { key: "katalog", label: "Kiralama kataloğu", children: <KatalogSekmesi onDegisti={tazele} /> },
            {
              key: "sayim",
              label: "Depo sayımı",
              children: <KiralikSayim onDegisti={tazele} />,
            },
            ...(yetkili("servis_rapor.gor")
              ? [{ key: "rapor", label: "Raporlar", children: <KiralamaRaporlari /> }]
              : []),
          ]}
        />
      </Card>
    </Space>
  );
}

// --- Seri cihazlar ------------------------------------------------------------------

function CihazSekmesi({ onDegisti }: { onDegisti: () => void }) {
  const birimSecenekleri = useKiralamaBirimleri();
  const { yetkili } = useAuth();
  const [arama, setArama] = useSearchParams();
  const suzgec = useMemo(() => suzgecOku(arama), [arama]);
  const [sayfa, setSayfa] = useState(1);
  const [aramaMetni, setAramaMetni] = useState(suzgec.q ?? "");
  const [secili, setSecili] = useState<CihazSatiri[]>([]);
  const [kartId, setKartId] = useState<number | null>(null);
  const [pencere, setPencere] = useState<null | "kontrol" | "transfer" | "hurda" | "bulundu" | "cikis">(null);
  const depolar = useDepolar();
  const katalog = useKatalog();
  const envanterci = yetkili("kiralama.envanter");
  const aktarabilir = yetkili("kiralama.gor", "servis_rapor.disaaktar");

  const degistir = (s: EnvanterSuzgeci) => {
    setArama(suzgecYaz(s, "cihaz"));
    setSayfa(1);
    setSecili([]);
  };

  const liste = useQuery({
    queryKey: ["kiralik", suzgec, sayfa],
    queryFn: () => kiralamaApi.envanter(suzgec, SAYFA_BOYU, (sayfa - 1) * SAYFA_BOYU),
  });

  const bitti = () => {
    setSecili([]);
    setPencere(null);
    onDegisti();
  };

  return (
    <Space orientation="vertical" size="small" style={{ width: "100%" }}>
      <Row gutter={[8, 8]}>
        <Col xs={24} md={7}>
          <Input.Search
            allowClear
            placeholder="Seri no, ürün…"
            value={aramaMetni}
            onChange={(e) => setAramaMetni(e.target.value)}
            onSearch={(q) => degistir({ ...suzgec, q: q.trim() || undefined })}
          />
        </Col>
        <Col xs={12} md={4}>
          <Select
            allowClear
            style={{ width: "100%" }}
            placeholder="Durum"
            value={suzgec.durum}
            onChange={(v) => degistir({ ...suzgec, durum: v })}
            options={Object.entries(KIRALIK_DURUM_ADLARI).map(([k, v]) => ({ value: k, label: v }))}
          />
        </Col>
        <Col xs={12} md={5}>
          <Select
            allowClear
            style={{ width: "100%" }}
            placeholder="Depo"
            value={suzgec.depo_id}
            onChange={(v) => degistir({ ...suzgec, depo_id: v })}
            options={(depolar.data ?? []).map((d) => ({ value: d.id, label: d.name }))}
          />
        </Col>
        <Col xs={12} md={5}>
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            style={{ width: "100%" }}
            placeholder="Ürün"
            value={suzgec.product_id}
            onChange={(v) => degistir({ ...suzgec, product_id: v })}
            options={(katalog.data ?? [])
              .filter((k) => k.seri_takipli)
              .map((k) => ({ value: k.product_id, label: `${k.urun_kodu} — ${k.urun_adi}` }))}
          />
        </Col>
        <Col xs={12} md={3}>
          <Select
            allowClear
            style={{ width: "100%" }}
            placeholder="Birim"
            value={suzgec.birim}
            onChange={(v) => degistir({ ...suzgec, birim: v })}
            options={birimSecenekleri}
          />
        </Col>
      </Row>
      <Space wrap>
        <Checkbox checked={!!suzgec.uzun} onChange={(e) => degistir({ ...suzgec, uzun: e.target.checked || undefined })}>
          Uzun süredir kontrolde
        </Checkbox>
        {aktarabilir && (
          <Button size="small" onClick={() => window.open(kiralamaApi.envanterExcelYolu(suzgec), "_blank")}>
            Excel
          </Button>
        )}
        {envanterci && secili.length > 0 && (
          <>
            <Typography.Text>{secili.length} cihaz seçili</Typography.Text>
            <Button size="small" onClick={() => setPencere("transfer")}>
              {ISLEM_ADLARI.transfer}
            </Button>
            <Button size="small" onClick={() => setPencere("kontrol")}>
              {ISLEM_ADLARI.kontrol}
            </Button>
            <Button size="small" disabled={secili.length !== 1} onClick={() => setPencere("bulundu")}>
              {ISLEM_ADLARI.bulundu}
            </Button>
            <Button size="small" danger disabled={secili.length !== 1} onClick={() => setPencere("hurda")}>
              {ISLEM_ADLARI.hurda}
            </Button>
            <Button size="small" danger onClick={() => setPencere("cikis")}>
              Envanterden çıkar
            </Button>
            <Button size="small" type="link" onClick={() => setSecili([])}>
              Seçimi kaldır
            </Button>
          </>
        )}
      </Space>
      <Table<CihazSatiri>
        rowKey="id"
        size="small"
        scroll={{ x: 900 }}
        loading={liste.isLoading}
        dataSource={liste.data?.kayitlar ?? []}
        locale={{ emptyText: <Empty description="Bu süzgeçte cihaz yok" /> }}
        rowSelection={
          envanterci
            ? {
                selectedRowKeys: secili.map((s) => s.id),
                onChange: (_, satirlar) => setSecili(satirlar.filter(Boolean)),
              }
            : undefined
        }
        pagination={{
          current: sayfa,
          pageSize: SAYFA_BOYU,
          total: liste.data?.toplam ?? 0,
          showSizeChanger: false,
          onChange: setSayfa,
          showTotal: (t) => `${t.toLocaleString("tr-TR")} cihaz`,
        }}
        onRow={(r) => ({ onClick: () => setKartId(r.id), style: { cursor: "pointer" } })}
        columns={[
          { title: "Seri no", dataIndex: "serial_no", width: 160, render: (v) => <span className="mono">{v}</span> },
          { title: "Ürün", key: "urun", ellipsis: true, render: (_, r) => `${r.urun_kodu ?? ""} ${r.urun_adi ?? ""}` },
          { title: "Birim", dataIndex: "birim", width: 120, render: (b: string) => BIRIM_ETIKETLERI[b] ?? b },
          { title: "Depo", dataIndex: "depo_adi", width: 150, render: (v) => v ?? "—" },
          {
            title: "Durum",
            key: "durum",
            width: 180,
            render: (_, r) => (
              <Space size={4} wrap>
                <DurumEtiketi durum={r.durum} />
                {r.kontrolde_gun != null && <Tag>{r.kontrolde_gun} gün</Tag>}
              </Space>
            ),
          },
          {
            title: "Kiralama",
            dataIndex: "kiralama_id",
            width: 100,
            render: (v: number | null) =>
              v ? (
                <Link to={`/kiralamalar/${v}`} onClick={(e) => e.stopPropagation()}>
                  #{v}
                </Link>
              ) : (
                "—"
              ),
          },
          { title: "Eksik", dataIndex: "eksik_notu", ellipsis: true, render: (v) => v ?? "" },
        ]}
      />

      {kartId && <CihazCekmecesi id={kartId} onKapat={() => setKartId(null)} onDegisti={onDegisti} />}
      {pencere === "kontrol" && <KontrolPenceresi cihazlar={secili} onKapat={() => setPencere(null)} onBitti={bitti} />}
      {pencere === "transfer" && <TransferPenceresi cihazlar={secili} onKapat={() => setPencere(null)} onBitti={bitti} />}
      {pencere === "hurda" && secili[0] && (
        <HurdaPenceresi cihaz={secili[0]} onKapat={() => setPencere(null)} onBitti={bitti} />
      )}
      {pencere === "bulundu" && secili[0] && (
        <BulunduPenceresi cihaz={secili[0]} onKapat={() => setPencere(null)} onBitti={bitti} />
      )}
      {pencere === "cikis" && <CikisPenceresi cihazlar={secili} onKapat={() => setPencere(null)} onBitti={bitti} />}
    </Space>
  );
}

/** Hatalı envanter girişini siler (`kiralama.sil`, 2026-12-04): gerekçe sorulur. */
function useGirisSil(onBitti: () => void) {
  const { modal, message } = App.useApp();
  return (h: HareketOut) => {
    let gerekce = "";
    modal.confirm({
      title: "Hatalı girişi sil",
      content: (
        <Space orientation="vertical" style={{ width: "100%" }}>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            Giriş ters kayıtla geri alınır; seri cihaz listeden kalkar. Ana depodan düşülen stok kendiliğinden geri
            yazılmaz.
          </Typography.Text>
          <Input.TextArea rows={2} maxLength={250} placeholder="Silme gerekçesi" onChange={(e) => (gerekce = e.target.value)} />
        </Space>
      ),
      okText: "Sil",
      okButtonProps: { danger: true },
      cancelText: "Vazgeç",
      onOk: async () => {
        if (!gerekce.trim()) {
          message.error("Silme gerekçesi zorunlu");
          throw new Error("gerekçe");
        }
        try {
          await kiralamaApi.girisSil(h.id, gerekce.trim());
          message.success("Hatalı giriş silindi");
          onBitti();
        } catch (e) {
          message.error(hataMesaji(e));
          throw e;
        }
      },
    });
  };
}

export function HareketTablosu({
  hareketler,
  loading,
  onGirisSil,
}: {
  hareketler: HareketOut[];
  loading?: boolean;
  /** Verilirse geri alınmamış GIRIS satırında "Sil" düğmesi çıkar. */
  onGirisSil?: (h: HareketOut) => void;
}) {
  const geriAlinan = new Set(hareketler.map((h) => h.reverses_id).filter(Boolean));
  return (
    <Table<HareketOut>
      size="small"
      rowKey="id"
      loading={loading}
      pagination={false}
      dataSource={hareketler}
      scroll={{ x: 800 }}
      columns={[
        { title: "Zaman", dataIndex: "at", width: 140, render: zaman },
        {
          title: "Hareket",
          dataIndex: "kind",
          width: 120,
          render: (k: string, r) => (
            <Space size={4}>
              {HAREKET_ADLARI[k] ?? k}
              {r.reverses_id && <Tag color="red">ters</Tag>}
            </Space>
          ),
        },
        { title: "Adet", dataIndex: "qty", width: 60, align: "right" },
        {
          title: "Depo",
          key: "depo",
          render: (_, r) => [r.from_depo, r.to_depo].filter(Boolean).join(" → ") || "—",
        },
        {
          title: "Durum",
          key: "durum",
          width: 220,
          render: (_, r) => (
            <Space size={2}>
              <DurumEtiketi durum={r.from_durum} />→<DurumEtiketi durum={r.to_durum} />
            </Space>
          ),
        },
        {
          title: "Kiralama",
          dataIndex: "rental_no",
          width: 110,
          render: (v: string | null, r) => (v && r.rental_id ? <Link to={`/kiralamalar/${r.rental_id}`}>{v}</Link> : "—"),
        },
        { title: "Not", dataIndex: "note", ellipsis: true, render: (v) => v ?? "" },
        ...(onGirisSil
          ? [
              {
                title: "",
                key: "sil",
                width: 60,
                render: (_: unknown, r: HareketOut) =>
                  r.kind === "GIRIS" && !r.reverses_id && !geriAlinan.has(r.id) ? (
                    <Button size="small" type="link" danger onClick={() => onGirisSil(r)}>
                      Sil
                    </Button>
                  ) : null,
              },
            ]
          : []),
      ]}
    />
  );
}

/** Yanlış modelle girilmiş cihazın ürününü düzeltir (2026-12-08, yalnız `kiralama.sil`). */
function UrunDuzeltDugmesi({ cihaz, onBitti }: { cihaz: CihazKarti; onBitti: (k: CihazKarti) => void }) {
  const { message } = App.useApp();
  const [acik, setAcik] = useState(false);
  const [form] = Form.useForm<{ product_id: number; gerekce: string }>();
  const katalog = useQuery({
    queryKey: ["kiralama-katalog", cihaz.birim, true],
    queryFn: () => kiralamaApi.katalog(cihaz.birim, true),
    enabled: acik,
  });
  const duzelt = useMutation({
    mutationFn: (v: { product_id: number; gerekce: string }) =>
      kiralamaApi.urunDuzelt(cihaz.id, { version: cihaz.version, product_id: v.product_id, gerekce: v.gerekce.trim() }),
    onSuccess: (k) => {
      message.success("Ürün düzeltildi");
      setAcik(false);
      form.resetFields();
      onBitti(k);
    },
    onError: (e) => void message.error(hataMesaji(e)),
  });
  const secenekler = (katalog.data ?? [])
    .filter((k) => k.seri_takipli && k.product_id !== cihaz.product_id)
    .map((k) => ({ value: k.product_id, label: `${k.urun_kodu ?? ""} ${k.urun_adi ?? ""}`.trim() }));
  return (
    <>
      <Button onClick={() => setAcik(true)}>Ürünü düzelt</Button>
      <Modal
        open={acik}
        title="Ürünü (modeli) düzelt"
        onCancel={() => setAcik(false)}
        onOk={() => form.submit()}
        okText="Düzelt"
        cancelText="Vazgeç"
        confirmLoading={duzelt.isPending}
        destroyOnHidden
      >
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          Şu an: {`${cihaz.urun_kodu ?? ""} ${cihaz.urun_adi ?? ""}`}. Cihaz depo ve durumu korunarak seçilen ürüne
          taşınır; geçmiş hareketler olduğu gibi kalır, düzeltme hareketlere yazılır.
        </Typography.Paragraph>
        <Form form={form} layout="vertical" onFinish={(v) => duzelt.mutate(v)}>
          <Form.Item name="product_id" label="Doğru ürün" rules={[{ required: true, message: "Ürün seçin" }]}>
            <Select showSearch optionFilterProp="label" loading={katalog.isLoading} options={secenekler} />
          </Form.Item>
          <Form.Item name="gerekce" label="Gerekçe" rules={[{ required: true, whitespace: true, max: 250 }]}>
            <Input.TextArea rows={2} maxLength={250} placeholder="Örn. model yanlış girilmiş" />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
}

export function CihazCekmecesi({ id, onKapat, onDegisti }: { id: number; onKapat: () => void; onDegisti: () => void }) {
  const { yetkili } = useAuth();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{ serial_no: string; eksik_notu?: string; notes?: string }>();
  const kart = useQuery({ queryKey: ["kiralik-kart", id], queryFn: () => kiralamaApi.cihaz(id), retry: false });
  const kaydet = useMutation({
    mutationFn: (v: { serial_no: string; eksik_notu?: string; notes?: string }) =>
      kiralamaApi.cihazGuncelle(id, {
        version: kart.data!.version,
        serial_no: v.serial_no,
        eksik_notu: v.eksik_notu?.trim() || null,
        notes: v.notes?.trim() || null,
      }),
    onSuccess: (k) => {
      message.success("Kaydedildi");
      qc.setQueryData(["kiralik-kart", id], k);
      onDegisti();
    },
    onError: (e) => void message.error(hataMesaji(e)),
  });
  const girisSil = useGirisSil(() => {
    onDegisti();
    onKapat();
  });
  const c = kart.data;
  return (
    <Drawer open onClose={onKapat} width={Math.min(900, window.innerWidth)} title={c ? `Kiralık cihaz ${c.serial_no}` : "Kiralık cihaz"}>
      {kart.isError && <Alert type="error" showIcon message={hataMesaji(kart.error)} />}
      {c && (
        <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
          <Descriptions size="small" bordered column={{ xs: 1, md: 2 }}>
            <Descriptions.Item label="Ürün">{`${c.urun_kodu ?? ""} ${c.urun_adi ?? ""}`}</Descriptions.Item>
            <Descriptions.Item label="Birim">{BIRIM_ETIKETLERI[c.birim] ?? c.birim}</Descriptions.Item>
            <Descriptions.Item label="Depo">{c.depo_adi ?? "—"}</Descriptions.Item>
            <Descriptions.Item label="Durum">
              <DurumEtiketi durum={c.durum} />
            </Descriptions.Item>
            {c.kiralama_id && (
              <Descriptions.Item label="Aktif tahsis">
                <Link to={`/kiralamalar/${c.kiralama_id}`}>Kiralama #{c.kiralama_id}</Link>
              </Descriptions.Item>
            )}
          </Descriptions>
          <Space wrap>
            {yetkili("kiralama.envanter") && <KarekodEtiketiDugmesi kiralikId={c.id} />}
            {yetkili("kiralama.sil") && c.durum !== "KIRADA" && !c.kiralama_id && (
              <UrunDuzeltDugmesi
                cihaz={c}
                onBitti={(k) => {
                  qc.setQueryData(["kiralik-kart", id], k);
                  onDegisti();
                }}
              />
            )}
          </Space>
          {yetkili("kiralama.envanter") && (
            <Card size="small" title="Bilgileri düzenle">
              <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
                Durum ve depo buradan değişmez; transfer, kontrol, hurda işlemlerini kullanın. Yanlış ürün için yönetici "Ürünü düzelt" kullanır.
              </Typography.Paragraph>
              <Form
                form={form}
                layout="vertical"
                initialValues={{ serial_no: c.serial_no, eksik_notu: c.eksik_notu ?? undefined, notes: c.notes ?? undefined }}
                onFinish={(v) => kaydet.mutate(v)}
              >
                <Row gutter={8}>
                  <Col xs={24} md={8}>
                    <Form.Item name="serial_no" label="Seri no" rules={[{ required: true, whitespace: true, max: 200 }]}>
                      <Input />
                    </Form.Item>
                  </Col>
                  <Col xs={24} md={16}>
                    <Form.Item name="eksik_notu" label="Eksik notu">
                      <Input maxLength={300} />
                    </Form.Item>
                  </Col>
                </Row>
                <Form.Item name="notes" label="Not">
                  <Input.TextArea rows={2} maxLength={4000} />
                </Form.Item>
                <Button type="primary" htmlType="submit" loading={kaydet.isPending}>
                  Kaydet
                </Button>
              </Form>
            </Card>
          )}
          <Typography.Text strong>Hareketler</Typography.Text>
          <HareketTablosu hareketler={c.hareketler} onGirisSil={yetkili("kiralama.sil") ? girisSil : undefined} />
        </Space>
      )}
    </Drawer>
  );
}

// --- Bakiyeler ve toplu hareketler ------------------------------------------------

/** Kiralık depodaki toplu ürün adedini düzeltme açık mı (2026-12-07: geçici,
 * Parametreler → `kiralama_adet_duzeltme_acik`; ikinci el depoda hep açık). */
export function useAdetDuzeltmeAcik(): boolean {
  const q = useQuery({ queryKey: ["kiralik-envanter-ayarlari"], queryFn: kiralamaApi.envanterAyarlari, staleTime: 60_000 });
  return q.data?.adet_duzeltme_acik ?? false;
}

export function AdetDuzeltPenceresi({ satir, onKapat, onBitti }: { satir: BakiyeSatiri; onKapat: () => void; onBitti: () => void }) {
  const { message } = App.useApp();
  const [form] = Form.useForm<{ yeni_adet: number; gerekce: string }>();
  const [bekliyor, setBekliyor] = useState(false);
  return (
    <Modal
      open
      title={`Adet düzelt — ${satir.urun_kodu ?? ""} ${satir.urun_adi ?? ""}`}
      onCancel={onKapat}
      onOk={() => form.submit()}
      okText="Düzelt"
      cancelText="Vazgeç"
      confirmLoading={bekliyor}
      destroyOnHidden
    >
      <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
        {satir.depo_adi} · {KIRALIK_DURUM_ADLARI[satir.durum]} · şu an {satir.adet} adet. Fark kadar düzeltme hareketi yazılır;
        neden kayda geçer.
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ yeni_adet: satir.adet }}
        onFinish={async (v) => {
          setBekliyor(true);
          try {
            const r = await kiralamaApi.adetDuzelt({
              product_id: satir.product_id,
              depo_id: satir.depo_id!,
              durum: satir.durum,
              yeni_adet: v.yeni_adet,
              gerekce: v.gerekce.trim(),
            });
            message.success(r.degisti ? "Adet düzeltildi" : "Adet aynı; değişiklik yok");
            onBitti();
          } catch (e) {
            message.error(hataMesaji(e));
          } finally {
            setBekliyor(false);
          }
        }}
      >
        <Form.Item name="yeni_adet" label="Doğru adet" rules={[{ required: true, message: "Adet girin" }]}>
          <InputNumber min={0} precision={0} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item name="gerekce" label="Neden" rules={[{ required: true, whitespace: true, message: "Neden zorunlu" }]}>
          <Input.TextArea rows={2} maxLength={250} placeholder="Ör. sayımda eksik çıktı, kutu bulundu" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

const DUZELTILEBILIR_DURUMLAR = ["HAZIR", "KONTROLDE", "HAZIR_DEGIL"];

function BakiyeSekmesi() {
  const { yetkili } = useAuth();
  const qc = useQueryClient();
  const duzeltmeAcik = useAdetDuzeltmeAcik();
  const duzeltebilir = yetkili("kiralama.envanter") && duzeltmeAcik;
  const [duzelt, setDuzelt] = useState<BakiyeSatiri | null>(null);
  const bakiyeler = useQuery({ queryKey: ["kiralik-bakiye", "KIRALIK"], queryFn: () => kiralamaApi.bakiyeler("KIRALIK") });
  const [arama, setArama] = useState("");
  const gruplar = useMemo(() => {
    // Kod ve adda arar; her kelime geçmeli, nokta/tire/boşluk yok sayılır
    // ("bc08 klips" → HYTR.KLPS.BC08.001 HYTERA BC08 KLİPS, "tc508" → TC-508).
    const sade = (s: string) => s.toLocaleLowerCase("tr").replace(/[^\p{L}\p{N}]/gu, "");
    const kelimeler = arama.split(/\s+/).map(sade).filter(Boolean);
    const g = new Map<string, NonNullable<typeof bakiyeler.data>>();
    for (const b of bakiyeler.data ?? []) {
      if (kelimeler.length) {
        const metin = sade(`${b.urun_kodu ?? ""} ${b.urun_adi ?? ""}`);
        if (!kelimeler.every((k) => metin.includes(k))) continue;
      }
      const ad = b.depo_adi ?? "Depo dışında (kirada / kayıp / atölyede)";
      g.set(ad, [...(g.get(ad) ?? []), b]);
    }
    return [...g.entries()];
  }, [bakiyeler, arama]);
  if (!bakiyeler.isLoading && !bakiyeler.data?.length) return <Empty description="Envanter boş" />;
  return (
    <Row gutter={[12, 12]}>
      <Col span={24}>
        <Input.Search
          allowClear
          placeholder="Ürün kodu ya da adıyla ara (ör. BC08, CH10L23, TC-508)"
          value={arama}
          onChange={(e) => setArama(e.target.value)}
          style={{ maxWidth: 420 }}
        />
      </Col>
      {gruplar.length === 0 && (
        <Col span={24}>
          <Empty description="Aramayla eşleşen ürün yok" />
        </Col>
      )}
      {gruplar.map(([depo, satirlar]) => (
        <Col key={depo} xs={24} lg={12}>
          <Card size="small" title={depo} extra={`${satirlar.reduce((s, r) => s + r.adet, 0)} adet`}>
            <Table
              size="small"
              rowKey={(r) => `${r.product_id}-${r.durum}-${r.seri_takipli}`}
              pagination={false}
              dataSource={satirlar}
              columns={[
                {
                  title: "Ürün",
                  key: "urun",
                  render: (_, r) => (
                    <Space size={4}>
                      <span className="mono">{r.urun_kodu}</span>
                      {r.urun_adi}
                      {!r.seri_takipli && <Tag>toplu</Tag>}
                    </Space>
                  ),
                },
                { title: "Durum", dataIndex: "durum", width: 120, render: (d: string) => <DurumEtiketi durum={d} /> },
                { title: "Adet", dataIndex: "adet", width: 70, align: "right" },
                ...(duzeltebilir
                  ? [
                      {
                        title: "",
                        key: "duzelt",
                        width: 100,
                        render: (_: unknown, r: BakiyeSatiri) =>
                          !r.seri_takipli && r.depo_id && DUZELTILEBILIR_DURUMLAR.includes(r.durum) ? (
                            <Button size="small" onClick={() => setDuzelt(r)}>
                              Adet düzelt
                            </Button>
                          ) : null,
                      },
                    ]
                  : []),
              ]}
            />
          </Card>
        </Col>
      ))}
      {duzelt && (
        <AdetDuzeltPenceresi
          satir={duzelt}
          onKapat={() => setDuzelt(null)}
          onBitti={() => {
            setDuzelt(null);
            for (const k of ["kiralik-bakiye", "kiralik-toplu-hareket"]) {
              void qc.invalidateQueries({ queryKey: [k] });
            }
          }}
        />
      )}
    </Row>
  );
}

function TopluHareketSekmesi() {
  const { yetkili } = useAuth();
  const qc = useQueryClient();
  const girisSil = useGirisSil(() => {
    for (const k of ["kiralik-toplu-hareket", "kiralik-bakiye"]) void qc.invalidateQueries({ queryKey: [k] });
  });
  const depolar = useDepolar("HEPSI");
  const katalog = useKatalog();
  const [urun, setUrun] = useState<number | undefined>();
  const [depo, setDepo] = useState<number | undefined>();
  const [sayfa, setSayfa] = useState(1);
  const liste = useQuery({
    queryKey: ["kiralik-toplu-hareket", urun, depo, sayfa],
    queryFn: () => kiralamaApi.topluHareketler(urun, depo, 100, (sayfa - 1) * 100),
  });
  return (
    <Space orientation="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          style={{ width: 280 }}
          placeholder="Ürün"
          value={urun}
          onChange={(v) => {
            setUrun(v);
            setSayfa(1);
          }}
          options={(katalog.data ?? [])
            .filter((k) => !k.seri_takipli)
            .map((k) => ({ value: k.product_id, label: `${k.urun_kodu} — ${k.urun_adi}` }))}
        />
        <Select
          allowClear
          style={{ width: 200 }}
          placeholder="Depo"
          value={depo}
          onChange={(v) => {
            setDepo(v);
            setSayfa(1);
          }}
          options={(depolar.data ?? []).map((d) => ({ value: d.id, label: d.name }))}
        />
      </Space>
      <HareketTablosu
        hareketler={liste.data?.kayitlar ?? []}
        loading={liste.isLoading}
        onGirisSil={yetkili("kiralama.sil") ? girisSil : undefined}
      />
      {(liste.data?.toplam ?? 0) > 100 && (
        <Space>
          <Button size="small" disabled={sayfa === 1} onClick={() => setSayfa(sayfa - 1)}>
            Önceki
          </Button>
          <Typography.Text>
            {sayfa} / {Math.ceil((liste.data?.toplam ?? 0) / 100)}
          </Typography.Text>
          <Button size="small" disabled={sayfa * 100 >= (liste.data?.toplam ?? 0)} onClick={() => setSayfa(sayfa + 1)}>
            Sonraki
          </Button>
        </Space>
      )}
    </Space>
  );
}

// --- Katalog (TS-118) -------------------------------------------------------------

interface UrunAday {
  id: number;
  code: string;
  name: string;
  identity_kind?: string | null;
}

function KatalogSekmesi({ onDegisti }: { onDegisti: () => void }) {
  const birimSecenekleri = useKiralamaBirimleri();
  const { yetkili } = useAuth();
  const { message } = App.useApp();
  const envanterci = yetkili("kiralama.envanter");
  const [birim, setBirim] = useState<string | undefined>();
  const [ekleAcik, setEkleAcik] = useState(false);
  const katalog = useQuery({ queryKey: ["kiralama-katalog-liste", birim], queryFn: () => kiralamaApi.katalog(birim) });
  const qc = useQueryClient();
  const guncelle = useMutation({
    mutationFn: (g: { p: KatalogOut; alanlar: { is_active?: boolean; kategori?: string | null; sira?: number } }) =>
      kiralamaApi.katalogGuncelle(g.p.id, { version: g.p.version, ...g.alanlar }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["kiralama-katalog-liste"] });
      onDegisti();
    },
    onError: (e) => void message.error(hataMesaji(e)),
  });

  return (
    <Space orientation="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Select
          allowClear
          style={{ width: 220 }}
          placeholder="Birim"
          value={birim}
          onChange={setBirim}
          options={birimSecenekleri}
        />
        {envanterci && (
          <Button type="primary" onClick={() => setEkleAcik(true)}>
            Kataloğa ürün ekle
          </Button>
        )}
      </Space>
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        IMEI'li ürünler kiralama kataloğuna alınamaz. Envanteri olan ürünün seri takibi (kimlik tipi) ürün kartında
        değiştirilemez.
      </Typography.Text>
      <Table<KatalogOut>
        size="small"
        rowKey="id"
        loading={katalog.isLoading}
        dataSource={katalog.data ?? []}
        pagination={{ pageSize: 50, showSizeChanger: false }}
        columns={[
          { title: "Kod", dataIndex: "urun_kodu", width: 140, render: (v) => <span className="mono">{v}</span> },
          { title: "Ürün", dataIndex: "urun_adi", ellipsis: true },
          { title: "Birim", dataIndex: "birim", width: 140, render: (b: string) => BIRIM_ETIKETLERI[b] ?? b },
          { title: "Takip", dataIndex: "seri_takipli", width: 90, render: (s: boolean) => (s ? <Tag color="blue">Seri</Tag> : <Tag>Toplu</Tag>) },
          { title: "Kategori", dataIndex: "kategori", width: 140, render: (v) => v ?? "—" },
          { title: "Sıra", dataIndex: "sira", width: 70, align: "right" },
          {
            title: "Aktif",
            dataIndex: "is_active",
            width: 80,
            render: (a: boolean, p) => (
              <Switch
                size="small"
                checked={a}
                disabled={!envanterci}
                loading={guncelle.isPending && guncelle.variables?.p.id === p.id}
                onChange={(v) => guncelle.mutate({ p, alanlar: { is_active: v } })}
              />
            ),
          },
        ]}
      />
      {ekleAcik && (
        <KatalogEklePenceresi
          onKapat={() => setEkleAcik(false)}
          onBitti={() => {
            setEkleAcik(false);
            void qc.invalidateQueries({ queryKey: ["kiralama-katalog-liste"] });
            onDegisti();
          }}
        />
      )}
    </Space>
  );
}

function KatalogEklePenceresi({ onKapat, onBitti }: { onKapat: () => void; onBitti: () => void }) {
  const birimSecenekleri = useKiralamaBirimleri();
  const { message } = App.useApp();
  const [form] = Form.useForm<{ product_id: number; birim: string; kategori?: string; sira?: number }>();
  const [q, setQ] = useState("");
  const urunler = useQuery({
    queryKey: ["urun-ara-kiralama", q],
    queryFn: () => api.get<UrunAday[]>(`/api/urunler?${new URLSearchParams({ q, limit: "30" })}`),
    enabled: q.trim().length >= 2,
  });
  const ekle = useMutation({
    mutationFn: (v: { product_id: number; birim: string; kategori?: string; sira?: number }) =>
      kiralamaApi.katalogEkle({ ...v, kategori: v.kategori?.trim() || null, sira: v.sira ?? 0 }),
    onSuccess: () => {
      message.success("Ürün kataloğa eklendi");
      onBitti();
    },
    onError: (e) => void message.error(hataMesaji(e)),
  });
  return (
    <Modal open title="Kiralama kataloğuna ürün ekle" onCancel={onKapat} onOk={() => form.submit()} okText="Ekle" cancelText="Vazgeç" confirmLoading={ekle.isPending} destroyOnHidden>
      <Form form={form} layout="vertical" onFinish={(v) => ekle.mutate(v)}>
        <Form.Item name="product_id" label="Ürün" rules={[{ required: true, message: "Ürün seçin" }]}>
          <Select
            showSearch
            filterOption={false}
            onSearch={setQ}
            placeholder="Ürün kodu ya da adı yazın"
            loading={urunler.isFetching}
            notFoundContent={urunler.isError ? hataMesaji(urunler.error) : q.length >= 2 ? "Eşleşen ürün yok" : null}
            options={(urunler.data ?? []).map((u) => ({
              value: u.id,
              label: `${u.code} — ${u.name}${u.identity_kind === "SERI_NO" ? " (seri)" : ""}`,
            }))}
          />
        </Form.Item>
        <Form.Item name="birim" label="Birim" rules={[{ required: true, message: "Birim seçin" }]}>
          <Select options={birimSecenekleri} />
        </Form.Item>
        <Row gutter={8}>
          <Col span={16}>
            <Form.Item name="kategori" label="Kategori">
              <Input maxLength={40} />
            </Form.Item>
          </Col>
          <Col span={8}>
            <Form.Item name="sira" label="Sıra">
              <InputNumber min={0} precision={0} style={{ width: "100%" }} />
            </Form.Item>
          </Col>
        </Row>
      </Form>
    </Modal>
  );
}

// --- İşlemler (giriş, toplu giriş, toplu transfer/kontrol/hurda) ------------------

function EnvanterIslemleri({ onBitti }: { onBitti: () => void }) {
  const { yetkili } = useAuth();
  const [pencere, setPencere] = useState<
    null | "giris" | "toplu" | "transfer" | "kontrol" | "hurda" | "bulundu" | "cikis" | "birlestir"
  >(null);
  const kapat = () => setPencere(null);
  const bitti = () => {
    setPencere(null);
    onBitti();
  };
  return (
    <Space wrap>
      <Button type="primary" onClick={() => setPencere("giris")}>
        Envanter girişi
      </Button>
      {/* Seri takipsiz (adetli) ürün işlemleri; seri takipli cihazda aynı adlar
          tablo seçim çubuğundadır. */}
      <Dropdown
        trigger={["click"]}
        menu={{
          items: [
            { key: "toplu", label: ISLEM_ADLARI.toplu },
            { type: "divider" },
            { key: "transfer", label: ISLEM_ADLARI.transfer },
            { key: "kontrol", label: ISLEM_ADLARI.kontrol },
            { key: "bulundu", label: ISLEM_ADLARI.bulundu },
            { key: "hurda", label: ISLEM_ADLARI.hurda, danger: true },
            { key: "cikis", label: ISLEM_ADLARI.cikis, danger: true },
            ...(yetkili("kiralama.sil")
              ? [{ type: "divider" as const }, { key: "birlestir", label: ISLEM_ADLARI.birlestir }]
              : []),
          ],
          onClick: ({ key }) => setPencere(key as keyof typeof ISLEM_ADLARI),
        }}
      >
        <Button>
          Diğer işlemler <DownOutlined />
        </Button>
      </Dropdown>
      {pencere === "giris" && <GirisPenceresi onKapat={kapat} onBitti={bitti} />}
      {pencere === "toplu" && <TopluGirisPenceresi onKapat={kapat} onBitti={bitti} />}
      {pencere === "transfer" && <TransferPenceresi cihazlar={[]} onKapat={kapat} onBitti={bitti} />}
      {pencere === "kontrol" && <KontrolPenceresi cihazlar={[]} onKapat={kapat} onBitti={bitti} />}
      {pencere === "hurda" && <HurdaPenceresi onKapat={kapat} onBitti={bitti} />}
      {pencere === "bulundu" && <BulunduPenceresi onKapat={kapat} onBitti={bitti} />}
      {pencere === "cikis" && <CikisPenceresi cihazlar={[]} onKapat={kapat} onBitti={bitti} />}
      {pencere === "birlestir" && <BirlestirPenceresi onKapat={kapat} onBitti={bitti} />}
    </Space>
  );
}

function useIslem(onBitti: () => void, mesaj = "Kaydedildi") {
  const { message } = App.useApp();
  return useMutation({
    mutationFn: (f: () => Promise<unknown>) => f(),
    onSuccess: () => {
      message.success(mesaj);
      onBitti();
    },
    onError: (e) => void message.error(hataMesaji(e)),
  });
}

function UrunSecici({ seri, value, onChange }: { seri?: boolean; value?: number; onChange?: (v: number) => void }) {
  const katalog = useKatalog();
  return (
    <Select
      showSearch
      optionFilterProp="label"
      value={value}
      onChange={onChange}
      placeholder="Katalogdaki ürün"
      options={(katalog.data ?? [])
        .filter((k) => seri === undefined || k.seri_takipli === seri)
        .map((k) => ({ value: k.product_id, label: `${k.urun_kodu} — ${k.urun_adi}${k.seri_takipli ? " (seri)" : ""}` }))}
    />
  );
}

function DepoSecici({
  value,
  onChange,
  sinif = "KIRALIK",
}: {
  value?: number;
  onChange?: (v: number) => void;
  sinif?: EnvanterSinifi;
}) {
  const depolar = useDepolar(sinif);
  return (
    <Select
      value={value}
      onChange={onChange}
      placeholder={sinif === "IKINCI_EL" ? "İkinci el deposu" : "Kiralama deposu"}
      options={(depolar.data ?? []).map((d) => ({ value: d.id, label: `${d.code} — ${d.name}` }))}
    />
  );
}

const ANA_DEPO_ANAHTARI = "kiralik-giris-ana-depo";

function sonAnaDepo(): number | undefined {
  try {
    const v = Number(localStorage.getItem(ANA_DEPO_ANAHTARI));
    return Number.isFinite(v) && v > 0 ? v : undefined;
  } catch {
    return undefined;
  }
}

export function GirisPenceresi({
  onKapat,
  onBitti,
  sinif = "KIRALIK",
}: {
  onKapat: () => void;
  onBitti: () => void;
  /** IKINCI_EL: Kiralama Depo ekranından ikinci el deposuna giriş. */
  sinif?: EnvanterSinifi;
}) {
  const [form] = Form.useForm<{
    product_id: number;
    depo_id: number;
    durum: string;
    seriler?: string;
    adet?: number;
    not?: string;
    ana_depo_id?: number;
  }>();
  const { message } = App.useApp();
  const katalog = useKatalog();
  // 2026-12-03: giren malzeme ana (stok) depodan düşülür; stok yoksa giriş yine yapılır.
  const anaDepolar = useQuery({ queryKey: ["kiralama-ana-depolar"], queryFn: kiralamaApi.anaDepolar });
  const urunId = Form.useWatch("product_id", form);
  const seri = katalog.data?.find((k) => k.product_id === urunId)?.seri_takipli;
  const islem = useIslem(onBitti, "Envanter girişi yapıldı");
  return (
    <Modal open title={sinif === "IKINCI_EL" ? "İkinci el girişi" : "Envanter girişi"} onCancel={onKapat} onOk={() => form.submit()} okText="Giriş yap" cancelText="Vazgeç" confirmLoading={islem.isPending} destroyOnHidden>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ durum: "HAZIR", ana_depo_id: sonAnaDepo() }}
        onFinish={(v) =>
          islem.mutate(async () => {
            try {
              if (v.ana_depo_id) localStorage.setItem(ANA_DEPO_ANAHTARI, String(v.ana_depo_id));
              else localStorage.removeItem(ANA_DEPO_ANAHTARI);
            } catch {
              /* tarayıcı deposu kapalı: yalnız hatırlatma çalışmaz */
            }
            const sonuc = await kiralamaApi.giris({
              product_id: v.product_id,
              depo_id: v.depo_id,
              durum: v.durum,
              seriler: seri
                ? (v.seriler ?? "")
                    .split(/[\n,;]+/)
                    .map((s) => s.trim())
                    .filter(Boolean)
                : null,
              adet: seri ? null : (v.adet ?? null),
              not: v.not?.trim() || undefined,
              ana_depo_id: v.ana_depo_id ?? null,
            });
            if (v.ana_depo_id && sonuc.ana_depo_dusulemeyen > 0)
              message.info(
                `Ana depodan ${sonuc.ana_depo_dusulen} adet düşüldü; ${sonuc.ana_depo_dusulemeyen} adet ana depoda yoktu, düşülmedi.`,
              );
            return sonuc;
          })
        }
      >
        <Form.Item name="product_id" label="Ürün" rules={[{ required: true, message: "Ürün seçin" }]}>
          <UrunSecici />
        </Form.Item>
        <Form.Item name="depo_id" label="Depo" rules={[{ required: true, message: "Depo seçin" }]}>
          <DepoSecici sinif={sinif} />
        </Form.Item>
        <Form.Item
          name="ana_depo_id"
          label="Ana depodan düş"
          extra="Seçilirse giren adet bu depodan düşülür; ana depoda stok yoksa giriş yine yapılır."
        >
          <Select
            allowClear
            showSearch
            optionFilterProp="label"
            placeholder="Düşülmesin"
            loading={anaDepolar.isLoading}
            options={(anaDepolar.data ?? []).map((d) => ({ value: d.id, label: `${d.code} — ${d.name}` }))}
          />
        </Form.Item>
        <Form.Item name="durum" label="Giriş durumu">
          <Radio.Group options={GIRIS_DURUMLARI.map((d) => ({ value: d, label: KIRALIK_DURUM_ADLARI[d] }))} />
        </Form.Item>
        {seri ? (
          <Form.Item name="seriler" label="Seri numaraları (her satıra bir)" rules={[{ required: true, whitespace: true }]}>
            <Input.TextArea rows={5} />
          </Form.Item>
        ) : (
          <Form.Item name="adet" label="Adet" rules={[{ required: true, message: "Adet girin" }]}>
            <InputNumber min={1} precision={0} style={{ width: "100%" }} />
          </Form.Item>
        )}
        <Form.Item
          name="not"
          label="Giriş nedeni"
          rules={[{ required: true, whitespace: true, message: "Giriş nedeni zorunlu" }]}
          extra="Ör. yeni alım (fatura no), müşteriden ikinci el alındı, sayım fazlası."
        >
          <Input maxLength={300} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function TopluGirisPenceresi({ onKapat, onBitti }: { onKapat: () => void; onBitti: () => void }) {
  const { message } = App.useApp();
  const [dosya, setDosya] = useState<File | null>(null);
  const [onizleme, setOnizleme] = useState<TopluOnizleme | null>(null);
  const [gerekce, setGerekce] = useState("");
  const onizle = useMutation({
    mutationFn: (f: File) => kiralamaApi.topluOnizleme(f),
    onSuccess: setOnizleme,
    onError: (e) => void message.error(hataMesaji(e)),
  });
  const onayla = useMutation({
    mutationFn: () => kiralamaApi.topluOnayla(dosya!, onizleme!.sha256, gerekce.trim()),
    onSuccess: (r) => {
      message.success(`${r.yazilan_satir} satır yazıldı (${r.toplam_adet} adet); ${r.atlanan_satir} satır atlandı`);
      onBitti();
    },
    onError: (e) => void message.error(hataMesaji(e)),
  });
  return (
    <Modal
      open
      width={900}
      title="Excel'den toplu envanter girişi"
      onCancel={onKapat}
      okText={onizleme ? `${onizleme.gecerli} satırı yaz` : "Önizle"}
      cancelText="Vazgeç"
      okButtonProps={{ disabled: !dosya || (!!onizleme && (onizleme.gecerli === 0 || !gerekce.trim())) }}
      confirmLoading={onizle.isPending || onayla.isPending}
      onOk={() => (onizleme ? onayla.mutate() : dosya && onizle.mutate(dosya))}
      destroyOnHidden
    >
      <Space orientation="vertical" style={{ width: "100%" }}>
        <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
          Önizleme hiçbir şey yazmaz. Onayda dosya yeniden doğrulanır; yalnız hatasız satırlar yazılır. Dosya önizlemeden
          sonra değiştiyse işlem reddedilir.{" "}
          <a href={kiralamaApi.sablonYolu()} target="_blank" rel="noreferrer">
            Şablonu indir
          </a>
        </Typography.Paragraph>
        <Upload
          accept=".xlsx,.xls,.csv"
          maxCount={1}
          beforeUpload={(f) => {
            setDosya(f);
            setOnizleme(null);
            return false;
          }}
          onRemove={() => {
            setDosya(null);
            setOnizleme(null);
          }}
        >
          <Button>Dosya seç</Button>
        </Upload>
        <Input
          maxLength={250}
          value={gerekce}
          onChange={(e) => setGerekce(e.target.value)}
          placeholder="Giriş nedeni (zorunlu; satırda not yoksa nota yazılır)"
        />
        {onizleme && (
          <>
            <Space>
              <Tag>Toplam {onizleme.toplam}</Tag>
              <Tag color="green">Geçerli {onizleme.gecerli}</Tag>
              <Tag color={onizleme.hatali ? "red" : "default"}>Hatalı {onizleme.hatali}</Tag>
            </Space>
            <Table
              size="small"
              rowKey="satir_no"
              pagination={{ pageSize: 20, showSizeChanger: false }}
              dataSource={onizleme.satirlar}
              columns={[
                { title: "Satır", dataIndex: "satir_no", width: 60 },
                { title: "Ürün", dataIndex: "urun_kodu" },
                { title: "Seri", dataIndex: "seri_no", render: (v) => v ?? "" },
                { title: "Adet", dataIndex: "adet", width: 60 },
                { title: "Depo", dataIndex: "depo_kodu" },
                { title: "Durum", dataIndex: "durum", render: (d) => <DurumEtiketi durum={d} /> },
                {
                  title: "Hatalar",
                  dataIndex: "hatalar",
                  render: (h: string[]) =>
                    h.length ? <Typography.Text type="danger">{h.join("; ")}</Typography.Text> : <Tag color="green">Tamam</Tag>,
                },
              ]}
            />
          </>
        )}
      </Space>
    </Modal>
  );
}

/** Seçili seri cihazlar ya da (seçim yoksa) toplu ürün transferi. Durum korunur. */
function TransferPenceresi({ cihazlar, onKapat, onBitti }: { cihazlar: CihazSatiri[]; onKapat: () => void; onBitti: () => void }) {
  const [form] = Form.useForm<{ hedef_depo_id: number; product_id?: number; kaynak_depo_id?: number; adet?: number; durum?: string; not?: string }>();
  const islem = useIslem(onBitti, "Transfer yapıldı");
  const seri = cihazlar.length > 0;
  return (
    <Modal open title={seri ? `Transfer (${cihazlar.length} cihaz)` : "Toplu ürün transferi"} onCancel={onKapat} onOk={() => form.submit()} okText="Transfer et" cancelText="Vazgeç" confirmLoading={islem.isPending} destroyOnHidden>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ durum: "HAZIR" }}
        onFinish={(v) =>
          islem.mutate(() =>
            kiralamaApi.transfer(
              seri
                ? { hedef_depo_id: v.hedef_depo_id, kiralik_idler: cihazlar.map((c) => c.id), not: v.not?.trim() || undefined }
                : {
                    hedef_depo_id: v.hedef_depo_id,
                    product_id: v.product_id,
                    kaynak_depo_id: v.kaynak_depo_id,
                    adet: v.adet,
                    durum: v.durum,
                    not: v.not?.trim() || undefined,
                  },
            ),
          )
        }
      >
        {!seri && (
          <>
            <Form.Item name="product_id" label="Ürün (seri takipsiz)" rules={[{ required: true }]}>
              <UrunSecici seri={false} />
            </Form.Item>
            <Form.Item name="kaynak_depo_id" label="Kaynak depo" rules={[{ required: true }]}>
              <DepoSecici />
            </Form.Item>
            <Row gutter={8}>
              <Col span={12}>
                <Form.Item name="adet" label="Adet" rules={[{ required: true }]}>
                  <InputNumber min={1} precision={0} style={{ width: "100%" }} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="durum" label="Durum">
                  <Select options={GIRIS_DURUMLARI.map((d) => ({ value: d, label: KIRALIK_DURUM_ADLARI[d] }))} />
                </Form.Item>
              </Col>
            </Row>
          </>
        )}
        <Form.Item name="hedef_depo_id" label="Hedef depo" rules={[{ required: true, message: "Hedef depo seçin" }]}>
          <DepoSecici />
        </Form.Item>
        <Form.Item name="not" label="Not">
          <Input maxLength={300} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

/** Dönüş kontrolü (TS-115): UYGUN → Hazır; EKSİK/ARIZALI → Hazır değil, açıklama zorunlu. */
/** Dönüş kontrolü; `rentalId` verilirse (kiralama kartından) satırlar o kiralamaya yazılır. */
export function KontrolPenceresi({
  cihazlar,
  rentalId,
  onKapat,
  onBitti,
}: {
  cihazlar: CihazSatiri[];
  rentalId?: number;
  onKapat: () => void;
  onBitti: () => void;
}) {
  const islem = useIslem(onBitti, "Kontrol kaydedildi");
  const seri = cihazlar.length > 0;
  const [satirlar, setSatirlar] = useState<Record<number, { sonuc: string; aciklama?: string; atolye?: boolean }>>(
    Object.fromEntries(cihazlar.map((c) => [c.id, { sonuc: "UYGUN" }])),
  );
  const [form] = Form.useForm<{ product_id: number; depo_id: number; adet: number; kaynak_durum: string; sonuc: string; aciklama?: string }>();
  const guncelle = (id: number, p: object) => setSatirlar((s) => ({ ...s, [id]: { ...s[id], ...p } }));
  const uygunsuz = cihazlar.filter((c) => !(KONTROL_KAYNAK_DURUMLARI as readonly string[]).includes(c.durum));

  const gonderSeri = () =>
    islem.mutate(() =>
      kiralamaApi.kontrol(
        cihazlar.map((c) => ({
          kiralik_id: c.id,
          sonuc: satirlar[c.id].sonuc,
          aciklama: satirlar[c.id].aciklama?.trim() || null,
          atolye_kaydi_ac: !!satirlar[c.id].atolye,
          rental_id: rentalId ?? null,
        })),
      ),
    );

  return (
    <Modal
      open
      width={seri ? 900 : 520}
      title={seri ? `Dönüş kontrolü (${cihazlar.length} cihaz)` : "Toplu ürün kontrolü"}
      onCancel={onKapat}
      onOk={() => (seri ? gonderSeri() : form.submit())}
      okText="Kaydet"
      cancelText="Vazgeç"
      okButtonProps={{ disabled: seri && uygunsuz.length > 0 }}
      confirmLoading={islem.isPending}
      destroyOnHidden
    >
      {seri ? (
        <Space orientation="vertical" style={{ width: "100%" }}>
          {uygunsuz.length > 0 && (
            <Alert
              type="warning"
              showIcon
              message={`Yalnız Kontrolde ya da Hazır değil durumundaki cihaz kontrol edilir: ${uygunsuz.map((c) => c.serial_no).join(", ")}`}
            />
          )}
          <Table<CihazSatiri>
            size="small"
            rowKey="id"
            pagination={false}
            dataSource={cihazlar}
            columns={[
              { title: "Seri", dataIndex: "serial_no", width: 150 },
              { title: "Durum", dataIndex: "durum", width: 110, render: (d: string) => <DurumEtiketi durum={d} /> },
              {
                title: "Sonuç",
                key: "sonuc",
                width: 130,
                render: (_, c) => (
                  <Select
                    style={{ width: "100%" }}
                    value={satirlar[c.id]?.sonuc}
                    onChange={(v) => guncelle(c.id, { sonuc: v, atolye: v === "ARIZALI" ? satirlar[c.id]?.atolye : false })}
                    options={Object.entries(KONTROL_SONUC_ADLARI).map(([k, v]) => ({ value: k, label: v }))}
                  />
                ),
              },
              {
                title: "Açıklama",
                key: "aciklama",
                render: (_, c) => (
                  <Input
                    maxLength={500}
                    status={satirlar[c.id]?.sonuc !== "UYGUN" && !satirlar[c.id]?.aciklama?.trim() ? "error" : undefined}
                    placeholder={satirlar[c.id]?.sonuc !== "UYGUN" ? "Zorunlu" : ""}
                    value={satirlar[c.id]?.aciklama}
                    onChange={(e) => guncelle(c.id, { aciklama: e.target.value })}
                  />
                ),
              },
              {
                title: "Atölye",
                key: "atolye",
                width: 80,
                render: (_, c) => (
                  <Checkbox
                    disabled={satirlar[c.id]?.sonuc !== "ARIZALI"}
                    checked={!!satirlar[c.id]?.atolye}
                    onChange={(e) => guncelle(c.id, { atolye: e.target.checked })}
                  />
                ),
              },
            ]}
          />
        </Space>
      ) : (
        <Form
          form={form}
          layout="vertical"
          initialValues={{ kaynak_durum: "KONTROLDE", sonuc: "UYGUN" }}
          onFinish={(v) =>
            islem.mutate(() =>
              kiralamaApi.kontrol([
                {
                  sonuc: v.sonuc,
                  product_id: v.product_id,
                  depo_id: v.depo_id,
                  adet: v.adet,
                  kaynak_durum: v.kaynak_durum,
                  aciklama: v.aciklama?.trim() || null,
                  rental_id: rentalId ?? null,
                },
              ]),
            )
          }
        >
          <Form.Item name="product_id" label="Ürün (seri takipsiz)" rules={[{ required: true }]}>
            <UrunSecici seri={false} />
          </Form.Item>
          <Form.Item name="depo_id" label="Depo" rules={[{ required: true }]}>
            <DepoSecici />
          </Form.Item>
          <Row gutter={8}>
            <Col span={8}>
              <Form.Item name="adet" label="Adet" rules={[{ required: true }]}>
                <InputNumber min={1} precision={0} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="kaynak_durum" label="Kaynak durum">
                <Select options={KONTROL_KAYNAK_DURUMLARI.map((d) => ({ value: d, label: KIRALIK_DURUM_ADLARI[d] }))} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="sonuc" label="Sonuç">
                <Select options={Object.entries(KONTROL_SONUC_ADLARI).map(([k, v]) => ({ value: k, label: v }))} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item
            name="aciklama"
            label="Açıklama"
            dependencies={["sonuc"]}
            rules={[
              ({ getFieldValue }) => ({
                validator: (_, v?: string) =>
                  getFieldValue("sonuc") === "UYGUN" || v?.trim()
                    ? Promise.resolve()
                    : Promise.reject(new Error("Uygun dışındaki sonuçta açıklama zorunlu")),
              }),
            ]}
          >
            <Input.TextArea rows={2} maxLength={500} />
          </Form.Item>
        </Form>
      )}
    </Modal>
  );
}

/** İki kiralama deposunu birleştirir (2026-12-11, yalnız `kiralama.sil`). */
function BirlestirPenceresi({ onKapat, onBitti }: { onKapat: () => void; onBitti: () => void }) {
  const [form] = Form.useForm<{ kaynak: number; hedef: number; gerekce: string }>();
  const islem = useIslem(onBitti, "Depolar birleştirildi");
  return (
    <Modal open title="Depoları birleştir" onCancel={onKapat} onOk={() => form.submit()} okText="Birleştir" cancelText="Vazgeç" confirmLoading={islem.isPending} destroyOnHidden>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
        Kaldırılacak depodaki bütün cihazlar ve adetler (Hazır, Kontrolde, Hazır değil) kalacak depoya transfer
        hareketiyle taşınır, bekleyen tahsisler de oraya geçer; kaldırılan depo pasife alınır. Geçmiş hareketler
        silinmez. Kiradaki cihazlar iadede kalacak depoya alınır.
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        onFinish={(v) => islem.mutate(() => kiralamaApi.depoBirlestir({ kaynak_depo_id: v.kaynak, hedef_depo_id: v.hedef, gerekce: v.gerekce.trim() }))}
      >
        <Form.Item name="kaynak" label="Kaldırılacak depo" rules={[{ required: true }]}>
          <DepoSecici sinif="HEPSI" />
        </Form.Item>
        <Form.Item
          name="hedef"
          label="Kalacak depo"
          dependencies={["kaynak"]}
          rules={[
            { required: true },
            ({ getFieldValue }) => ({
              validator: (_, v) => (v && v === getFieldValue("kaynak") ? Promise.reject(new Error("İki farklı depo seçin")) : Promise.resolve()),
            }),
          ]}
        >
          <DepoSecici sinif="HEPSI" />
        </Form.Item>
        <Form.Item name="gerekce" label="Gerekçe" rules={[{ required: true, whitespace: true }]}>
          <Input maxLength={300} placeholder="Ör. aynı depo iki kodla açılmış" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function HurdaPenceresi({ cihaz, onKapat, onBitti }: { cihaz?: CihazSatiri; onKapat: () => void; onBitti: () => void }) {
  const [form] = Form.useForm<{ gerekce: string; product_id?: number; depo_id?: number; kaynak_durum?: string; adet?: number }>();
  const islem = useIslem(onBitti, "Envanterden çıkarıldı");
  return (
    <Modal open title={cihaz ? `Hurdaya ayır — ${cihaz.serial_no}` : "Toplu ürün hurda çıkışı"} onCancel={onKapat} onOk={() => form.submit()} okText="Hurdaya ayır" okButtonProps={{ danger: true }} cancelText="Vazgeç" confirmLoading={islem.isPending} destroyOnHidden>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
        Kayıt silinmez; gerekçeli HURDA hareketi yazılır. Kirada ya da hazır cihaz hurdaya ayrılamaz.
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        initialValues={{ kaynak_durum: "HAZIR_DEGIL" }}
        onFinish={(v) =>
          islem.mutate(() =>
            kiralamaApi.hurda(
              cihaz
                ? { gerekce: v.gerekce.trim(), kiralik_id: cihaz.id }
                : { gerekce: v.gerekce.trim(), product_id: v.product_id, depo_id: v.depo_id, kaynak_durum: v.kaynak_durum, adet: v.adet },
            ),
          )
        }
      >
        {!cihaz && (
          <>
            <Form.Item name="product_id" label="Ürün (seri takipsiz)" rules={[{ required: true }]}>
              <UrunSecici seri={false} />
            </Form.Item>
            <Form.Item name="depo_id" label="Depo">
              <DepoSecici />
            </Form.Item>
            <Row gutter={8}>
              <Col span={12}>
                <Form.Item name="kaynak_durum" label="Kaynak durum">
                  <Select options={HURDA_KAYNAK_DURUMLARI.map((d) => ({ value: d, label: KIRALIK_DURUM_ADLARI[d] }))} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="adet" label="Adet" rules={[{ required: true }]}>
                  <InputNumber min={1} precision={0} style={{ width: "100%" }} />
                </Form.Item>
              </Col>
            </Row>
          </>
        )}
        <Form.Item name="gerekce" label="Gerekçe" rules={[{ required: true, whitespace: true, message: "Gerekçe zorunlu" }]}>
          <Input.TextArea rows={2} maxLength={300} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

/** Satılan / yedek parçaya ayrılan ürünü envanterden düşer (2026-12-04). */
export function CikisPenceresi({
  cihazlar,
  onKapat,
  onBitti,
  sinif = "KIRALIK",
}: {
  cihazlar: CihazSatiri[];
  onKapat: () => void;
  onBitti: () => void;
  sinif?: EnvanterSinifi;
}) {
  const [form] = Form.useForm<{
    neden: string;
    aciklama?: string;
    product_id?: number;
    depo_id?: number;
    kaynak_durum?: string;
    adet?: number;
  }>();
  const neden = Form.useWatch("neden", form);
  const kaynak = Form.useWatch("kaynak_durum", form);
  const islem = useIslem(onBitti, "Envanterden çıkarıldı");
  const seri = cihazlar.length > 0;
  return (
    <Modal
      open
      title={seri ? `Envanterden çıkar — ${cihazlar.length} cihaz` : "Toplu ürünü envanterden çıkar"}
      onCancel={onKapat}
      onOk={() => form.submit()}
      okText="Envanterden çıkar"
      okButtonProps={{ danger: true }}
      cancelText="Vazgeç"
      confirmLoading={islem.isPending}
      destroyOnHidden
    >
      <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
        Kayıt silinmez; cihaz "Envanterden çıktı" olur, stoktan düşer. Kirada olan ya da kiralamaya tahsisli cihaz
        çıkarılamaz.
      </Typography.Paragraph>
      {seri && (
        <Typography.Paragraph style={{ fontSize: 12 }}>
          {cihazlar.map((c) => c.serial_no).join(", ")}
        </Typography.Paragraph>
      )}
      <Form
        form={form}
        layout="vertical"
        initialValues={{ kaynak_durum: "HAZIR" }}
        onFinish={(v) =>
          islem.mutate(() =>
            kiralamaApi.cikis(
              seri
                ? { neden: v.neden, aciklama: v.aciklama?.trim() || null, kiralik_idler: cihazlar.map((c) => c.id) }
                : {
                    neden: v.neden,
                    aciklama: v.aciklama?.trim() || null,
                    product_id: v.product_id,
                    depo_id: v.depo_id ?? null,
                    kaynak_durum: v.kaynak_durum,
                    adet: v.adet,
                  },
            ),
          )
        }
      >
        <Form.Item name="neden" label="Çıkış nedeni" rules={[{ required: true, message: "Neden seçin" }]}>
          <Radio.Group
            options={Object.entries(CIKIS_NEDEN_ADLARI).map(([k, ad]) => ({ value: k, label: ad }))}
          />
        </Form.Item>
        {!seri && (
          <>
            <Form.Item name="product_id" label="Ürün (seri takipsiz)" rules={[{ required: true, message: "Ürün seçin" }]}>
              <UrunSecici seri={false} />
            </Form.Item>
            <Row gutter={8}>
              <Col span={12}>
                <Form.Item name="kaynak_durum" label="Kaynak durum">
                  <Select options={CIKIS_KAYNAK_DURUMLARI.map((d) => ({ value: d, label: KIRALIK_DURUM_ADLARI[d] }))} />
                </Form.Item>
              </Col>
              <Col span={12}>
                <Form.Item name="adet" label="Adet" rules={[{ required: true, message: "Adet girin" }]}>
                  <InputNumber min={1} precision={0} style={{ width: "100%" }} />
                </Form.Item>
              </Col>
            </Row>
            {kaynak !== "KAYIP" && kaynak !== "ATOLYEDE" && (
              <Form.Item name="depo_id" label="Depo" rules={[{ required: true, message: "Depo seçin" }]}>
                <DepoSecici sinif={sinif} />
              </Form.Item>
            )}
          </>
        )}
        <Form.Item
          name="aciklama"
          label="Açıklama"
          rules={[{ required: neden === "DIGER", whitespace: true, message: "Diğer nedeninde açıklama zorunlu" }]}
        >
          <Input maxLength={250} placeholder="Ör. fatura no, alıcı, kullanıldığı iş" />
        </Form.Item>
      </Form>
    </Modal>
  );
}

function BulunduPenceresi({ cihaz, onKapat, onBitti }: { cihaz?: CihazSatiri; onKapat: () => void; onBitti: () => void }) {
  const [form] = Form.useForm<{ gerekce: string; depo_id: number; product_id?: number; adet?: number }>();
  const islem = useIslem(onBitti, "Cihaz depoya alındı (kontrolde)");
  return (
    <Modal open title={cihaz ? `Bulundu — ${cihaz.serial_no}` : "Kayıp toplu ürün bulundu"} onCancel={onKapat} onOk={() => form.submit()} okText="Kaydet" cancelText="Vazgeç" confirmLoading={islem.isPending} destroyOnHidden>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
        Yalnız kayıp kayıtlar için; cihaz seçilen depoya "Kontrolde" olarak girer.
      </Typography.Paragraph>
      <Form
        form={form}
        layout="vertical"
        onFinish={(v) =>
          islem.mutate(() =>
            kiralamaApi.bulundu(
              cihaz
                ? { gerekce: v.gerekce.trim(), depo_id: v.depo_id, kiralik_id: cihaz.id }
                : { gerekce: v.gerekce.trim(), depo_id: v.depo_id, product_id: v.product_id, adet: v.adet },
            ),
          )
        }
      >
        {!cihaz && (
          <Row gutter={8}>
            <Col span={16}>
              <Form.Item name="product_id" label="Ürün (seri takipsiz)" rules={[{ required: true }]}>
                <UrunSecici seri={false} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item name="adet" label="Adet" rules={[{ required: true }]}>
                <InputNumber min={1} precision={0} style={{ width: "100%" }} />
              </Form.Item>
            </Col>
          </Row>
        )}
        <Form.Item name="depo_id" label="Depo" rules={[{ required: true, message: "Depo seçin" }]}>
          <DepoSecici />
        </Form.Item>
        <Form.Item name="gerekce" label="Gerekçe" rules={[{ required: true, whitespace: true, message: "Gerekçe zorunlu" }]}>
          <Input.TextArea rows={2} maxLength={300} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
