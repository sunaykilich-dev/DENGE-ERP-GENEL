/**
 * Servis işinin yol görevlendirmesi ve tahmini harcırahı (2026-12-16).
 *
 * Şef: kim gidiyor, hangi il, gidiş–dönüş, nasıl ulaşılıyor. Form değiştikçe
 * sunucu hesaplar (`/hesapla`, kaydetmeden); "Kaydet" o günkü tarifeyle işe
 * yazar ve tutar işin maliyetinde "Harcırah" olarak görünür.
 * Kurallar: gün = gece + 1; konaklama kişi/gece; şirket aracı km × km başı
 * maliyet (araç başına bir kez); bilet kişi başı.
 *
 * 2026-12-21: "Kaydet ve onaya gönder" → müdür → finans. Onaya giden kayıt
 * kilitlenir; şef avans/masraf yokken geri alıp düzeltebilir. Onay, avans ve
 * masraflar "Yol Harcırahı" ekranında (`/harcirah?g=…`).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  DatePicker,
  Descriptions,
  Drawer,
  Form,
  Input,
  InputNumber,
  Popconfirm,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";

import { ApiError } from "../api/client";
import {
  DURUM_RENGI,
  harcirahAkisApi,
  harcirahApi,
  type GorevGirdisi,
  type Hesap,
  type KisiHesabi,
  type UlasimTuru,
} from "../api/harcirah";
import { personelApi } from "../api/personel";
import { tl } from "../api/servisMaliyet";
import IlSecici from "./IlSecici";

interface Formu {
  personel_idler: number[];
  il?: string;
  lokasyon_metni?: string;
  tarihler?: [Dayjs, Dayjs];
  ulasim_turu: UlasimTuru;
  arac_km?: number | null;
  bilet_tutari?: number | null;
  diger_tutar?: number | null;
  diger_notu?: string;
  notlar?: string;
}

const ULASIM_SECENEKLERI: { value: UlasimTuru; label: string }[] = [
  { value: "SIRKET_ARACI", label: "Şirket aracı" },
  { value: "UCAK", label: "Uçak" },
  { value: "OTOBUS", label: "Otobüs" },
  { value: "METRO", label: "Metro / toplu taşıma" },
  { value: "YOK", label: "Ulaşım masrafı yok" },
];
const BILETLI = new Set<UlasimTuru>(["UCAK", "OTOBUS", "METRO"]);

function girdiyeCevir(v: Partial<Formu>, version?: number | null): GorevGirdisi | null {
  if (!v.personel_idler?.length || !v.il || !v.tarihler?.[0] || !v.tarihler?.[1] || !v.ulasim_turu) {
    return null;
  }
  return {
    personel_idler: v.personel_idler,
    il: v.il,
    lokasyon_metni: v.lokasyon_metni || null,
    gidis_tarihi: v.tarihler[0].format("YYYY-MM-DD"),
    donus_tarihi: v.tarihler[1].format("YYYY-MM-DD"),
    ulasim_turu: v.ulasim_turu,
    arac_km: v.ulasim_turu === "SIRKET_ARACI" ? (v.arac_km ?? null) : null,
    bilet_tutari: BILETLI.has(v.ulasim_turu) ? (v.bilet_tutari ?? null) : null,
    diger_tutar: v.diger_tutar ?? null,
    diger_notu: v.diger_notu || null,
    notlar: v.notlar || null,
    version: version ?? null,
  };
}

function hataMetni(e: unknown): { mesaj: string; eksikler: string[] } {
  if (e instanceof ApiError) {
    const g = e.govde as { eksikler?: string[] } | undefined;
    return { mesaj: e.message, eksikler: g?.eksikler ?? [] };
  }
  return { mesaj: String(e), eksikler: [] };
}

export default function GorevlendirmePenceresi({
  acik,
  isId,
  birim,
  isNo,
  varsayilanPersonel,
  varsayilanGidis,
  onKapat,
}: {
  acik: boolean;
  isId: number;
  birim: string;
  isNo?: string;
  varsayilanPersonel?: number[];
  varsayilanGidis?: string | null;
  onKapat: () => void;
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<Formu>();
  const degerler = Form.useWatch([], form) as Partial<Formu> | undefined;

  const kayit = useQuery({
    queryKey: ["harcirah", "is", isId],
    queryFn: () => harcirahApi.isin(isId),
    enabled: acik,
  });
  const kisiler = useQuery({
    queryKey: ["atanabilir", birim],
    queryFn: () => personelApi.atanabilir(birim),
    enabled: acik && !!birim,
  });
  const mevcut = kayit.data?.gorevlendirme ?? null;
  const kilitli = !!mevcut && mevcut.durum !== "TASLAK";

  useEffect(() => {
    if (!acik || !kayit.data) return;
    form.resetFields();
    const g = kayit.data.gorevlendirme;
    if (g) {
      form.setFieldsValue({
        personel_idler: g.kisiler.map((k) => k.personel_id),
        il: g.il,
        lokasyon_metni: g.lokasyon_metni ?? undefined,
        tarihler: [dayjs(g.gidis_tarihi), dayjs(g.donus_tarihi)],
        ulasim_turu: g.ulasim_turu,
        arac_km: g.arac_km,
        bilet_tutari: g.bilet_tutari,
        diger_tutar: g.diger_tutar,
        diger_notu: g.diger_notu ?? undefined,
        notlar: g.notlar ?? undefined,
      });
    } else {
      const gidis = dayjs(varsayilanGidis ?? undefined);
      form.setFieldsValue({
        personel_idler: varsayilanPersonel ?? [],
        il: kayit.data.oneri.il ?? undefined,
        lokasyon_metni: kayit.data.oneri.lokasyon_metni ?? undefined,
        tarihler: [gidis, gidis],
        ulasim_turu: "SIRKET_ARACI",
      });
    }
  }, [acik, kayit.data, varsayilanGidis, varsayilanPersonel, form]);

  // Ön hesap: form tamamlandıkça (kısa gecikmeyle) sunucuya sorulur.
  const girdi = useMemo(() => (degerler ? girdiyeCevir(degerler) : null), [degerler]);
  const [geciken, setGeciken] = useState<GorevGirdisi | null>(null);
  useEffect(() => {
    const t = setTimeout(() => setGeciken(girdi), 350);
    return () => clearTimeout(t);
  }, [girdi]);
  const hesap = useQuery<Hesap>({
    queryKey: ["harcirah", "hesap", isId, geciken],
    queryFn: () => harcirahApi.hesapla(isId, geciken!),
    enabled: acik && geciken != null,
    retry: false,
  });

  const kaydet = useMutation({
    mutationFn: async ({ g, onaya }: { g: GorevGirdisi; onaya: boolean }) => {
      const k = await harcirahApi.kaydet(isId, g);
      if (onaya) await harcirahAkisApi.onayaGonder(k.id);
      return onaya;
    },
    onSuccess: (onaya) => {
      message.success(
        onaya
          ? "Görevlendirme kaydedildi ve müdür onayına gönderildi"
          : "Görevlendirme ve harcırah kaydedildi",
      );
      void qc.invalidateQueries({ queryKey: ["harcirah-akis"] });
      void qc.invalidateQueries({ queryKey: ["harcirah", "is", isId] });
      void qc.invalidateQueries({ queryKey: ["servis-maliyet"] });
      onKapat();
    },
    onError: (e) => message.error(hataMetni(e).mesaj),
  });
  const sil = useMutation({
    mutationFn: () => harcirahApi.sil(isId),
    onSuccess: () => {
      message.success("Görevlendirme silindi");
      void qc.invalidateQueries({ queryKey: ["harcirah", "is", isId] });
      void qc.invalidateQueries({ queryKey: ["servis-maliyet"] });
      onKapat();
    },
  });

  const geriAl = useMutation({
    mutationFn: () => harcirahAkisApi.geriAl(mevcut!.id),
    onSuccess: () => {
      message.success("Görevlendirme geri alındı; düzeltip yeniden onaya gönderebilirsiniz");
      void qc.invalidateQueries({ queryKey: ["harcirah", "is", isId] });
      void qc.invalidateQueries({ queryKey: ["harcirah-akis"] });
    },
    onError: (e) => message.error(hataMetni(e).mesaj),
  });

  const gonder = async (onaya: boolean) => {
    const v = await form.validateFields();
    const g = girdiyeCevir(v, mevcut?.version);
    if (g) kaydet.mutate({ g, onaya });
  };

  const ulasim = degerler?.ulasim_turu;
  const hata = hesap.isError ? hataMetni(hesap.error) : null;
  const sonuc = hesap.data;

  return (
    <Drawer
      open={acik}
      onClose={onKapat}
      title={`Görevlendirme ve harcırah${isNo ? ` · ${isNo}` : ""}`}
      size={760}
      destroyOnHidden
      extra={
        kilitli ? (
          <Space>
            <Tag color={DURUM_RENGI[mevcut.durum]}>{mevcut.durum_adi}</Tag>
            {["MUDUR_ONAYINDA", "FINANS_ONAYINDA", "ONAYLANDI"].includes(mevcut.durum) && (
              <Popconfirm
                title="Görevlendirme geri alınsın mı?"
                description="Onaylar silinir; düzeltip yeniden onaya göndermeniz gerekir."
                okText="Geri al"
                cancelText="Vazgeç"
                onConfirm={() => geriAl.mutate()}
              >
                <Button loading={geriAl.isPending}>Geri al</Button>
              </Popconfirm>
            )}
            <Link to={`/harcirah?g=${mevcut.id}`}>
              <Button type="primary">Onay ve masraflar</Button>
            </Link>
          </Space>
        ) : (
          <Space>
            {mevcut && (
              <Popconfirm
                title="Görevlendirme silinsin mi?"
                description="Tahmini harcırah işin maliyetinden düşer."
                okText="Sil"
                cancelText="Vazgeç"
                onConfirm={() => sil.mutate()}
              >
                <Button danger loading={sil.isPending}>
                  Sil
                </Button>
              </Popconfirm>
            )}
            <Button onClick={() => void gonder(false)} loading={kaydet.isPending}>
              Kaydet
            </Button>
            <Button type="primary" onClick={() => void gonder(true)} loading={kaydet.isPending}>
              Kaydet ve onaya gönder
            </Button>
          </Space>
        )
      }
    >
      {kayit.isLoading ? (
        <Spin />
      ) : (
        <>
          {mevcut?.durum === "TASLAK" && mevcut.red_gerekcesi && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              title="Geri çevrildi"
              description={mevcut.red_gerekcesi}
            />
          )}
          {kilitli && (
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 12 }}
              title={`Görevlendirme: ${mevcut.durum_adi}. Değiştirilemez.`}
              description="Değiştirmek için önce geri alın (avans ödenmiş ya da masraf girilmişse geri alınamaz)."
            />
          )}
          <Form form={form} layout="vertical" requiredMark="optional" disabled={kilitli}>
            <Form.Item
              name="personel_idler"
              label="Giden personel"
              rules={[{ required: true, message: "En az bir personel seçin" }]}
            >
              <Select
                mode="multiple"
                showSearch
                optionFilterProp="label"
                loading={kisiler.isLoading}
                options={(kisiler.data ?? []).map((k) => ({ value: k.id, label: k.ad }))}
                placeholder="Personel seçin"
              />
            </Form.Item>
            <Space.Compact block>
              <Form.Item
                name="il"
                label="Gidilecek il"
                rules={[{ required: true, message: "İl seçin" }]}
                style={{ width: "40%" }}
              >
                <IlSecici />
              </Form.Item>
              <Form.Item name="lokasyon_metni" label="Lokasyon" style={{ width: "60%" }}>
                <Input maxLength={300} placeholder="Tesis / adres (isteğe bağlı)" />
              </Form.Item>
            </Space.Compact>
            <Space wrap align="start">
              <Form.Item
                name="tarihler"
                label="Gidiş – dönüş"
                rules={[{ required: true, message: "Tarihleri seçin" }]}
              >
                <DatePicker.RangePicker format="DD.MM.YYYY" allowClear={false} />
              </Form.Item>
              <Form.Item name="ulasim_turu" label="Ulaşım" rules={[{ required: true }]}>
                <Select options={ULASIM_SECENEKLERI} style={{ width: 210 }} />
              </Form.Item>
              {ulasim === "SIRKET_ARACI" && (
                <Form.Item
                  name="arac_km"
                  label="Toplam km (gidiş + dönüş)"
                  rules={[{ required: true, message: "Km girin" }]}
                >
                  <InputNumber min={0} max={100000} style={{ width: 170 }} />
                </Form.Item>
              )}
              {ulasim && BILETLI.has(ulasim) && (
                <Form.Item
                  name="bilet_tutari"
                  label="Kişi başı bilet (₺, gidiş + dönüş)"
                  rules={[{ required: true, message: "Bilet tutarını girin" }]}
                >
                  <InputNumber min={0} precision={2} style={{ width: 200 }} />
                </Form.Item>
              )}
            </Space>
            <Space wrap align="start">
              <Form.Item name="diger_tutar" label="Diğer masraf (₺)">
                <InputNumber min={0} precision={2} style={{ width: 160 }} />
              </Form.Item>
              <Form.Item
                name="diger_notu"
                label="Diğer masraf açıklaması"
                dependencies={["diger_tutar"]}
                rules={[
                  ({ getFieldValue }) => ({
                    validator: (_, v) =>
                      (getFieldValue("diger_tutar") ?? 0) > 0 && !v?.trim()
                        ? Promise.reject(new Error("Açıklama yazın"))
                        : Promise.resolve(),
                  }),
                ]}
              >
                <Input maxLength={300} placeholder="Otoyol, köprü, otopark…" style={{ width: 360 }} />
              </Form.Item>
            </Space>
            <Form.Item name="notlar" label="Not">
              <Input.TextArea rows={2} maxLength={2000} />
            </Form.Item>
          </Form>

          <Typography.Title level={5} style={{ marginTop: 4 }}>
            Tahmini masraf
          </Typography.Title>
          {!girdi && (
            <Typography.Text type="secondary">
              Personel, il, tarih ve ulaşım seçilince hesaplanır.
            </Typography.Text>
          )}
          {hata && (
            <Alert
              type="warning"
              showIcon
              title={hata.eksikler.length ? "Tarife eksik, hesaplanamadı" : hata.mesaj}
              description={
                hata.eksikler.length ? (
                  <>
                    Maliyet sorumlusunun Servis Maliyeti › Harcırah tarifesi sekmesinden girmesi gerekiyor:
                    <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
                      {hata.eksikler.map((e) => (
                        <li key={e}>{e}</li>
                      ))}
                    </ul>
                  </>
                ) : undefined
              }
            />
          )}
          {girdi && sonuc && !hata && (
            <Spin spinning={hesap.isFetching}>
              <Descriptions
                size="small"
                column={{ xs: 1, sm: 3 }}
                style={{ marginBottom: 8 }}
                items={[
                  { key: "g", label: "İl grubu", children: sonuc.il_grubu },
                  { key: "s", label: "Süre", children: `${sonuc.gun} gün / ${sonuc.gece} gece` },
                  {
                    key: "k",
                    label: "Araç",
                    children:
                      sonuc.arac_km != null && sonuc.km_birim != null
                        ? `${sonuc.arac_km} km × ${tl(sonuc.km_birim)}`
                        : "—",
                  },
                ]}
              />
              <Table<KisiHesabi>
                rowKey="personel_id"
                size="small"
                pagination={false}
                dataSource={sonuc.kisiler}
                scroll={{ x: 640 }}
                columns={[
                  { title: "Personel", dataIndex: "personel" },
                  { title: "Kademe", dataIndex: "kademe_adi", width: 110 },
                  {
                    title: "Günlük",
                    align: "right",
                    render: (_, k) => (
                      <Typography.Text title={`${k.gun} gün × ${tl(k.gunluk_birim)}`}>
                        {tl(k.gunluk_toplam)}
                      </Typography.Text>
                    ),
                  },
                  {
                    title: "Konaklama",
                    align: "right",
                    render: (_, k) => (
                      <Typography.Text title={`${k.gece} gece × ${tl(k.konaklama_birim)}`}>
                        {tl(k.konaklama_toplam)}
                      </Typography.Text>
                    ),
                  },
                  { title: "Bilet", align: "right", render: (_, k) => tl(k.bilet) },
                  {
                    title: "Toplam",
                    align: "right",
                    render: (_, k) => <strong>{tl(k.toplam)}</strong>,
                  },
                ]}
              />
              <Descriptions
                size="small"
                bordered
                column={1}
                style={{ marginTop: 12, maxWidth: 360, marginLeft: "auto" }}
                items={[
                  { key: "1", label: "Günlük harcırah", children: tl(sonuc.ozet.gunluk) },
                  { key: "2", label: "Konaklama", children: tl(sonuc.ozet.konaklama) },
                  { key: "3", label: "Ulaşım", children: tl(sonuc.ozet.ulasim) },
                  { key: "4", label: "Diğer", children: tl(sonuc.ozet.diger) },
                  {
                    key: "5",
                    label: <strong>Toplam</strong>,
                    children: <strong>{tl(sonuc.ozet.toplam)}</strong>,
                  },
                ]}
              />
            </Spin>
          )}
        </>
      )}
    </Drawer>
  );
}
