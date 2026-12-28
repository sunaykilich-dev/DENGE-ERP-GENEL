/**
 * İnsan Kaynakları › Mesai Bildirimleri (2026-12-28).
 *
 * - Herkes kendi savunma dosyasını görür ve yanıtlar.
 * - İK (`pdks.yonet`): geç kalanlar, savunma işlemleri, mesajlar, ayarlar.
 * - Genel Müdür (`savunma.fesih_onay`): onayına gelen dosyalar.
 */
import { DeleteOutlined, PrinterOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, DatePicker, Descriptions, Divider, Drawer, Empty, Form, Input, InputNumber, Popconfirm, Select, Space, Switch, Table, Tabs, Tag, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useState, type ReactNode } from "react";

import type { ApiError } from "../api/client";
import { mesaiBildirimApi as mb, type AyOzeti, type GecGun, type MesaiAyarlari, type Savunma, type SavunmaDurumu } from "../api/mesaiBildirim";
import { pdksApi } from "../api/pdks";
import { useAuth } from "../auth/AuthContext";
import SaatAlani from "../components/SaatAlani";
import WhatsappMesajlari from "../components/WhatsappMesajlari";

const { Text, Paragraph } = Typography;

const DURUM_RENGI: Record<SavunmaDurumu, string> = {
  BEKLIYOR: "orange",
  VERILDI: "blue",
  IMTINA: "red",
  GM_ONAYINDA: "purple",
  FESIH_ONAYLANDI: "red",
  KAPATILDI: "default",
};

const tarih = (v: string) => dayjs(v).format("DD.MM.YYYY");

function GecGunListesi({ gunler }: { gunler: GecGun[] }) {
  return (
    <Space wrap size={4}>
      {gunler.map((g) => (
        <Tag key={g.gun}>
          {dayjs(g.gun).format("DD.MM ddd")} · {g.giris} · {g.dk} dk
        </Tag>
      ))}
    </Space>
  );
}

function SavunmaDosyasi({ dosya, onKapat }: { dosya: Savunma; onKapat: () => void }) {
  const { message, modal } = App.useApp();
  const { yetkili } = useAuth();
  const qc = useQueryClient();
  const [metin, setMetin] = useState("");
  const [notu, setNotu] = useState("");
  const [teblig, setTeblig] = useState<Dayjs | null>(null);
  const islem = useMutation({
    mutationFn: ({ ad, govde }: { ad: string; govde?: object }) =>
      mb.savunmaIslem(dosya.id, ad, { version: dosya.version, ...govde }),
    onSuccess: (_, v) => {
      setNotu("");
      setMetin("");
      if (v.ad !== "goruldu") message.success("Kaydedildi");
      void qc.invalidateQueries({ queryKey: ["savunmalar"] });
    },
    onError: (e: ApiError) => {
      message.error(e.message);
      void qc.invalidateQueries({ queryKey: ["savunmalar"] });
    },
  });
  const { mutate } = islem;
  const ilkAcilis = dosya.kendi && dosya.durum === "BEKLIYOR";
  useEffect(() => {
    if (ilkAcilis) mutate({ ad: "goruldu" });
  }, [ilkAcilis, dosya.id, mutate]);

  const ik = yetkili("pdks.yonet") && !dosya.kendi;
  const gm = yetkili("savunma.fesih_onay") && !dosya.kendi && dosya.durum === "GM_ONAYINDA";
  const acik = ["BEKLIYOR", "VERILDI", "IMTINA"].includes(dosya.durum);
  const yazabilir = dosya.kendi ? dosya.durum === "BEKLIYOR" : ik && ["BEKLIYOR", "IMTINA"].includes(dosya.durum);
  const yaz = (tur: "talep" | "imtina") => window.open(mb.yaziYolu(dosya.id, tur), "_blank");

  return (
    <Drawer open width={640} onClose={onKapat} title={`${dosya.ad} · ${dosya.donem_adi}`}>
      <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
        <Descriptions
          size="small"
          column={1}
          bordered
          items={[
            { key: "d", label: "Durum", children: <Tag color={DURUM_RENGI[dosya.durum]}>{dosya.durum_adi}</Tag> },
            { key: "s", label: "Son gün", children: tarih(dosya.son_tarih) },
            { key: "g", label: "Geç kalınan günler", children: <GecGunListesi gunler={dosya.gec_gunler} /> },
            {
              key: "t",
              label: "İmzalı tebliğ",
              children: dosya.teblig_tarihi ? tarih(dosya.teblig_tarihi) : <Text type="secondary">Girilmedi</Text>,
            },
            ...(dosya.goruldu_at
              ? [{ key: "o", label: "ERP'de açıldı", children: dayjs(dosya.goruldu_at).format("DD.MM.YYYY HH:mm") }]
              : []),
            ...(dosya.ik_notu ? [{ key: "i", label: "İK notu", children: dosya.ik_notu }] : []),
            ...(dosya.gm_karar_at
              ? [
                  {
                    key: "k",
                    label: "Genel Müdür kararı",
                    children: `${dosya.gm_karar_veren ?? "—"}, ${tarih(dosya.gm_karar_at)}${dosya.gm_notu ? ` · ${dosya.gm_notu}` : ""}`,
                  },
                ]
              : []),
          ]}
        />
        {dosya.ulasti === false && dosya.durum === "BEKLIYOR" && (
          <Alert
            type="warning"
            showIcon
            title="Haber kişiye ulaşmadı"
            description="WhatsApp mesajı gitmedi ve yazı ERP'de açılmadı. Yazıyı imza karşılığı teslim edip tebliğ tarihini girin; aksi halde süre dolsa da savunma verilmemiş sayılmaz."
          />
        )}
        <Card
          size="small"
          title="Savunma talebi"
          extra={
            <Button size="small" icon={<PrinterOutlined />} onClick={() => yaz("talep")}>
              Yazdır
            </Button>
          }
        >
          <Paragraph style={{ whiteSpace: "pre-line", marginBottom: 0 }}>{dosya.talep_metni}</Paragraph>
        </Card>
        {dosya.savunma_metni && (
          <Card size="small" title={`Savunma${dosya.savunma_at ? ` · ${dayjs(dosya.savunma_at).format("DD.MM.YYYY HH:mm")}` : ""}`}>
            <Paragraph style={{ whiteSpace: "pre-line", marginBottom: 0 }}>{dosya.savunma_metni}</Paragraph>
          </Card>
        )}
        {dosya.imtina_metni && (
          <Card
            size="small"
            title="Savunma verilmediğine dair yazı"
            extra={
              <Button size="small" icon={<PrinterOutlined />} onClick={() => yaz("imtina")}>
                Yazdır
              </Button>
            }
          >
            <Paragraph style={{ whiteSpace: "pre-line", marginBottom: 0 }}>{dosya.imtina_metni}</Paragraph>
          </Card>
        )}
        {yazabilir && (
          <Card size="small" title={dosya.kendi ? "Savunmanız" : "Kâğıtla gelen savunmayı işle"}>
            <Input.TextArea
              rows={6}
              maxLength={10000}
              value={metin}
              onChange={(e) => setMetin(e.target.value)}
              placeholder="Geç kalma nedenlerinizi yazın"
              aria-label="Savunma metni"
            />
            <Popconfirm title="Savunma gönderilsin mi? Sonradan değiştirilemez." onConfirm={() => mutate({ ad: "yanit", govde: { metin } })}>
              <Button type="primary" style={{ marginTop: 8 }} disabled={metin.trim().length < 10} loading={islem.isPending}>
                {dosya.kendi ? "Savunmayı gönder" : "Savunmayı kaydet"}
              </Button>
            </Popconfirm>
          </Card>
        )}
        {ik && acik && (
          <Card size="small" title="İnsan Kaynakları işlemleri">
            <Space orientation="vertical" style={{ width: "100%" }}>
              <Space wrap>
                <DatePicker
                  format="DD.MM.YYYY"
                  value={teblig}
                  onChange={setTeblig}
                  placeholder="Tebliğ tarihi"
                  disabledDate={(d) => d.isAfter(dayjs(), "day") || d.isBefore(dayjs(dosya.gonderildi_at), "day")}
                />
                <Button disabled={!teblig} onClick={() => mutate({ ad: "teblig", govde: { tarih: teblig?.format("YYYY-MM-DD") } })}>
                  İmzalı tebliği kaydet
                </Button>
                {dosya.durum !== "VERILDI" && <Button onClick={() => mutate({ ad: "sure-uzat", govde: { gun: 2 } })}>Süreyi 2 iş günü uzat</Button>}
              </Space>
              <Input.TextArea rows={2} maxLength={2000} value={notu} onChange={(e) => setNotu(e.target.value)} placeholder="Sonuç notu ya da gerekçe" />
              <Space wrap>
                <Button disabled={notu.trim().length < 3} onClick={() => mutate({ ad: "kapat", govde: { notu } })}>
                  Dosyayı kapat
                </Button>
                {dosya.durum !== "BEKLIYOR" && (
                  <Button
                    danger
                    disabled={notu.trim().length < 3 || !dosya.teblig_tarihi}
                    title={dosya.teblig_tarihi ? undefined : "Önce imzalı tebliğ tarihini girin"}
                    onClick={() => mutate({ ad: "gm-gonder", govde: { notu } })}
                  >
                    Fesih için Genel Müdür'e gönder
                  </Button>
                )}
              </Space>
            </Space>
          </Card>
        )}
        {gm && (
          <Card size="small" title="Genel Müdür kararı">
            <Paragraph type="secondary">
              Onay yalnız kararı kaydeder. İşten çıkış, fesih bildirimiyle birlikte İnsan Kaynakları tarafından Personel ekranından yapılır.
            </Paragraph>
            <Input.TextArea rows={2} maxLength={2000} value={notu} onChange={(e) => setNotu(e.target.value)} placeholder="Not (ret için zorunlu)" />
            <Space style={{ marginTop: 8 }}>
              <Button
                type="primary"
                danger
                onClick={() =>
                  modal.confirm({
                    title: `${dosya.ad} için fesih onaylansın mı?`,
                    content: "Bu karar geri alınamaz.",
                    okText: "Feshi onayla",
                    cancelText: "Vazgeç",
                    onOk: () => mutate({ ad: "gm-karar", govde: { onay: true, notu } }),
                  })
                }
              >
                Feshi onayla
              </Button>
              <Button disabled={notu.trim().length < 3} onClick={() => mutate({ ad: "gm-karar", govde: { onay: false, notu } })}>
                Reddet
              </Button>
            </Space>
          </Card>
        )}
      </Space>
    </Drawer>
  );
}

function Savunmalar({ yalnizKendi }: { yalnizKendi: boolean }) {
  const [acikId, setAcikId] = useState<number | null>(null);
  const veri = useQuery({ queryKey: ["savunmalar"], queryFn: mb.savunmalar });
  const acik = veri.data?.find((s) => s.id === acikId);
  return (
    <>
      {/* Telefonda tablo düğmesi ekran dışında kalıyor; bekleyen dosya üstte durur. */}
      {(veri.data ?? [])
        .filter((s) => s.kendi && s.durum === "BEKLIYOR")
        .map((s) => (
          <Alert
            key={s.id}
            type="warning"
            showIcon
            style={{ marginBottom: 12 }}
            title={`${s.donem_adi} için savunmanız bekleniyor`}
            description={
              <Space orientation="vertical">
                <span>Son gün: {tarih(s.son_tarih)}</span>
                <Button type="primary" onClick={() => setAcikId(s.id)}>
                  Oku ve yanıtla
                </Button>
              </Space>
            }
          />
        ))}
      <Table<Savunma>
        size="small"
        rowKey="id"
        loading={veri.isLoading}
        dataSource={veri.data ?? []}
        pagination={{ pageSize: 25, hideOnSinglePage: true }}
        scroll={{ x: 560 }}
        locale={{ emptyText: <Empty description={yalnizKendi ? "Sizden istenen bir savunma yok" : "Savunma dosyası yok"} /> }}
        columns={[
          { title: "Personel", dataIndex: "ad" },
          { title: "Dönem", dataIndex: "donem_adi" },
          { title: "Geç gün", key: "g", align: "right", render: (_, r) => r.gec_gunler.length },
          { title: "Son gün", dataIndex: "son_tarih", render: tarih },
          {
            title: "Durum",
            key: "d",
            render: (_, r) => (
              <Space size={4} wrap>
                <Tag color={DURUM_RENGI[r.durum]}>{r.durum_adi}</Tag>
                {r.ulasti === false && r.durum === "BEKLIYOR" && <Tag color="gold">Haber ulaşmadı</Tag>}
              </Space>
            ),
          },
          {
            title: "",
            key: "x",
            align: "right",
            render: (_, r) => (
              <Button size="small" onClick={() => setAcikId(r.id)}>
                Aç
              </Button>
            ),
          },
        ]}
      />
      {acik && <SavunmaDosyasi key={acik.id} dosya={acik} onKapat={() => setAcikId(null)} />}
    </>
  );
}

function GecKalanlar() {
  const [ay, setAy] = useState<Dayjs>(dayjs());
  const veri = useQuery({ queryKey: ["mesai-ay", ay.year(), ay.month() + 1], queryFn: () => mb.ay(ay.year(), ay.month() + 1) });
  const d = veri.data;
  const adlar = (l: { ad: string }[]) => l.map((k) => k.ad).join(", ");
  return (
    <Space orientation="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <DatePicker picker="month" format="MMMM YYYY" allowClear={false} value={ay} onChange={(v) => v && setAy(v)} disabledDate={(v) => v.isAfter(dayjs(), "month")} />
        {d && <Text type="secondary">{d.takip_edilen} kişi takip ediliyor</Text>}
      </Space>
      {d && d.numarasiz.length > 0 && (
        <Alert type="warning" showIcon title={`${d.numarasiz.length} kişinin iş cebi kayıtlı değil, mesaj alamaz`} description={adlar(d.numarasiz)} />
      )}
      {d && d.pdks_kullanmayan.length > 0 && (
        <Alert
          type="info"
          showIcon
          title={`${d.pdks_kullanmayan.length} kişi giriş-çıkışı hiç kullanmamış, takip edilmiyor`}
          description={adlar(d.pdks_kullanmayan)}
        />
      )}
      <Table<AyOzeti["satirlar"][number]>
        size="small"
        rowKey="user_id"
        loading={veri.isLoading}
        dataSource={d?.satirlar ?? []}
        pagination={false}
        locale={{ emptyText: "Bu ay geç kalan yok" }}
        expandable={{ expandedRowRender: (r) => <GecGunListesi gunler={r.gunler} /> }}
        columns={[
          { title: "Personel", dataIndex: "ad" },
          {
            title: "Geç gün",
            dataIndex: "gun_sayisi",
            align: "right",
            render: (v: number) => (d && v >= d.esik ? <Tag color="red">{v}</Tag> : v),
          },
          { title: "Toplam gecikme", dataIndex: "toplam_dk", align: "right", render: (v: number) => `${v} dk` },
        ]}
      />
    </Space>
  );
}

function Ayarlar() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<MesaiAyarlari>();
  const veri = useQuery({ queryKey: ["mesai-ayarlar"], queryFn: mb.ayarlar });
  const d = veri.data;
  useEffect(() => {
    if (d) form.setFieldsValue(d.degerler);
  }, [d, form]);
  const kaydet = useMutation({
    mutationFn: mb.ayarYaz,
    onSuccess: () => {
      message.success("Ayarlar kaydedildi");
      void qc.invalidateQueries({ queryKey: ["mesai-ayarlar"] });
      void qc.invalidateQueries({ queryKey: ["mesai-ay"] });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  return (
    <Form form={form} layout="vertical" onFinish={(v) => kaydet.mutate(v)} disabled={veri.isLoading}>
      {d && !(d.whatsapp_acik && d.whatsapp_hazir) && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          title={d.whatsapp_acik ? "WhatsApp bağlantı bilgileri eksik" : "WhatsApp gönderimi kapalı"}
          description="Mesajlar yalnız Mesajlar sekmesinde görünür, kimseye gitmez. Bağlantıyı sistem yöneticisi Parametreler ekranından açar."
        />
      )}
      <Space wrap size="large">
        <SaatAlani ad="pdks_mesai_baslangic" etiket="Mesai başlangıcı" />
        <SaatAlani ad="pdks_mesai_bitis" etiket="Mesai bitişi" />
        <Form.Item name="pdks_tolerans_dk" label="Tolerans (dk)">
          <InputNumber min={0} max={120} />
        </Form.Item>
      </Space>
      <Divider titlePlacement="start">Geç kalma bildirimi</Divider>
      <Space wrap size="large">
        <Form.Item name="mesai_bildirim_acik" label="Bildirim açık" valuePropName="checked">
          <Switch />
        </Form.Item>
        <SaatAlani ad="mesai_bildirim_saat_1" etiket="1. bildirim saati" />
        <SaatAlani ad="mesai_bildirim_saat_2" etiket="2. bildirim saati" />
      </Space>
      <Divider titlePlacement="start">Savunma süreci</Divider>
      <Space wrap size="large">
        <Form.Item name="mesai_savunma_acik" label="Otomatik savunma açık" valuePropName="checked">
          <Switch />
        </Form.Item>
        <Form.Item name="mesai_savunma_esik_gun" label="Ayda kaç geç günde istensin">
          <InputNumber min={2} max={22} />
        </Form.Item>
        <Form.Item name="mesai_savunma_sure_gun" label="Yanıt süresi (iş günü)">
          <InputNumber min={1} max={10} />
        </Form.Item>
      </Space>
      <Form.Item
        name="savunma_talep_metni"
        label="Savunma talebi yazısı"
        extra={`Kendi metninizi yapıştırabilirsiniz. Otomatik dolan alanlar: ${(d?.yer_tutucular ?? []).map((y) => `{${y}}`).join("  ")}`}
      >
        <Input.TextArea rows={9} maxLength={5000} />
      </Form.Item>
      <Form.Item name="savunma_imtina_metni" label="Savunma verilmediğine dair yazı (imtina)">
        <Input.TextArea rows={7} maxLength={5000} />
      </Form.Item>
      <Button type="primary" htmlType="submit" loading={kaydet.isPending}>
        Kaydet
      </Button>
    </Form>
  );
}

function SilinebilirListe({ satirlar, sil }: { satirlar: { id: number; sol: ReactNode; sag: string }[]; sil: (id: number) => void }) {
  return (
    <Table
      size="small"
      rowKey="id"
      showHeader={false}
      pagination={false}
      dataSource={satirlar}
      locale={{ emptyText: "Kayıt yok" }}
      style={{ marginTop: 12 }}
      columns={[
        { dataIndex: "sol" },
        { dataIndex: "sag" },
        {
          key: "x",
          align: "right",
          render: (_: unknown, r: { id: number }) => (
            <Popconfirm title="Kaldırılsın mı?" onConfirm={() => sil(r.id)}>
              <Button size="small" type="text" danger icon={<DeleteOutlined />} aria-label="Kaldır" />
            </Popconfirm>
          ),
        },
      ]}
    />
  );
}

function TatilVeMuafiyet() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [tatilForm] = Form.useForm<{ gun: Dayjs; ad: string }>();
  const [muafForm] = Form.useForm<{ user_id: number; neden: string }>();
  const tatiller = useQuery({ queryKey: ["mesai-tatiller"], queryFn: mb.tatiller });
  const muaflar = useQuery({ queryKey: ["mesai-muaflar"], queryFn: mb.muafiyetler });
  const kisiler = useQuery({ queryKey: ["pdks-kisiler"], queryFn: pdksApi.kisiler });
  const calistir = useMutation({
    mutationFn: (is: () => Promise<unknown>) => is(),
    onSuccess: () => {
      tatilForm.resetFields();
      muafForm.resetFields();
      void qc.invalidateQueries({ queryKey: ["mesai-tatiller"] });
      void qc.invalidateQueries({ queryKey: ["mesai-muaflar"] });
      void qc.invalidateQueries({ queryKey: ["mesai-ay"] });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  return (
    <Space orientation="vertical" size="middle" style={{ width: "100%" }}>
      <Card size="small" title="Tatil günleri">
        <Paragraph type="secondary">
          Millî bayramlar hazırdır (1 Ocak, 23 Nisan, 1 Mayıs, 19 Mayıs, 15 Temmuz, 30 Ağustos, 29 Ekim). Dinî bayramları ve idari izin günlerini ekleyin.
        </Paragraph>
        <Form form={tatilForm} layout="inline" onFinish={(v) => calistir.mutate(() => mb.tatilEkle(v.gun.format("YYYY-MM-DD"), v.ad))}>
          <Form.Item name="gun" rules={[{ required: true, message: "Gün seçin" }]}>
            <DatePicker format="DD.MM.YYYY" placeholder="Gün" />
          </Form.Item>
          <Form.Item name="ad" rules={[{ required: true, min: 2, message: "Tatilin adı" }]}>
            <Input placeholder="Tatilin adı" maxLength={80} />
          </Form.Item>
          <Button htmlType="submit">Ekle</Button>
        </Form>
        <SilinebilirListe
          satirlar={(tatiller.data ?? []).map((t) => ({ id: t.id, sol: dayjs(t.gun).format("DD.MM.YYYY dddd"), sag: t.ad }))}
          sil={(id) => calistir.mutate(() => mb.tatilSil(id))}
        />
      </Card>
      <Card size="small" title="Takip edilmeyen personel">
        <Form form={muafForm} layout="inline" onFinish={(v) => calistir.mutate(() => mb.muafiyetEkle(v.user_id, v.neden))}>
          <Form.Item name="user_id" rules={[{ required: true, message: "Personel seçin" }]}>
            <Select
              showSearch
              optionFilterProp="label"
              placeholder="Personel"
              style={{ width: 240 }}
              options={(kisiler.data ?? []).map((k) => ({ value: k.id, label: k.ad }))}
            />
          </Form.Item>
          <Form.Item name="neden" rules={[{ required: true, min: 3, message: "Neden yazın" }]}>
            <Input placeholder="Neden (ör. vardiyalı)" maxLength={200} />
          </Form.Item>
          <Button htmlType="submit">Ekle</Button>
        </Form>
        <SilinebilirListe
          satirlar={(muaflar.data ?? []).map((m) => ({ id: m.id, sol: m.ad, sag: m.neden }))}
          sil={(id) => calistir.mutate(() => mb.muafiyetSil(id))}
        />
      </Card>
    </Space>
  );
}

export default function MesaiBildirimleriPage() {
  const { yetkili } = useAuth();
  const ik = yetkili("pdks.yonet");
  return (
    <Card title="Mesai Bildirimleri">
      <Tabs
        destroyOnHidden
        items={[
          ...(ik ? [{ key: "gec", label: "Geç kalanlar", children: <GecKalanlar /> }] : []),
          { key: "savunma", label: "Savunma", children: <Savunmalar yalnizKendi={!ik && !yetkili("savunma.fesih_onay")} /> },
          ...(ik
            ? [
                { key: "mesaj", label: "Mesajlar", children: <WhatsappMesajlari anahtar="mesai-mesajlar" getir={mb.mesajlar} /> },
                { key: "tatil", label: "Tatil ve muafiyet", children: <TatilVeMuafiyet /> },
                { key: "ayar", label: "Ayarlar", children: <Ayarlar /> },
              ]
            : []),
        ]}
      />
    </Card>
  );
}
