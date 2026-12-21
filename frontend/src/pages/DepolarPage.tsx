/**
 * Depolar ve Lokasyonlar (KARARLAR 2026-12-11, stok kurgusu 1. adım).
 *
 * - Lokasyon = fiziksel yer (Küçükbakkalköy, Ümraniye Şerif Ali, Yalova).
 * - Alt stok = lokasyon × şirket × amaç (Satış, Kiralık, Servis parça, Demo,
 *   İkinci el). Liste, kullanıcının GÖRDÜĞÜ alt stoklardır (sunucuda tek kural).
 * - Lokasyon tanımı `sistem.ayar`. Alt stok açma/düzenleme `sistem.ayar` ya da
 *   `depo.tanim` (2026-12-21; bu izinle yalnız kendi birimlerinde).
 *   Teknisyen araç deposu Yedek Parça → Depolar'dan açılır.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Empty,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Switch,
  Table,
  Tag,
  Typography,
} from "antd";
import { useMemo, useState } from "react";

import {
  AMAC_ADLARI,
  AMAC_RENKLERI,
  type AltStok,
  type Amac,
  altStokApi,
  type Lokasyon,
  MOBILITE_BIRIMLERI,
} from "../api/altStok";
import ExcelDugmesi from "../components/ExcelDugmesi";
import { BIRIM_ETIKETLERI, BIRIM_KODLARI } from "../api/personel";
import { useAuth } from "../auth/AuthContext";
import { useSirket } from "../auth/SirketContext";

const ARAC_GRUBU = "__arac__";

export default function DepolarPage() {
  const { yetkili } = useAuth();
  // Lokasyon tanımı yalnız sistem.ayar; alt stok depo.tanim ile de (kendi biriminde).
  const tanimci = yetkili("sistem.ayar");
  const altStokTanimci = tanimci || yetkili("depo.tanim");
  const qc = useQueryClient();
  const [pasifler, setPasifler] = useState(false);
  const [pencere, setPencere] = useState<null | "lokasyon" | "altstok">(null);
  const [duzenlenen, setDuzenlenen] = useState<AltStok | null>(null);
  const [lokDuzen, setLokDuzen] = useState<Lokasyon | null>(null);

  const lokasyonlar = useQuery({ queryKey: ["alt-stok", "lokasyonlar"], queryFn: altStokApi.lokasyonlar });
  const altStoklar = useQuery({ queryKey: ["alt-stok", "liste", pasifler], queryFn: () => altStokApi.liste(pasifler) });
  const tazele = () => void qc.invalidateQueries({ queryKey: ["alt-stok"] });

  const gruplar = useMemo(() => {
    const harita = new Map<string, AltStok[]>();
    for (const a of altStoklar.data ?? []) {
      const k = a.lokasyon ? String(a.lokasyon.id) : ARAC_GRUBU;
      harita.set(k, [...(harita.get(k) ?? []), a]);
    }
    return harita;
  }, [altStoklar.data]);

  const sutunlar = [
    { title: "Kod", dataIndex: "code", key: "code", width: 140 },
    {
      title: "Ad",
      dataIndex: "name",
      key: "name",
      render: (v: string, r: AltStok) => (
        <Space size={4}>
          <span>{v}</span>
          {!r.is_active && <Tag>Pasif</Tag>}
        </Space>
      ),
    },
    { title: "Şirket", dataIndex: "sirket_adi", key: "sirket", width: 170 },
    { title: "Birim", dataIndex: "birim_adi", key: "birim", width: 150 },
    {
      title: "Amaç",
      dataIndex: "amac",
      key: "amac",
      width: 140,
      render: (v: Amac) => <Tag color={AMAC_RENKLERI[v]}>{AMAC_ADLARI[v] ?? v}</Tag>,
    },
    ...(altStokTanimci
      ? [
          {
            title: "",
            key: "islem",
            width: 90,
            render: (_: unknown, r: AltStok) =>
              r.arac ? null : (
                <Button size="small" onClick={() => setDuzenlenen(r)}>
                  Düzenle
                </Button>
              ),
          },
        ]
      : []),
  ];

  const lokasyonKarti = (baslik: React.ReactNode, kayitlar: AltStok[], ek?: React.ReactNode) => (
    <Card
      key={typeof baslik === "string" ? baslik : undefined}
      title={baslik}
      extra={ek}
      size="small"
      styles={{ body: { padding: 0 } }}
    >
      <Table<AltStok>
        rowKey="id"
        size="small"
        pagination={false}
        dataSource={kayitlar}
        columns={sutunlar}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Görebildiğiniz alt stok yok" /> }}
        scroll={{ x: 700 }}
      />
    </Card>
  );

  const araclar = gruplar.get(ARAC_GRUBU) ?? [];

  return (
    <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
      <Space wrap style={{ justifyContent: "space-between", width: "100%" }}>
        <Typography.Text type="secondary">
          Alt stok = lokasyon × şirket × amaç. Yalnız görmeye yetkili olduğunuz alt stoklar listelenir.
        </Typography.Text>
        <Space wrap>
          <Space size={6}>
            <Switch size="small" checked={pasifler} onChange={setPasifler} />
            <span>Pasifleri göster</span>
          </Space>
          <ExcelDugmesi yol="/api/alt-stoklar/liste.xlsx" suzgec={{ pasifler }} />
          {tanimci && <Button onClick={() => setPencere("lokasyon")}>Yeni lokasyon</Button>}
          {altStokTanimci && (
            <Button type="primary" onClick={() => setPencere("altstok")}>
              Yeni alt stok
            </Button>
          )}
        </Space>
      </Space>

      {altStoklar.isError && <Alert type="error" showIcon message={(altStoklar.error as Error).message} />}

      {(lokasyonlar.data ?? [])
        .filter((l) => l.is_active || pasifler)
        .map((l) =>
          lokasyonKarti(
            <Space size={6}>
              <span>{l.ad}</span>
              <Tag>{l.kod}</Tag>
              {l.merkez && <Tag color="gold">Merkez</Tag>}
              {!l.is_active && <Tag>Pasif</Tag>}
              {l.adres && <Typography.Text type="secondary">{l.adres}</Typography.Text>}
            </Space>,
            gruplar.get(String(l.id)) ?? [],
            tanimci ? (
              <Button size="small" type="link" onClick={() => setLokDuzen(l)}>
                Düzenle
              </Button>
            ) : undefined,
          ),
        )}
      {araclar.length > 0 &&
        lokasyonKarti(
          "Teknisyen araçları",
          araclar.map((a) => ({ ...a, name: a.arac_sahibi ? `${a.name} · ${a.arac_sahibi}` : a.name })),
        )}

      <LokasyonPenceresi
        acik={pencere === "lokasyon" || lokDuzen !== null}
        kayit={lokDuzen}
        kapat={() => {
          setPencere(null);
          setLokDuzen(null);
        }}
        bitti={tazele}
      />
      <AltStokPenceresi
        acik={pencere === "altstok" || duzenlenen !== null}
        kayit={duzenlenen}
        lokasyonlar={(lokasyonlar.data ?? []).filter((l) => l.is_active)}
        kapat={() => {
          setPencere(null);
          setDuzenlenen(null);
        }}
        bitti={tazele}
      />
    </Space>
  );
}

function LokasyonPenceresi({
  acik,
  kayit,
  kapat,
  bitti,
}: {
  acik: boolean;
  kayit: Lokasyon | null;
  kapat: () => void;
  bitti: () => void;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm();
  const kaydet = useMutation({
    mutationFn: async (d: { kod?: string; ad: string; adres?: string; is_active?: boolean }) =>
      kayit
        ? altStokApi.lokasyonGuncelle(kayit.id, { ad: d.ad, adres: d.adres ?? null, is_active: d.is_active })
        : altStokApi.lokasyonEkle({ kod: d.kod ?? "", ad: d.ad, adres: d.adres ?? null }),
    onSuccess: () => {
      message.success(kayit ? "Lokasyon güncellendi" : "Lokasyon eklendi");
      bitti();
      kapat();
    },
    onError: (e) => message.error((e as Error).message),
  });
  return (
    <Modal
      open={acik}
      title={kayit ? `Lokasyon: ${kayit.ad}` : "Yeni lokasyon"}
      onCancel={kapat}
      onOk={() => form.submit()}
      okText="Kaydet"
      confirmLoading={kaydet.isPending}
      destroyOnHidden
      afterOpenChange={(a) => a && form.setFieldsValue(kayit ?? { kod: "", ad: "", adres: "" })}
    >
      <Form form={form} layout="vertical" onFinish={(d) => kaydet.mutate(d)} preserve={false}>
        {!kayit && (
          <Form.Item name="kod" label="Kod" rules={[{ required: true, message: "Kod zorunlu" }]} extra="Örn. GBZ (en çok 12 karakter)">
            <Input maxLength={12} style={{ textTransform: "uppercase" }} />
          </Form.Item>
        )}
        <Form.Item name="ad" label="Ad" rules={[{ required: true, message: "Ad zorunlu" }]}>
          <Input maxLength={100} />
        </Form.Item>
        <Form.Item name="adres" label="Adres">
          <Input.TextArea maxLength={300} rows={2} />
        </Form.Item>
        {kayit && !kayit.merkez && (
          <Form.Item name="is_active" label="Aktif" valuePropName="checked">
            <Switch />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}

function AltStokPenceresi({
  acik,
  kayit,
  lokasyonlar,
  kapat,
  bitti,
}: {
  acik: boolean;
  kayit: AltStok | null;
  lokasyonlar: Lokasyon[];
  kapat: () => void;
  bitti: () => void;
}) {
  const { message } = App.useApp();
  const { aktifBirimler, menuBirimleri } = useSirket();
  const { yetkili } = useAuth();
  const [form] = Form.useForm();
  const birim = Form.useWatch("birim", form) as string | undefined;
  // depo.tanim (sistem.ayar yok): yalnız kullanıcının kendi birimleri (sunucu da denetler).
  const kendiBirimi = !yetkili("sistem.ayar");
  const birimler = BIRIM_KODLARI.filter(
    (b) => (!aktifBirimler || aktifBirimler.has(b)) && (!kendiBirimi || !menuBirimleri || menuBirimleri.has(b)),
  );
  const amaclar = (Object.keys(AMAC_ADLARI) as Amac[]).filter(
    (a) => !birim || !MOBILITE_BIRIMLERI.includes(birim) || a === "SATIS" || a === "DEMO",
  );
  const kaydet = useMutation({
    mutationFn: async (d: Record<string, unknown>) =>
      kayit
        ? altStokApi.guncelle(kayit.id, {
            name: d.name as string,
            is_active: d.is_active as boolean,
            lokasyon_id: d.lokasyon_id as number,
          })
        : altStokApi.ekle({
            lokasyon_id: d.lokasyon_id as number,
            birim: d.birim as string,
            amac: d.amac as Amac,
            code: d.code as string,
            name: d.name as string,
          }),
    onSuccess: () => {
      message.success(kayit ? "Alt stok güncellendi" : "Alt stok açıldı");
      bitti();
      kapat();
    },
    onError: (e) => message.error((e as Error).message),
  });
  return (
    <Modal
      open={acik}
      title={kayit ? `Alt stok: ${kayit.code}` : "Yeni alt stok"}
      onCancel={kapat}
      onOk={() => form.submit()}
      okText="Kaydet"
      confirmLoading={kaydet.isPending}
      destroyOnHidden
      afterOpenChange={(a) =>
        a &&
        form.setFieldsValue(
          kayit
            ? { name: kayit.name, is_active: kayit.is_active, lokasyon_id: kayit.lokasyon?.id }
            : { lokasyon_id: lokasyonlar.find((l) => l.merkez)?.id },
        )
      }
    >
      <Form form={form} layout="vertical" onFinish={(d) => kaydet.mutate(d)} preserve={false}>
        <Form.Item
          name="lokasyon_id"
          label="Lokasyon"
          rules={[{ required: true, message: "Lokasyon seçin" }]}
          extra={kayit ? "Hareketi olan alt stoğun lokasyonu değişmez; malı transferle taşıyın." : undefined}
        >
          <Select options={lokasyonlar.map((l) => ({ value: l.id, label: l.ad }))} />
        </Form.Item>
        {!kayit && (
          <>
            <Form.Item name="birim" label="Birim" rules={[{ required: true, message: "Birim seçin" }]} extra="Şirket birimden gelir (seçili şirketin birimleri)">
              <Select
                options={birimler.map((b) => ({ value: b, label: BIRIM_ETIKETLERI[b] ?? b }))}
                onChange={() => form.setFieldValue("amac", undefined)}
              />
            </Form.Item>
            <Form.Item name="amac" label="Amaç" rules={[{ required: true, message: "Amaç seçin" }]}>
              <Select options={amaclar.map((a) => ({ value: a, label: AMAC_ADLARI[a] }))} />
            </Form.Item>
            <Form.Item name="code" label="Kod" rules={[{ required: true, message: "Kod zorunlu" }]} extra="Örn. YLV-KRL-BAR (büyük harf, rakam, '-')">
              <Input maxLength={20} style={{ textTransform: "uppercase" }} />
            </Form.Item>
          </>
        )}
        <Form.Item name="name" label="Ad" rules={[{ required: true, message: "Ad zorunlu" }]}>
          <Input maxLength={100} />
        </Form.Item>
        {kayit && (
          <Form.Item name="is_active" label="Aktif" valuePropName="checked">
            <Switch />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}
