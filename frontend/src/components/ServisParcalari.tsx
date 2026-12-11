/**
 * Servis işinin "Kullanılan Parçalar" bölümü — iş detayı, PB formu ve atölye
 * detayında AYNI bileşen (TS-133, E11-04/E11-14, E04-21).
 *
 * - Parça başına NET adet (çıkış − iade − ters kayıt) sunucudan gelir; ön yüz
 *   hesaplamaz.
 * - Maliyet sütunları yalnız sunucu `unit_cost`/`tutar` anahtarını gönderdiyse
 *   (maliyet.gor) gösterilir; anahtar yoksa sütun yoktur (0 gösterilmez).
 * - Çıkış ve parça talebi yalnız AÇIK işte; iade kapalı işte de serbest
 *   (yanlış çıkışın stoğa geri alınması). Ters kayıt `parca.yonet`.
 * - Eski PB "parça raporu" (`maintenance_part_reports`) AÇILMAZ: PB formundaki
 *   parça kullanımı da bu bileşenden, aynı defterden yazılır.
 *
 * Kullanım: `<ServisParcalari soId={so.id} />`.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Collapse,
  Empty,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Radio,
  Select,
  Space,
  Table,
  Tag,
  Typography,
} from "antd";
import dayjs from "dayjs";
import { useEffect, useState } from "react";

import {
  type IsParcaHareketi,
  type IsParcaOzeti,
  parcaApi,
  olcuBirimiAdi,
  parcaHatasi,
  SOKULEN_KARARLARI,
  type Sokulen,
  TALEP_DURUM_ADLARI,
  type Talep,
} from "../api/yedekParca";
import { useAuth } from "../auth/AuthContext";
import ParcaHareketPenceresi, { type ParcaHareketTuru, ParcaSecici } from "./ParcaHareketPenceresi";

const TALEP_RENGI: Record<string, string> = {
  ONAY_BEKLIYOR: "orange",
  ACIK: "gold",
  KARSILANDI: "green",
  REDDEDILDI: "red",
  IPTAL: "default",
};
const para = (v: number | null | undefined) =>
  v == null ? "—" : v.toLocaleString("tr-TR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const zaman = (v: string | null) => (v ? dayjs(v).format("DD.MM.YYYY HH:mm") : "—");

export interface ServisParcalariProps {
  soId: number;
  /** Kart başlığı (gömülü kullanımda değiştirilebilir). */
  baslik?: string;
  /** Yalnız görüntüleme (ör. salt okunur atölye görünümü). */
  saltOkunur?: boolean;
  /**
   * Atölye kartı (2026-12-11): çıkış ve talep yerine tek "Parça kullan"
   * penceresi — atölye deposundan hemen al ya da depodan iste.
   */
  atolye?: boolean;
}

export default function ServisParcalari({
  soId,
  baslik = "Kullanılan Parçalar",
  saltOkunur = false,
  atolye = false,
}: ServisParcalariProps) {
  const { yetkili } = useAuth();
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const [pencere, setPencere] = useState<ParcaHareketTuru | null>(null);
  const [talepAcik, setTalepAcik] = useState(false);
  const [kullanAcik, setKullanAcik] = useState(false);
  const [sokulenAcik, setSokulenAcik] = useState(false);
  const sokulenler = useQuery({
    queryKey: ["parca", "sokulen", soId],
    queryFn: () => parcaApi.sokulenler(soId),
    enabled: yetkili("parca.gor"),
  });
  const sokulenTeslim = useMutation({
    mutationFn: (id: number) => parcaApi.sokulenTeslim(id),
    onSuccess: async () => {
      message.success("Sökülen parça teslim alındı");
      await qc.invalidateQueries({ queryKey: ["parca"] });
    },
    onError: (e) => void message.error(parcaHatasi(e).mesaj),
  });

  const sorgu = useQuery({
    queryKey: ["parca", "is", soId],
    queryFn: () => parcaApi.isParcalari(soId),
    enabled: yetkili("servis.gor"),
  });

  const tazele = () => qc.invalidateQueries({ queryKey: ["parca"] });

  const talepIptal = useMutation({
    mutationFn: ({ id, neden }: { id: number; neden: string }) => parcaApi.talepIptal(id, neden),
    onSuccess: async () => {
      message.success("Talep iptal edildi");
      await tazele();
    },
    onError: (e) => void message.error(parcaHatasi(e).mesaj),
  });

  const tersKayit = useMutation({
    mutationFn: ({ id, gerekce }: { id: number; gerekce: string }) => parcaApi.tersKayit(id, gerekce),
    onSuccess: async () => {
      message.success("Ters kayıt yazıldı");
      await tazele();
    },
    onError: (e) => void message.error(parcaHatasi(e).mesaj),
  });

  if (!yetkili("servis.gor")) return null;
  const veri = sorgu.data;
  const maliyetli = (veri?.ozet ?? []).some((o) => "tutar" in o);
  const kullanabilir = !saltOkunur && yetkili("parca.kullan");
  const yonetebilir = !saltOkunur && yetkili("parca.yonet");
  const iadeSecenekleri = (veri?.ozet ?? [])
    .filter((o) => o.net > 0)
    .map((o) => ({ value: o.product_id, label: `${o.kod} — ${o.ad} (net ${o.net} ${olcuBirimiAdi(o.birim)})` }));

  const gerekceSor = (baslikMetni: string, onay: (metin: string) => void) => {
    let metin = "";
    modal.confirm({
      title: baslikMetni,
      content: (
        <Input.TextArea
          rows={2}
          maxLength={300}
          placeholder="Gerekçe (en az 3 karakter)"
          onChange={(e) => {
            metin = e.target.value;
          }}
        />
      ),
      okText: "Onayla",
      cancelText: "Vazgeç",
      onOk: () => {
        if (metin.trim().length < 3) {
          message.error("Gerekçe en az 3 karakter olmalı");
          return Promise.reject(new Error("gerekçe"));
        }
        onay(metin.trim());
        return Promise.resolve();
      },
    });
  };

  const ozetSutunlari = [
    { title: "Kod", dataIndex: "kod", key: "kod" },
    { title: "Parça", dataIndex: "ad", key: "ad" },
    {
      title: "Net adet",
      key: "net",
      align: "right" as const,
      render: (_: unknown, o: IsParcaOzeti) => `${o.net} ${olcuBirimiAdi(o.birim)}`,
    },
    ...(maliyetli
      ? [
          {
            title: "Tutar",
            key: "tutar",
            align: "right" as const,
            render: (_: unknown, o: IsParcaOzeti) => (
              <Space size={4}>
                {para(o.tutar)}
                {o.maliyet_eksik && <Tag color="orange">Maliyet eksik</Tag>}
              </Space>
            ),
          },
        ]
      : []),
  ];

  const hareketSutunlari = [
    { title: "Tarih", key: "t", render: (_: unknown, h: IsParcaHareketi) => zaman(h.created_at) },
    { title: "Tür", dataIndex: "tur_adi", key: "tur" },
    { title: "Parça", key: "p", render: (_: unknown, h: IsParcaHareketi) => `${h.kod} — ${h.ad}` },
    { title: "Depo", dataIndex: "depo_adi", key: "d" },
    {
      title: "Adet",
      key: "a",
      align: "right" as const,
      // Defterde çıkış eksi yazılır; işe göre okunur olsun diye işaret çevrilir.
      render: (_: unknown, h: IsParcaHareketi) => -h.adet,
    },
    ...(maliyetli
      ? [
          {
            title: "Birim maliyet",
            key: "m",
            align: "right" as const,
            render: (_: unknown, h: IsParcaHareketi) => para(h.unit_cost),
          },
        ]
      : []),
    { title: "Kullanıcı", dataIndex: "kullanici", key: "k" },
    {
      title: "Fiş",
      key: "fis",
      render: (_: unknown, h: IsParcaHareketi) =>
        h.tur === "TERS_KAYIT" ? null : (
          <a href={parcaApi.fisYolu(h.id)} target="_blank" rel="noreferrer">
            PDF
          </a>
        ),
    },
    ...(yonetebilir
      ? [
          {
            title: "",
            key: "islem",
            render: (_: unknown, h: IsParcaHareketi) =>
              h.tur !== "TERS_KAYIT" && !h.ters_kaydi_var ? (
                <Button
                  size="small"
                  type="link"
                  onClick={() => gerekceSor("Ters kayıt", (g) => tersKayit.mutate({ id: h.id, gerekce: g }))}
                >
                  Ters kayıt
                </Button>
              ) : h.ters_kaydi_var ? (
                <Tag>Ters kaydı var</Tag>
              ) : null,
          },
        ]
      : []),
  ];

  return (
    <Card
      size="small"
      title={baslik}
      loading={sorgu.isLoading}
      extra={
        kullanabilir && veri ? (
          <Space wrap>
            {atolye && veri.acik && (
              <Button type="primary" size="small" onClick={() => setKullanAcik(true)}>
                Parça kullan
              </Button>
            )}
            {!atolye && veri.acik && (
              <Button type="primary" size="small" onClick={() => setPencere("CIKIS")}>
                Parça çıkışı
              </Button>
            )}
            {iadeSecenekleri.length > 0 && (
              <Button size="small" onClick={() => setPencere("IADE")}>
                İade
              </Button>
            )}
            {!atolye && veri.acik && (
              <Button size="small" onClick={() => setTalepAcik(true)}>
                Parça talebi
              </Button>
            )}
            <Button size="small" onClick={() => setSokulenAcik(true)}>
              Sökülen parça
            </Button>
          </Space>
        ) : null
      }
    >
      {sorgu.isError && <Alert type="error" showIcon message={parcaHatasi(sorgu.error).mesaj} />}
      {veri && !veri.acik && kullanabilir && (
        <Typography.Text type="secondary">
          İş kapalı: yeni parça çıkışı ve talep yapılamaz; yanlış çıkış iade ile geri alınabilir.
        </Typography.Text>
      )}
      {veri && (
        <Space orientation="vertical" size={12} style={{ width: "100%" }}>
          {veri.ozet.length === 0 ? (
            <Empty description="Bu işte kullanılan parça yok" image={Empty.PRESENTED_IMAGE_SIMPLE} />
          ) : (
            <Table<IsParcaOzeti>
              size="small"
              rowKey="product_id"
              pagination={false}
              dataSource={veri.ozet}
              columns={ozetSutunlari}
              scroll={{ x: true }}
            />
          )}
          {veri.talepler.length > 0 && (
            <Table<Talep>
              size="small"
              rowKey="id"
              pagination={false}
              dataSource={veri.talepler}
              scroll={{ x: true }}
              title={() => "Parça talepleri"}
              columns={[
                { title: "Parça", key: "p", render: (_, t) => `${t.kod} — ${t.ad}` },
                { title: "Adet", dataIndex: "adet", key: "a", align: "right" },
                {
                  title: "Durum",
                  key: "d",
                  render: (_, t) => (
                    <Space size={4}>
                      <Tag color={TALEP_RENGI[t.durum]}>{TALEP_DURUM_ADLARI[t.durum] ?? t.durum}</Tag>
                      {t.beklemeye_bagli && (t.durum === "ACIK" || t.durum === "ONAY_BEKLIYOR") && (
                        <Tag color="blue">İş bekliyor</Tag>
                      )}
                    </Space>
                  ),
                },
                { title: "Tarih", key: "z", render: (_, t) => zaman(t.created_at) },
                ...(kullanabilir
                  ? [
                      {
                        title: "",
                        key: "i",
                        render: (_: unknown, t: Talep) =>
                          t.durum === "ACIK" || t.durum === "ONAY_BEKLIYOR" ? (
                            <Popconfirm
                              title="Talep iptal edilsin mi?"
                              okText="İptal et"
                              cancelText="Vazgeç"
                              onConfirm={() => talepIptal.mutate({ id: t.id, neden: "Kullanıcı iptal etti" })}
                            >
                              <Button size="small" type="link" danger>
                                İptal
                              </Button>
                            </Popconfirm>
                          ) : (
                            (t.red_nedeni ?? t.iptal_nedeni ?? null)
                          ),
                      },
                    ]
                  : []),
              ]}
            />
          )}
          {(sokulenler.data ?? []).length > 0 && (
            <Table<Sokulen>
              size="small"
              rowKey="id"
              pagination={false}
              dataSource={sokulenler.data}
              scroll={{ x: true }}
              title={() => "Sökülen parçalar"}
              columns={[
                { title: "Parça", key: "p", render: (_, r) => (r.kod ? `${r.kod} — ${r.ad}` : r.tanim) },
                { title: "Seri No", key: "s", render: (_, r) => <span className="mono">{r.seri_no ?? "—"}</span> },
                { title: "Adet", dataIndex: "adet", key: "a", align: "right" },
                {
                  title: "Karar",
                  key: "k",
                  render: (_, r) => (
                    <Space size={4}>
                      <Tag color={r.karar === "MUSTERIDE" ? "default" : r.karar === "IADE_HURDA" ? "red" : "blue"}>
                        {r.karar_adi}
                      </Tag>
                      {r.depo_adi && <span>{r.depo_adi}</span>}
                      {r.karar !== "MUSTERIDE" &&
                        (r.teslim_alindi ? (
                          <Tag color="green">Depo teslim aldı</Tag>
                        ) : yonetebilir ? (
                          <Button size="small" type="link" onClick={() => sokulenTeslim.mutate(r.id)}>
                            Teslim al
                          </Button>
                        ) : (
                          <Tag>Depoda bekleniyor</Tag>
                        ))}
                    </Space>
                  ),
                },
              ]}
            />
          )}
          {veri.hareketler.length > 0 && (
            <Collapse
              size="small"
              items={[
                {
                  key: "h",
                  label: `Hareket geçmişi (${veri.hareketler.length})`,
                  children: (
                    <Table<IsParcaHareketi>
                      size="small"
                      rowKey="id"
                      pagination={false}
                      dataSource={veri.hareketler}
                      columns={hareketSutunlari}
                      scroll={{ x: true }}
                    />
                  ),
                },
              ]}
            />
          )}
        </Space>
      )}
      <ParcaHareketPenceresi
        tur={pencere}
        onKapat={() => setPencere(null)}
        soId={soId}
        soNo={veri?.so_no}
        birim={veri?.is_birimi}
        parcaSecenekleri={iadeSecenekleri}
      />
      {atolye && <ParcaKullanPenceresi acik={kullanAcik} soId={soId} onKapat={() => setKullanAcik(false)} />}
      <TalepPenceresi acik={talepAcik} soId={soId} birim={veri?.is_birimi} onKapat={() => setTalepAcik(false)} />
      <SokulenPenceresi
        acik={sokulenAcik}
        soId={soId}
        birim={veri?.is_birimi}
        onKapat={() => setSokulenAcik(false)}
      />
    </Card>
  );
}

/**
 * S5.2 sökülen parça penceresi: parça (katalogdan) ya da serbest tanım, seri no,
 * adet ve ZORUNLU karar (depoya iade tamir/hurda ya da müşteride kaldı).
 * İadede işin biriminin deposu seçilir (tek depo varsa kendiliğinden).
 */
export function SokulenPenceresi({
  acik,
  soId,
  birim,
  onKapat,
}: {
  acik: boolean;
  soId: number;
  birim?: string | null;
  onKapat: () => void;
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{
    product_id?: number;
    tanim?: string;
    seri_no?: string;
    adet: number;
    karar?: string;
    depo_id?: number;
    notes?: string;
  }>();
  const [hata, setHata] = useState<string | null>(null);
  const karar = Form.useWatch("karar", form);
  const depolar = useQuery({
    queryKey: ["parca", "depolar", false],
    queryFn: () => parcaApi.depolar(false),
    enabled: acik,
  });
  const iadeDepolari = (depolar.data ?? []).filter(
    (d) => d.location_type !== "TEKNISYEN" && (!birim || d.birim === birim),
  );
  const kaydet = useMutation({
    mutationFn: (d: {
      product_id?: number;
      tanim?: string;
      seri_no?: string;
      adet: number;
      karar?: string;
      depo_id?: number;
      notes?: string;
    }) =>
      parcaApi.sokulenEkle({
        service_order_id: soId,
        karar: d.karar!,
        adet: d.adet,
        product_id: d.product_id ?? null,
        tanim: d.tanim?.trim() || null,
        seri_no: d.seri_no?.trim() || null,
        depo_id:
          d.karar === "MUSTERIDE" ? null : (d.depo_id ?? (iadeDepolari.length === 1 ? iadeDepolari[0].id : null)),
        notes: d.notes?.trim() || null,
      }),
    onSuccess: async () => {
      message.success("Sökülen parça işe yazıldı");
      await qc.invalidateQueries({ queryKey: ["parca"] });
      form.resetFields();
      setHata(null);
      onKapat();
    },
    onError: (e) => setHata(parcaHatasi(e).mesaj),
  });
  return (
    <Modal
      open={acik}
      title="Sökülen parça"
      onCancel={() => {
        setHata(null);
        onKapat();
      }}
      onOk={() => form.submit()}
      okText="Kaydet"
      cancelText="Vazgeç"
      confirmLoading={kaydet.isPending}
      destroyOnHidden
    >
      {hata && <Alert type="error" showIcon message={hata} style={{ marginBottom: 12 }} />}
      <Form form={form} layout="vertical" initialValues={{ adet: 1 }} onFinish={(d) => kaydet.mutate(d)}>
        <Form.Item name="product_id" label="Parça (katalogda varsa)">
          <ParcaSecici />
        </Form.Item>
        <Form.Item name="tanim" label="Tanım (katalogda yoksa)" rules={[{ max: 160 }]}>
          <Input maxLength={160} placeholder="Ör. arızalı güç kartı" />
        </Form.Item>
        <Form.Item name="seri_no" label="Seri No" rules={[{ max: 80 }]}>
          <Input maxLength={80} className="mono" />
        </Form.Item>
        <Form.Item name="adet" label="Adet" rules={[{ required: true }]}>
          <InputNumber min={1} max={1_000_000} precision={0} />
        </Form.Item>
        <Form.Item name="karar" label="Parça ne oldu?" rules={[{ required: true, message: "Seçim zorunlu" }]}>
          <Radio.Group options={SOKULEN_KARARLARI} />
        </Form.Item>
        {karar && karar !== "MUSTERIDE" && iadeDepolari.length > 1 && (
          <Form.Item name="depo_id" label="İade deposu" rules={[{ required: true, message: "Depo seçin" }]}>
            <Select options={iadeDepolari.map((d) => ({ value: d.id, label: d.name }))} />
          </Form.Item>
        )}
        <Form.Item name="notes" label="Not" rules={[{ max: 500 }]}>
          <Input.TextArea rows={2} maxLength={500} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

/**
 * Parça talebi penceresi (iş ayrıntısı ve mobil sonuç akışı).
 *
 * 2026-11-09 amir onayı: talep işin biriminin deposuna gider ve şefin onayına
 * düşer. Birimde tek depo varsa depo alanı çizilmez (sunucu o depoyu seçer);
 * birden çoksa tek seçim istenir. Araç depoları listelenmez.
 */
/**
 * Atölye "Parça kullan" (2026-12-11 kullanıcı isteği): parça seçilince işin
 * biriminin atölye (servis) deposundaki ve ana depolardaki adedi görünür.
 * - "Atölye deposundan al": stok yeterliyse hemen işe çıkış.
 * - "Depodan iste": atölye deposuna parça talebi (amir onayı → depocu teslim;
 *   atölyede yoksa depocu ana depodan getirerek teslim eder). İş isteğe bağlı
 *   "Parça bekliyor"a alınır, teslimde kendiliğinden Onarımda'ya döner.
 */
export function ParcaKullanPenceresi({
  acik,
  soId,
  onKapat,
}: {
  acik: boolean;
  soId: number;
  onKapat: () => void;
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{
    product_id: number;
    adet: number;
    kaynak: "ATOLYE" | "DEPO";
    isi_beklet?: boolean;
    notes?: string;
  }>();
  const [hata, setHata] = useState<string | null>(null);
  const urunId = Form.useWatch("product_id", form);
  const adet = Form.useWatch("adet", form) ?? 1;
  const kaynak = Form.useWatch("kaynak", form);
  const stok = useQuery({
    queryKey: ["parca", "is-stok", soId, urunId],
    queryFn: () => parcaApi.isParcaStogu(soId, urunId!),
    enabled: acik && !!urunId,
  });
  const atolyeDeposu = (stok.data?.atolye_depolari ?? []).slice().sort((a, b) => b.adet - a.adet)[0];
  const atolyedeVar = !!atolyeDeposu && atolyeDeposu.adet >= adet;
  const anaToplam = (stok.data?.ana_depolar ?? []).reduce((t, d) => t + Math.max(d.adet, 0), 0);

  const kaydet = useMutation({
    mutationFn: async (d: { product_id: number; adet: number; kaynak: string; isi_beklet?: boolean; notes?: string }) => {
      if (!atolyeDeposu) throw new Error("Bu birimin atölye deposu tanımlı değil");
      if (d.kaynak === "ATOLYE") {
        await parcaApi.cikis({
          service_order_id: soId,
          depo_id: atolyeDeposu.id,
          notes: d.notes?.trim() || null,
          satirlar: [{ product_id: d.product_id, adet: d.adet }],
        });
        return "Parça atölye deposundan işe çıkıldı";
      }
      const t = await parcaApi.talepAc({
        service_order_id: soId,
        product_id: d.product_id,
        adet: d.adet,
        depo_id: atolyeDeposu.id,
        isi_beklet: d.isi_beklet,
        notes: d.notes?.trim() || null,
      });
      return t.durum === "ONAY_BEKLIYOR"
        ? "Talep amir onayına gönderildi; onaylanınca depo hazırlayıp teslim edecek"
        : "Talep depoya iletildi";
    },
    onSuccess: async (mesaj) => {
      message.success(mesaj);
      await qc.invalidateQueries({ queryKey: ["parca"] });
      await qc.invalidateQueries({ queryKey: ["atolye-detay", soId] });
      form.resetFields();
      setHata(null);
      onKapat();
    },
    onError: (e) => setHata(parcaHatasi(e).mesaj),
  });
  // Atölye deposunda yetmiyorsa seçenek kendiliğinden "Depodan iste" olur.
  useEffect(() => {
    if (stok.data && !atolyedeVar && form.getFieldValue("kaynak") === "ATOLYE") {
      form.setFieldValue("kaynak", "DEPO");
    }
  }, [stok.data, atolyedeVar, form]);

  return (
    <Modal
      open={acik}
      title="Parça kullan"
      onCancel={() => {
        setHata(null);
        onKapat();
      }}
      onOk={() => form.submit()}
      okText={kaynak === "DEPO" ? "Depodan iste" : "Atölye deposundan al"}
      cancelText="Vazgeç"
      confirmLoading={kaydet.isPending}
      destroyOnHidden
    >
      {hata && <Alert type="error" showIcon message={hata} style={{ marginBottom: 12 }} />}
      <Form
        form={form}
        layout="vertical"
        initialValues={{ adet: 1, kaynak: "ATOLYE", isi_beklet: true }}
        onFinish={(d) => kaydet.mutate(d)}
      >
        <Form.Item name="product_id" label="Parça" rules={[{ required: true, message: "Parça seçin" }]}>
          <ParcaSecici />
        </Form.Item>
        <Form.Item name="adet" label="Adet" rules={[{ required: true }]}>
          <InputNumber min={1} max={1_000_000} precision={0} />
        </Form.Item>
        {urunId && stok.data && (
          <Alert
            style={{ marginBottom: 12 }}
            type={atolyedeVar ? "success" : "warning"}
            showIcon
            message={
              atolyeDeposu
                ? `${atolyeDeposu.ad}: ${atolyeDeposu.adet} adet`
                : "Bu birimin atölye deposu tanımlı değil"
            }
            description={
              stok.data.ana_depolar.length > 0
                ? `Ana depo: ${stok.data.ana_depolar.map((d) => `${d.ad} ${Math.max(d.adet, 0)}`).join(", ")}` +
                  (atolyedeVar ? "" : anaToplam >= adet ? " — depodan isteyin, depo ana depodan getirir." : "")
                : undefined
            }
          />
        )}
        <Form.Item name="kaynak" label="Parça nereden?">
          <Radio.Group>
            <Space orientation="vertical">
              <Radio value="ATOLYE" disabled={!!urunId && !!stok.data && !atolyedeVar}>
                Atölye deposundan al (hemen işe çıkılır)
              </Radio>
              <Radio value="DEPO">Depodan iste (talep depoya gider, depo teslim eder)</Radio>
            </Space>
          </Radio.Group>
        </Form.Item>
        {kaynak === "DEPO" && (
          <Form.Item name="isi_beklet" valuePropName="checked">
            <Checkbox>İşi "Parça bekliyor"a al (parça teslim edilince Onarımda'ya döner)</Checkbox>
          </Form.Item>
        )}
        <Form.Item name="notes" label="Not" rules={[{ max: 300 }]}>
          <Input.TextArea rows={2} maxLength={300} />
        </Form.Item>
      </Form>
    </Modal>
  );
}

export function TalepPenceresi({
  acik,
  soId,
  birim,
  onKapat,
}: {
  acik: boolean;
  soId: number;
  /** İşin birimi; yalnız bu birimin depoları sunulur. */
  birim?: string | null;
  onKapat: () => void;
}) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{
    product_id: number;
    adet: number;
    notes?: string;
    isi_beklet?: boolean;
    depo_id?: number;
  }>();
  const [hata, setHata] = useState<string | null>(null);
  const depolar = useQuery({
    queryKey: ["parca", "depolar", false],
    queryFn: () => parcaApi.depolar(false),
    enabled: acik,
  });
  const talepDepolari = (depolar.data ?? []).filter(
    (d) => d.location_type !== "TEKNISYEN" && (!birim || d.birim === birim),
  );
  const kaydet = useMutation({
    mutationFn: (d: { product_id: number; adet: number; notes?: string; isi_beklet?: boolean; depo_id?: number }) =>
      parcaApi.talepAc({ service_order_id: soId, ...d, notes: d.notes?.trim() || null }),
    onSuccess: async (t) => {
      message.success(
        t.durum === "ONAY_BEKLIYOR" ? "Parça talebi amirinizin onayına gönderildi" : "Parça talebi depoya iletildi",
      );
      await qc.invalidateQueries({ queryKey: ["parca"] });
      // MALZEME beklemesi açılmış olabilir: iş detayı da tazelensin.
      for (const k of ["servis-is", "servis-is-gecmis", "servis-is-bekleme"]) {
        await qc.invalidateQueries({ queryKey: [k, soId] });
      }
      form.resetFields();
      onKapat();
    },
    onError: (e) => setHata(parcaHatasi(e).mesaj),
  });
  return (
    <Modal
      open={acik}
      title="Parça talebi"
      onCancel={() => {
        setHata(null);
        onKapat();
      }}
      onOk={() => form.submit()}
      okText="Talep aç"
      cancelText="Vazgeç"
      confirmLoading={kaydet.isPending}
      destroyOnHidden
    >
      {hata && <Alert type="error" showIcon message={hata} style={{ marginBottom: 12 }} />}
      <Typography.Paragraph type="secondary" style={{ marginBottom: 12 }}>
        Talep amirinizin onayına gider; onaylanınca depo hazırlar ve işe teslim eder.
      </Typography.Paragraph>
      <Form form={form} layout="vertical" initialValues={{ adet: 1 }} onFinish={(d) => kaydet.mutate(d)}>
        <Form.Item name="product_id" label="Parça" rules={[{ required: true, message: "Parça seçin" }]}>
          <ParcaSecici />
        </Form.Item>
        {talepDepolari.length > 1 && (
          <Form.Item name="depo_id" label="Depo" rules={[{ required: true, message: "Depo seçin" }]}>
            <Select options={talepDepolari.map((d) => ({ value: d.id, label: d.name }))} />
          </Form.Item>
        )}
        <Form.Item name="adet" label="Adet" rules={[{ required: true }]}>
          <InputNumber min={1} max={1_000_000} precision={0} />
        </Form.Item>
        <Form.Item name="notes" label="Not" rules={[{ max: 500 }]}>
          <Input.TextArea rows={2} maxLength={500} />
        </Form.Item>
        <Form.Item name="isi_beklet" valuePropName="checked">
          <Checkbox>İşi "Malzeme bekleniyor" durumuna al (parça gelince bekleme kendiliğinden biter)</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
  );
}
