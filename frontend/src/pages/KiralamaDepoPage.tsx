/**
 * Kiralama Depo — ikinci el malzeme ve kiralık stok takibi (2026-12-04 sahip belgesi).
 *
 * - İkinci el malzeme ayrı "ikinci el deposu"nda tutulur: Kiralık Envanter'de
 *   görünmez, kiralamaya tahsis edilmez. Girişte "Ana depodan düş" ile malzeme
 *   ana depodan düşülüp buraya alınır; giriş nedeni zorunludur.
 * - Marka / model bazında sayılar; depodaki toplu ürün adedi nedenle düzeltilir
 *   (seri takipli üründe adet seriden gelir: giriş / çıkış ile).
 * - Satılan ya da yedek parçaya ayrılan ürün "Envanterden çıkar" ile düşer.
 * - Yeni katılanlar giriş nedeniyle listelenir; hatalı giriş `kiralama.sil` ile silinir.
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Segmented,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Typography,
} from "antd";
import dayjs from "dayjs";
import { useMemo, useState } from "react";

import {
  type BakiyeSatiri,
  type CihazSatiri,
  type EnvanterSinifi,
  KIRALIK_DURUM_ADLARI,
  kiralamaApi,
  type SonGiris,
} from "../api/kiralama";
import { useAuth } from "../auth/AuthContext";
import { useKiralamaBirimleri } from "../components/kiralamaBirimleri";
import {
  CihazCekmecesi,
  CikisPenceresi,
  DurumEtiketi,
  GirisPenceresi,
} from "./KiralikEnvanterPage";

const SUTUN_DURUMLARI = ["HAZIR", "KONTROLDE", "HAZIR_DEGIL", "KIRADA", "ATOLYEDE", "KAYIP"] as const;
const DEPO_DURUMLARI = ["HAZIR", "KONTROLDE", "HAZIR_DEGIL"];
const SINIF_ADLARI: Record<EnvanterSinifi, string> = { IKINCI_EL: "İkinci el", KIRALIK: "Kiralık", HEPSI: "Hepsi" };
const hataMesaji = (e: unknown) => (e as Error).message;

interface MarkaModelSatiri {
  anahtar: string;
  ad: string;
  toplam: number;
  sayilar: Record<string, number>;
  satirlar: BakiyeSatiri[];
}

function markaModelGrupla(bakiyeler: BakiyeSatiri[]): MarkaModelSatiri[] {
  const g = new Map<string, MarkaModelSatiri>();
  for (const b of bakiyeler) {
    const ad = [b.marka, b.model].filter(Boolean).join(" ") || b.urun_adi || b.urun_kodu || "—";
    const anahtar = ad.toLocaleUpperCase("tr");
    const satir = g.get(anahtar) ?? { anahtar, ad, toplam: 0, sayilar: {}, satirlar: [] };
    satir.toplam += b.adet;
    satir.sayilar[b.durum] = (satir.sayilar[b.durum] ?? 0) + b.adet;
    satir.satirlar.push(b);
    g.set(anahtar, satir);
  }
  return [...g.values()].sort((a, b) => a.ad.localeCompare(b.ad, "tr"));
}

export default function KiralamaDepoPage() {
  const { yetkili } = useAuth();
  const qc = useQueryClient();
  const envanterci = yetkili("kiralama.envanter");
  const [sinif, setSinif] = useState<EnvanterSinifi>("IKINCI_EL");
  const [sekme, setSekme] = useState("marka");
  const [pencere, setPencere] = useState<null | "giris" | "cikis" | "depo">(null);
  const depolar = useQuery({ queryKey: ["kiralama-depolar", "IKINCI_EL"], queryFn: () => kiralamaApi.depolar("IKINCI_EL") });

  const tazele = () => {
    for (const k of ["kiralik", "kiralik-bakiye", "kiralik-son-giris", "kiralik-toplu-hareket", "kiralama-depolar"])
      void qc.invalidateQueries({ queryKey: [k] });
  };
  const bitti = () => {
    setPencere(null);
    tazele();
  };
  const depoYok = depolar.isSuccess && depolar.data.length === 0;

  return (
    <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
      {depoYok && (
        <Alert
          type="info"
          showIcon
          message="Henüz ikinci el deposu yok"
          description={
            envanterci
              ? "İkinci el malzemeyi kiralık envanterden ayrı izlemek için önce bir ikinci el deposu ekleyin."
              : "İkinci el deposunu kiralama envanteri yetkilisi ekler."
          }
        />
      )}
      <Card
        title="Kiralama Depo"
        extra={
          envanterci && (
            <Space wrap>
              <Button type="primary" disabled={depoYok} onClick={() => setPencere("giris")}>
                İkinci el girişi
              </Button>
              <Button danger disabled={depoYok} onClick={() => setPencere("cikis")}>
                Envanterden çıkar
              </Button>
              <Button onClick={() => setPencere("depo")}>İkinci el deposu ekle</Button>
            </Space>
          )
        }
      >
        <Space orientation="vertical" style={{ width: "100%" }}>
          <Segmented<EnvanterSinifi>
            value={sinif}
            onChange={setSinif}
            options={(["IKINCI_EL", "KIRALIK", "HEPSI"] as const).map((s) => ({ value: s, label: SINIF_ADLARI[s] }))}
          />
          <Tabs
            activeKey={sekme}
            onChange={setSekme}
            items={[
              { key: "marka", label: "Marka / model", children: <MarkaModelSekmesi sinif={sinif} onDegisti={tazele} /> },
              { key: "yeni", label: "Yeni katılanlar", children: <SonGirislerSekmesi sinif={sinif} onDegisti={tazele} /> },
              { key: "cihaz", label: "Seri cihazlar", children: <CihazlarSekmesi sinif={sinif} onDegisti={tazele} /> },
            ]}
          />
        </Space>
      </Card>
      {pencere === "giris" && <GirisPenceresi sinif="IKINCI_EL" onKapat={() => setPencere(null)} onBitti={bitti} />}
      {pencere === "cikis" && (
        <CikisPenceresi cihazlar={[]} sinif={sinif === "KIRALIK" ? "KIRALIK" : "IKINCI_EL"} onKapat={() => setPencere(null)} onBitti={bitti} />
      )}
      {pencere === "depo" && <DepoEklePenceresi onKapat={() => setPencere(null)} onBitti={bitti} />}
    </Space>
  );
}

function MarkaModelSekmesi({ sinif, onDegisti }: { sinif: EnvanterSinifi; onDegisti: () => void }) {
  const { yetkili } = useAuth();
  const bakiyeler = useQuery({ queryKey: ["kiralik-bakiye", sinif], queryFn: () => kiralamaApi.bakiyeler(sinif) });
  const satirlar = useMemo(() => markaModelGrupla(bakiyeler.data ?? []), [bakiyeler.data]);
  const [duzelt, setDuzelt] = useState<BakiyeSatiri | null>(null);
  const envanterci = yetkili("kiralama.envanter");
  if (!bakiyeler.isLoading && satirlar.length === 0) return <Empty description="Bu sınıfta stok yok" />;
  return (
    <>
      <Table<MarkaModelSatiri>
        size="small"
        rowKey="anahtar"
        loading={bakiyeler.isLoading}
        dataSource={satirlar}
        pagination={false}
        scroll={{ x: 900 }}
        expandable={{
          expandedRowRender: (m) => (
            <Table<BakiyeSatiri>
              size="small"
              rowKey={(r) => `${r.product_id}-${r.depo_id}-${r.durum}`}
              pagination={false}
              dataSource={m.satirlar}
              columns={[
                {
                  title: "Ürün",
                  key: "urun",
                  render: (_, r) => (
                    <Space size={4}>
                      <span className="mono">{r.urun_kodu}</span>
                      {r.urun_adi}
                      {!r.seri_takipli && <Tag>toplu</Tag>}
                      {r.ikinci_el && <Tag color="purple">ikinci el</Tag>}
                    </Space>
                  ),
                },
                { title: "Depo", dataIndex: "depo_adi", render: (v) => v ?? "Depo dışında" },
                { title: "Durum", dataIndex: "durum", width: 130, render: (d: string) => <DurumEtiketi durum={d} /> },
                { title: "Adet", dataIndex: "adet", width: 70, align: "right" },
                ...(envanterci
                  ? [
                      {
                        title: "",
                        key: "duzelt",
                        width: 110,
                        render: (_: unknown, r: BakiyeSatiri) =>
                          !r.seri_takipli && r.depo_id && DEPO_DURUMLARI.includes(r.durum) ? (
                            <Button size="small" onClick={() => setDuzelt(r)}>
                              Adet düzelt
                            </Button>
                          ) : null,
                      },
                    ]
                  : []),
              ]}
            />
          ),
        }}
        columns={[
          { title: "Marka / model", dataIndex: "ad", fixed: "left" },
          ...SUTUN_DURUMLARI.map((d) => ({
            title: KIRALIK_DURUM_ADLARI[d],
            key: d,
            width: 100,
            align: "right" as const,
            render: (_: unknown, m: MarkaModelSatiri) => m.sayilar[d] ?? 0,
          })),
          { title: "Toplam", dataIndex: "toplam", width: 90, align: "right" },
        ]}
      />
      <Typography.Text type="secondary" style={{ fontSize: 12 }}>
        Satırı açınca ürün ve depo kırılımı görünür. Toplu ürünün depodaki adedi "Adet düzelt" ile nedenle değiştirilir;
        seri takipli cihazda adet seriden gelir (giriş / çıkış ile).
      </Typography.Text>
      {duzelt && (
        <AdetDuzeltPenceresi
          satir={duzelt}
          onKapat={() => setDuzelt(null)}
          onBitti={() => {
            setDuzelt(null);
            onDegisti();
          }}
        />
      )}
    </>
  );
}

function AdetDuzeltPenceresi({ satir, onKapat, onBitti }: { satir: BakiyeSatiri; onKapat: () => void; onBitti: () => void }) {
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

function SonGirislerSekmesi({ sinif, onDegisti }: { sinif: EnvanterSinifi; onDegisti: () => void }) {
  const { yetkili } = useAuth();
  const { modal, message } = App.useApp();
  const liste = useQuery({ queryKey: ["kiralik-son-giris", sinif], queryFn: () => kiralamaApi.sonGirisler(sinif, 100) });
  const silebilir = yetkili("kiralama.sil");
  const sil = (g: SonGiris) => {
    let gerekce = "";
    modal.confirm({
      title: "Hatalı girişi sil",
      content: (
        <Space orientation="vertical" style={{ width: "100%" }}>
          <Typography.Text>
            {g.urun_kodu} {g.seri ? `· ${g.seri}` : `· ${g.adet} adet`} · {g.depo_adi}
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
          await kiralamaApi.girisSil(g.hareket_id, gerekce.trim());
          message.success("Hatalı giriş silindi");
          onDegisti();
        } catch (e) {
          message.error(hataMesaji(e));
          throw e;
        }
      },
    });
  };
  return (
    <Table<SonGiris>
      size="small"
      rowKey="hareket_id"
      loading={liste.isLoading}
      dataSource={liste.data ?? []}
      pagination={{ pageSize: 25, showSizeChanger: false }}
      scroll={{ x: 1000 }}
      locale={{ emptyText: <Empty description="Yeni giriş yok" /> }}
      columns={[
        { title: "Tarih", dataIndex: "at", width: 130, render: (v: string) => dayjs(v).format("DD.MM.YYYY HH:mm") },
        {
          title: "Ürün",
          key: "urun",
          render: (_, r) => [r.marka, r.model].filter(Boolean).join(" ") || `${r.urun_kodu} ${r.urun_adi}`,
        },
        { title: "Seri", dataIndex: "seri", width: 140, render: (v) => (v ? <span className="mono">{v}</span> : "") },
        { title: "Adet", dataIndex: "adet", width: 60, align: "right" },
        { title: "Depo", dataIndex: "depo_adi", width: 160 },
        { title: "Durum", dataIndex: "durum", width: 110, render: (d: string) => <DurumEtiketi durum={d} /> },
        { title: "Giriş nedeni", dataIndex: "neden", ellipsis: true, render: (v) => v ?? "" },
        { title: "Giren", dataIndex: "kullanici", width: 140, render: (v) => v ?? "" },
        ...(silebilir
          ? [
              {
                title: "",
                key: "sil",
                width: 60,
                render: (_: unknown, r: SonGiris) => (
                  <Button size="small" type="link" danger onClick={() => sil(r)}>
                    Sil
                  </Button>
                ),
              },
            ]
          : []),
      ]}
    />
  );
}

function CihazlarSekmesi({ sinif, onDegisti }: { sinif: EnvanterSinifi; onDegisti: () => void }) {
  const { yetkili } = useAuth();
  const envanterci = yetkili("kiralama.envanter");
  const [q, setQ] = useState("");
  const [sayfa, setSayfa] = useState(1);
  const [secili, setSecili] = useState<CihazSatiri[]>([]);
  const [kartId, setKartId] = useState<number | null>(null);
  const [cikis, setCikis] = useState(false);
  const liste = useQuery({
    queryKey: ["kiralik", "depo-ekrani", sinif, q, sayfa],
    queryFn: () => kiralamaApi.envanter({ sinif, q: q || undefined }, 50, (sayfa - 1) * 50),
  });
  return (
    <Space orientation="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="Seri no, ürün…"
          style={{ width: 260 }}
          onSearch={(v) => {
            setQ(v.trim());
            setSayfa(1);
          }}
        />
        {envanterci && secili.length > 0 && (
          <>
            <Typography.Text>{secili.length} cihaz seçili</Typography.Text>
            <Button size="small" danger onClick={() => setCikis(true)}>
              Envanterden çıkar
            </Button>
          </>
        )}
      </Space>
      <Table<CihazSatiri>
        size="small"
        rowKey="id"
        loading={liste.isLoading}
        dataSource={liste.data?.kayitlar ?? []}
        rowSelection={
          envanterci ? { selectedRowKeys: secili.map((s) => s.id), onChange: (_, s) => setSecili(s.filter(Boolean)) } : undefined
        }
        pagination={{
          current: sayfa,
          pageSize: 50,
          total: liste.data?.toplam ?? 0,
          showSizeChanger: false,
          onChange: setSayfa,
        }}
        locale={{ emptyText: <Empty description="Seri takipli cihaz yok" /> }}
        onRow={(r) => ({ onClick: () => setKartId(r.id), style: { cursor: "pointer" } })}
        columns={[
          { title: "Seri no", dataIndex: "serial_no", width: 160, render: (v) => <span className="mono">{v}</span> },
          { title: "Ürün", key: "urun", ellipsis: true, render: (_, r) => `${r.urun_kodu ?? ""} ${r.urun_adi ?? ""}` },
          { title: "Depo", dataIndex: "depo_adi", width: 160, render: (v) => v ?? "—" },
          { title: "Durum", dataIndex: "durum", width: 140, render: (d: string) => <DurumEtiketi durum={d} /> },
        ]}
      />
      {kartId && <CihazCekmecesi id={kartId} onKapat={() => setKartId(null)} onDegisti={onDegisti} />}
      {cikis && (
        <CikisPenceresi
          cihazlar={secili}
          onKapat={() => setCikis(false)}
          onBitti={() => {
            setCikis(false);
            setSecili([]);
            onDegisti();
          }}
        />
      )}
    </Space>
  );
}

function DepoEklePenceresi({ onKapat, onBitti }: { onKapat: () => void; onBitti: () => void }) {
  const { message } = App.useApp();
  const birimler = useKiralamaBirimleri();
  const [form] = Form.useForm<{ kod: string; ad: string; birim?: string }>();
  const [bekliyor, setBekliyor] = useState(false);
  return (
    <Modal
      open
      title="İkinci el deposu ekle"
      onCancel={onKapat}
      onOk={() => form.submit()}
      okText="Ekle"
      cancelText="Vazgeç"
      confirmLoading={bekliyor}
      destroyOnHidden
    >
      <Form
        form={form}
        layout="vertical"
        onFinish={async (v) => {
          setBekliyor(true);
          try {
            await kiralamaApi.ikinciElDepoAc({ kod: v.kod.trim(), ad: v.ad.trim(), birim: v.birim ?? null });
            message.success("İkinci el deposu eklendi");
            onBitti();
          } catch (e) {
            message.error(hataMesaji(e));
          } finally {
            setBekliyor(false);
          }
        }}
      >
        <Form.Item name="kod" label="Depo kodu" rules={[{ required: true, whitespace: true, max: 20 }]}>
          <Input maxLength={20} placeholder="Ör. HAB-2EL" />
        </Form.Item>
        <Form.Item name="ad" label="Depo adı" rules={[{ required: true, whitespace: true, max: 100 }]}>
          <Input maxLength={100} placeholder="Ör. Haberleşme İkinci El Deposu" />
        </Form.Item>
        <Form.Item name="birim" label="Birim" extra="Boş bırakılırsa ortak depo olur.">
          <Select allowClear options={birimler} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
