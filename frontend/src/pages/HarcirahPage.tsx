/**
 * Yol Harcırahı (2026-12-21): onay, avans, gerçekleşen masraf ve kapanış.
 *
 * Akış: şef servis işinde görevlendirmeyi yazıp onaya gönderir → servis
 * müdürü → finans onaylar → finans isterse kişi başı avans öder → personel
 * yolculukta masrafını fişiyle girer ve gönderir → şef kontrol eder (satır
 * reddeder, kişiye iade eder, gün sayısını düzeltir) ve kapanışa gönderir →
 * finans kapatır ve kişi kişi öder. Gündelik sabittir, fiş istenmez.
 *
 * - "Yolculuklarım": herkes, yalnız kendi satırı ve kendi masrafları.
 * - "Onay ve kapanış": müdür (`harcirah.onayla`), finans (`harcirah.finans`),
 *   maliyet görenler ve planlayıcılar (iş kapsamıyla).
 * Kararlar: `.yerel_notlar/HARCIRAH_KARARLAR_2026-12-16.md` (2. adım).
 */
import {
  CameraOutlined,
  DeleteOutlined,
  FileTextOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  DatePicker,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Grid,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Select,
  Space,
  Spin,
  Table,
  Tabs,
  Tag,
  Typography,
  Upload,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import {
  DURUM_RENGI,
  harcirahAkisApi,
  type GorevDetayi,
  type GorevDurumu,
  type GorevSatiri,
  type KisiOzeti,
  type Masraf,
  type MasrafKalemi,
} from "../api/harcirah";
import { tl } from "../api/servisMaliyet";
import { useAuth } from "../auth/AuthContext";

const DURUM_SECENEKLERI: { value: GorevDurumu; label: string }[] = [
  { value: "TASLAK", label: "Taslak" },
  { value: "MUDUR_ONAYINDA", label: "Müdür onayında" },
  { value: "FINANS_ONAYINDA", label: "Finans onayında" },
  { value: "ONAYLANDI", label: "Onaylandı" },
  { value: "MASRAF_FINANSTA", label: "Masraf finansta" },
  { value: "KAPANDI", label: "Kapandı" },
];
const KALEMLER: { value: MasrafKalemi; label: string }[] = [
  { value: "KONAKLAMA", label: "Konaklama" },
  { value: "ULASIM", label: "Ulaşım (bilet, taksi)" },
  { value: "YAKIT", label: "Yakıt, otoyol, otopark" },
  { value: "DIGER", label: "Diğer" },
];

const tarih = (t: string) => dayjs(t).format("DD.MM.YYYY");
const aralik = (g: { gidis_tarihi: string; donus_tarihi: string }) =>
  g.gidis_tarihi === g.donus_tarihi
    ? tarih(g.gidis_tarihi)
    : `${tarih(g.gidis_tarihi)} – ${tarih(g.donus_tarihi)}`;
const isBasligi = (g: {
  so_no?: string;
  konu?: string;
  musteri?: string | null;
}) => [g.so_no, g.musteri, g.konu].filter(Boolean).join(" · ");

function NetMetni({ net }: { net: number }) {
  const n = Number(net);
  if (n > 0) return <Typography.Text strong>Ödenecek: {tl(n)}</Typography.Text>;
  if (n < 0)
    return (
      <Typography.Text strong type="danger">
        Geri alınacak: {tl(-n)}
      </Typography.Text>
    );
  return <Typography.Text>Hesap kapalı (0 ₺)</Typography.Text>;
}

/** Gerekçe isteyen küçük pencere (ret, iade). */
function gerekceSor(
  modal: ReturnType<typeof App.useApp>["modal"],
  baslik: string,
  onTamam: (metin: string) => Promise<unknown>,
) {
  let metin = "";
  modal.confirm({
    title: baslik,
    icon: null,
    content: (
      <Input.TextArea
        autoFocus
        rows={3}
        maxLength={300}
        placeholder="Gerekçe"
        onChange={(e) => (metin = e.target.value)}
      />
    ),
    okText: "Gönder",
    cancelText: "Vazgeç",
    onOk: () => onTamam(metin),
  });
}

// --- Personelin masraf girişi -----------------------------------------------------

function MasrafFormu({
  detay,
  degisti,
}: {
  detay: GorevDetayi;
  degisti: (d: GorevDetayi) => void;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm<{
    kalem: MasrafKalemi;
    tarih: Dayjs;
    tutar: number;
    aciklama?: string;
  }>();
  const [fis, setFis] = useState<File | null>(null);
  const ekle = useMutation({
    mutationFn: async () => {
      const v = await form.validateFields();
      if (!fis) throw new Error("Fişin fotoğrafını ekleyin");
      return harcirahAkisApi.masrafEkle(
        detay.id,
        {
          kalem: v.kalem,
          tarih: v.tarih.format("YYYY-MM-DD"),
          tutar: v.tutar,
          aciklama: v.aciklama,
        },
        fis,
      );
    },
    onSuccess: (d) => {
      message.success("Masraf eklendi");
      form.resetFields(["tutar", "aciklama"]);
      setFis(null);
      degisti(d);
    },
    onError: (e: Error) => {
      if (!("errorFields" in e)) message.error(e.message);
    },
  });
  return (
    <Card size="small" title="Masraf ekle" style={{ marginBottom: 12 }}>
      <Form
        form={form}
        layout="vertical"
        initialValues={{
          kalem: "KONAKLAMA",
          tarih: dayjs().isAfter(detay.donus_tarihi)
            ? dayjs(detay.donus_tarihi)
            : dayjs(),
        }}
      >
        <Space wrap align="start">
          <Form.Item name="kalem" label="Tür" rules={[{ required: true }]}>
            <Select options={KALEMLER} style={{ width: 200 }} />
          </Form.Item>
          <Form.Item
            name="tarih"
            label="Tarih"
            rules={[{ required: true, message: "Tarih seçin" }]}
          >
            <DatePicker
              format="DD.MM.YYYY"
              disabledDate={(d) => d.isAfter(dayjs(), "day")}
            />
          </Form.Item>
          <Form.Item
            name="tutar"
            label="Tutar (₺)"
            rules={[{ required: true, message: "Tutar girin" }]}
          >
            <InputNumber
              min={0.01}
              step={10}
              decimalSeparator=","
              style={{ width: 140 }}
            />
          </Form.Item>
        </Space>
        <Form.Item
          name="aciklama"
          label="Açıklama"
          dependencies={["kalem"]}
          rules={[
            ({ getFieldValue }) => ({
              required: getFieldValue("kalem") === "DIGER",
              message: "'Diğer' masrafa açıklama yazın",
            }),
          ]}
        >
          <Input
            maxLength={300}
            placeholder="Ör. otel adı, taksi Havalimanı–Tesis"
          />
        </Form.Item>
        <Space wrap>
          <Upload
            accept="image/*,application/pdf"
            maxCount={1}
            showUploadList={false}
            beforeUpload={(f) => {
              setFis(f);
              return false;
            }}
          >
            <Button icon={<CameraOutlined />}>
              {fis ? "Fişi değiştir" : "Fişin fotoğrafı"}
            </Button>
          </Upload>
          {fis && (
            <Typography.Text type="secondary">{fis.name}</Typography.Text>
          )}
          <Button
            type="primary"
            loading={ekle.isPending}
            onClick={() => ekle.mutate()}
          >
            Ekle
          </Button>
        </Space>
      </Form>
    </Card>
  );
}

// --- Masraf satırları -------------------------------------------------------------

function MasrafTablosu({
  satirlar,
  silinebilir,
  reddedilebilir,
  degisti,
}: {
  satirlar: Masraf[];
  silinebilir: boolean;
  reddedilebilir: boolean;
  degisti: (d: GorevDetayi) => void;
}) {
  const { message, modal } = App.useApp();
  const sil = useMutation({
    mutationFn: (id: number) => harcirahAkisApi.masrafSil(id),
    onSuccess: degisti,
    onError: (e: Error) => message.error(e.message),
  });
  const red = useMutation({
    mutationFn: ({
      id,
      gerekce,
      kaldir,
    }: {
      id: number;
      gerekce: string | null;
      kaldir: boolean;
    }) => harcirahAkisApi.masrafRed(id, gerekce, kaldir),
    onSuccess: degisti,
    onError: (e: Error) => message.error(e.message),
  });
  if (!satirlar.length)
    return (
      <Typography.Text type="secondary">Masraf girilmedi.</Typography.Text>
    );
  return (
    <Table<Masraf>
      size="small"
      rowKey="id"
      pagination={false}
      dataSource={satirlar}
      scroll={{ x: 560 }}
      columns={[
        { title: "Tarih", dataIndex: "tarih", width: 96, render: tarih },
        {
          title: "Tür",
          dataIndex: "kalem_adi",
          render: (v: string, m) => (
            <>
              {v}
              {m.aciklama && (
                <Typography.Text
                  type="secondary"
                  style={{ display: "block", fontSize: 12 }}
                >
                  {m.aciklama}
                </Typography.Text>
              )}
              {m.red_gerekcesi && (
                <Tag color="red" style={{ marginTop: 4 }}>
                  Reddedildi: {m.red_gerekcesi}
                </Tag>
              )}
            </>
          ),
        },
        {
          title: "Tutar",
          dataIndex: "tutar",
          align: "right",
          width: 110,
          render: (v: number, m) =>
            m.red_gerekcesi ? (
              <Typography.Text delete>{tl(v)}</Typography.Text>
            ) : (
              tl(v)
            ),
        },
        {
          title: "Fiş",
          width: 56,
          render: (_, m) => (
            <a
              href={harcirahAkisApi.fisAdresi(m.id)}
              target="_blank"
              rel="noreferrer"
              title={m.dosya_adi}
            >
              <FileTextOutlined />
            </a>
          ),
        },
        ...(silinebilir || reddedilebilir
          ? [
              {
                title: "",
                width: 110,
                render: (_: unknown, m: Masraf) =>
                  silinebilir ? (
                    <Popconfirm
                      title="Masraf silinsin mi?"
                      onConfirm={() => sil.mutate(m.id)}
                    >
                      <Button
                        size="small"
                        type="text"
                        danger
                        icon={<DeleteOutlined />}
                      />
                    </Popconfirm>
                  ) : m.red_gerekcesi ? (
                    <Button
                      size="small"
                      onClick={() =>
                        red.mutate({ id: m.id, gerekce: null, kaldir: true })
                      }
                    >
                      Reddi kaldır
                    </Button>
                  ) : (
                    <Button
                      size="small"
                      danger
                      onClick={() =>
                        gerekceSor(modal, "Masraf reddedilsin mi?", (g) =>
                          red.mutateAsync({
                            id: m.id,
                            gerekce: g,
                            kaldir: false,
                          }),
                        )
                      }
                    >
                      Reddet
                    </Button>
                  ),
              },
            ]
          : []),
      ]}
    />
  );
}

// --- Kişi kartı -------------------------------------------------------------------

function KisiKarti({
  detay,
  k,
  degisti,
}: {
  detay: GorevDetayi;
  k: KisiOzeti;
  degisti: (d: GorevDetayi) => void;
}) {
  const { message, modal } = App.useApp();
  const { yetkiler: y, durum } = detay;
  const [avans, setAvans] = useState<number | null>(
    Number(k.avans) || Number(k.tahmini),
  );
  const hata = (e: Error) => message.error(e.message);
  const avansYaz = useMutation({
    mutationFn: (t: number | null) =>
      harcirahAkisApi.avans(detay.id, k.user_id, t),
    onSuccess: (d) => {
      message.success("Avans kaydedildi");
      degisti(d);
    },
    onError: hata,
  });
  const iade = useMutation({
    mutationFn: (n: string) => harcirahAkisApi.iade(detay.id, k.user_id, n),
    onSuccess: degisti,
    onError: hata,
  });
  const odeme = useMutation({
    mutationFn: (geri: boolean) =>
      harcirahAkisApi.odeme(detay.id, k.user_id, geri),
    onSuccess: degisti,
    onError: hata,
  });
  const benim = k.user_id === y.ben;
  const kesin = !["TASLAK", "MUDUR_ONAYINDA", "FINANS_ONAYINDA"].includes(
    durum,
  );
  const gonderildi = !!k.masraf_gonderildi_at;
  return (
    <Card
      size="small"
      style={{ marginBottom: 12 }}
      title={
        <Space wrap>
          <span>
            {benim ? `Benim hesabım${detay.tam ? ` · ${k.ad}` : ""}` : k.ad}
          </span>
          <Tag>{k.kademe_adi}</Tag>
          {durum === "ONAYLANDI" &&
            (gonderildi ? (
              <Tag color="green">Masraf gönderildi</Tag>
            ) : (
              <Tag>Masraf bekleniyor</Tag>
            ))}
          {durum === "KAPANDI" &&
            (k.odeme_at ? (
              <Tag color="green">Ödendi</Tag>
            ) : (
              <Tag color="gold">Ödeme bekliyor</Tag>
            ))}
        </Space>
      }
    >
      {k.iade_notu && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 8 }}
          title="Şef iade etti"
          description={k.iade_notu}
        />
      )}
      <Descriptions size="small" column={{ xs: 1, sm: 2, md: 3 }}>
        <Descriptions.Item label="Gündelik">
          {k.gun} gün × {tl(k.gunluk_birim)} = {tl(k.gunluk_hak)}
          {k.gun !== k.planlanan_gun && (
            <Typography.Text type="secondary" style={{ marginLeft: 6 }}>
              (planlanan {k.planlanan_gun})
            </Typography.Text>
          )}
        </Descriptions.Item>
        <Descriptions.Item label="Fişli masraf">
          {tl(k.masraf)}
        </Descriptions.Item>
        <Descriptions.Item label="Avans">
          {Number(k.avans) ? tl(k.avans) : "Yok"}
        </Descriptions.Item>
        <Descriptions.Item label="Hak">{tl(k.hak)}</Descriptions.Item>
        {kesin && (
          <Descriptions.Item label={durum === "KAPANDI" ? "Sonuç" : "Şimdilik"}>
            <NetMetni net={k.net} />
          </Descriptions.Item>
        )}
        {detay.tam && (
          <Descriptions.Item label="Tahmini">{tl(k.tahmini)}</Descriptions.Item>
        )}
      </Descriptions>

      {y.finans && durum === "ONAYLANDI" && (
        <Space wrap style={{ marginBottom: 8, display: "flex" }}>
          <Typography.Text>Avans:</Typography.Text>
          <InputNumber
            min={0}
            step={100}
            value={avans}
            onChange={setAvans}
            decimalSeparator=","
            style={{ width: 140 }}
          />
          <Button
            loading={avansYaz.isPending}
            onClick={() => avansYaz.mutate(avans || null)}
          >
            {Number(k.avans) ? "Avansı düzelt" : "Avansı ödendi kaydet"}
          </Button>
          {!!Number(k.avans) && (
            <Button type="text" danger onClick={() => avansYaz.mutate(null)}>
              Avansı kaldır
            </Button>
          )}
        </Space>
      )}
      {y.sef && durum === "ONAYLANDI" && gonderildi && (
        <Button
          size="small"
          style={{ marginBottom: 8 }}
          onClick={() =>
            gerekceSor(modal, `${k.ad}: masraflar iade edilsin mi?`, (n) =>
              iade.mutateAsync(n),
            )
          }
        >
          Düzeltmeye iade et
        </Button>
      )}
      {y.finans && durum === "KAPANDI" && (
        <Space style={{ marginBottom: 8 }}>
          {k.odeme_at ? (
            <>
              <Typography.Text type="secondary">
                Ödendi: {dayjs(k.odeme_at).format("DD.MM.YYYY HH:mm")}
              </Typography.Text>
              <Button
                size="small"
                type="text"
                onClick={() => odeme.mutate(true)}
              >
                Geri al
              </Button>
            </>
          ) : (
            <Popconfirm
              title={
                Number(k.net) < 0
                  ? "Personelden geri alındı mı?"
                  : "Personele ödendi mi?"
              }
              onConfirm={() => odeme.mutate(false)}
            >
              <Button size="small" type="primary">
                {Number(k.net) < 0 ? "Geri alındı" : "Ödendi"}
              </Button>
            </Popconfirm>
          )}
        </Space>
      )}
      <div style={{ marginTop: 4 }}>
        <MasrafTablosu
          satirlar={k.masraflar ?? []}
          silinebilir={benim && y.masraf_girer}
          reddedilebilir={
            !benim &&
            ((y.sef && durum === "ONAYLANDI") ||
              (y.finans && durum === "MASRAF_FINANSTA"))
          }
          degisti={degisti}
        />
      </div>
    </Card>
  );
}

// --- Görevlendirme çekmecesi ------------------------------------------------------

function KapanisPenceresi({
  detay,
  acik,
  kapat,
  degisti,
}: {
  detay: GorevDetayi;
  acik: boolean;
  kapat: () => void;
  degisti: (d: GorevDetayi) => void;
}) {
  const { message } = App.useApp();
  const [gunler, setGunler] = useState<Record<number, number>>(
    Object.fromEntries(detay.kisiler.map((k) => [k.user_id, k.gun])),
  );
  const gonder = useMutation({
    mutationFn: () => harcirahAkisApi.kapanisaGonder(detay.id, gunler),
    onSuccess: (d) => {
      message.success("Masraflar finansa gönderildi");
      degisti(d);
      kapat();
    },
    onError: (e: Error) => message.error(e.message),
  });
  return (
    <Modal
      open={acik}
      title="Kontrol ettim, finansa gönder"
      okText="Finansa gönder"
      cancelText="Vazgeç"
      onCancel={kapat}
      onOk={() => gonder.mutate()}
      confirmLoading={gonder.isPending}
    >
      <Typography.Paragraph type="secondary">
        Yolculuk uzadı ya da kısaldıysa kişinin gerçek gün sayısını düzeltin;
        gündelik buna göre hesaplanır.
      </Typography.Paragraph>
      {detay.kisiler.map((k) => (
        <Space key={k.user_id} style={{ display: "flex", marginBottom: 8, justifyContent: "space-between" }}>
          <span>{k.ad}</span>
          <InputNumber
            min={1}
            max={90}
            value={gunler[k.user_id]}
            onChange={(v) =>
              setGunler((g) => ({ ...g, [k.user_id]: v ?? k.planlanan_gun }))
            }
            addonAfter="gün"
          />
        </Space>
      ))}
    </Modal>
  );
}

function GorevCekmecesi({ id, kapat }: { id: number; kapat: () => void }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const ekran = Grid.useBreakpoint();
  const [kapanisAcik, setKapanisAcik] = useState(false);
  const sorgu = useQuery({
    queryKey: ["harcirah-akis", "detay", id],
    queryFn: () => harcirahAkisApi.detay(id),
  });
  const degisti = (d: GorevDetayi) => {
    qc.setQueryData(["harcirah-akis", "detay", id], d);
    void qc.invalidateQueries({ queryKey: ["harcirah-akis", "liste"] });
    void qc.invalidateQueries({ queryKey: ["uyarilar"] });
  };
  const islem = useMutation({
    mutationFn: (f: () => Promise<GorevDetayi>) => f(),
    onSuccess: degisti,
    onError: (e: Error) => message.error(e.message),
  });
  const d = sorgu.data;
  const genislik = ekran.md ? 860 : "100%";
  if (!d) {
    return (
      <Drawer open onClose={kapat} width={genislik} title="Görevlendirme">
        {sorgu.isError ? (
          <Empty description={(sorgu.error as Error).message} />
        ) : (
          <Spin />
        )}
      </Drawer>
    );
  }
  const y = d.yetkiler;
  const karar = (
    baslik: string,
    onayla: () => Promise<GorevDetayi>,
    reddet: (g: string) => Promise<GorevDetayi>,
    onayMetni = "Onayla",
  ) => (
    <Space wrap>
      <Typography.Text strong>{baslik}</Typography.Text>
      <Button
        type="primary"
        loading={islem.isPending}
        onClick={() => islem.mutate(onayla)}
      >
        {onayMetni}
      </Button>
      <Button
        danger
        onClick={() =>
          gerekceSor(modal, "Geri çevrilsin mi?", (g) =>
            islem.mutateAsync(() => reddet(g)),
          )
        }
      >
        Geri çevir
      </Button>
    </Space>
  );
  const herkesGonderdi = d.kisiler.every((k) => k.masraf_gonderildi_at);
  return (
    <Drawer
      open
      onClose={kapat}
      width={genislik}
      title={
        <Space wrap>
          <span>Görevlendirme · {d.il}</span>
          <Tag color={DURUM_RENGI[d.durum]}>{d.durum_adi}</Tag>
        </Space>
      }
    >
      <Descriptions
        size="small"
        column={{ xs: 1, sm: 2 }}
        style={{ marginBottom: 12 }}
      >
        <Descriptions.Item label="İş">
          {d.tam ? (
            <Link to={`/servis-isleri/${d.is_id}`}>{isBasligi(d)}</Link>
          ) : (
            isBasligi(d)
          )}
        </Descriptions.Item>
        <Descriptions.Item label="Tarih">{aralik(d)}</Descriptions.Item>
        <Descriptions.Item label="Yer">
          {[d.il, d.lokasyon_metni].filter(Boolean).join(" · ")}
        </Descriptions.Item>
        <Descriptions.Item label="Ulaşım">{d.ulasim_adi}</Descriptions.Item>
        {d.tam && (
          <Descriptions.Item label="Tahmini toplam">
            {tl(d.tahmini_toplam ?? undefined)}
          </Descriptions.Item>
        )}
        {d.mudur_onaylayan && (
          <Descriptions.Item label="Müdür onayı">
            {d.mudur_onaylayan} · {dayjs(d.mudur_onay_at).format("DD.MM.YYYY")}
          </Descriptions.Item>
        )}
        {d.finans_onaylayan && (
          <Descriptions.Item label="Finans onayı">
            {d.finans_onaylayan} ·{" "}
            {dayjs(d.finans_onay_at).format("DD.MM.YYYY")}
          </Descriptions.Item>
        )}
      </Descriptions>

      {d.red_gerekcesi && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          title="Geri çevrildi"
          description={d.red_gerekcesi}
        />
      )}

      <Space direction="vertical" style={{ width: "100%", marginBottom: 12 }}>
        {y.sef && d.durum === "TASLAK" && (
          <Space wrap>
            <Button
              type="primary"
              loading={islem.isPending}
              onClick={() =>
                islem.mutate(() => harcirahAkisApi.onayaGonder(d.id))
              }
            >
              Onaya gönder
            </Button>
            <Link to={`/servis-isleri/${d.is_id}`}>Düzenlemek için işi aç</Link>
          </Space>
        )}
        {y.mudur &&
          d.durum === "MUDUR_ONAYINDA" &&
          karar(
            "Müdür onayı:",
            () => harcirahAkisApi.mudurKarari(d.id, true),
            (g) => harcirahAkisApi.mudurKarari(d.id, false, g),
          )}
        {y.finans &&
          d.durum === "FINANS_ONAYINDA" &&
          karar(
            "Finans onayı:",
            () => harcirahAkisApi.finansKarari(d.id, true),
            (g) => harcirahAkisApi.finansKarari(d.id, false, g),
          )}
        {y.sef &&
          ["MUDUR_ONAYINDA", "FINANS_ONAYINDA", "ONAYLANDI"].includes(
            d.durum,
          ) && (
            <Popconfirm
              title="Görevlendirme geri alınsın mı?"
              description="Onaylar silinir. Avans ödenmiş ya da masraf girilmişse geri alınamaz."
              onConfirm={() => islem.mutate(() => harcirahAkisApi.geriAl(d.id))}
            >
              <Button>Geri al (düzeltmek için)</Button>
            </Popconfirm>
          )}
        {y.sef && d.durum === "ONAYLANDI" && (
          <Space wrap>
            <Button
              type="primary"
              disabled={!herkesGonderdi}
              onClick={() => setKapanisAcik(true)}
            >
              Kontrol ettim, finansa gönder
            </Button>
            {!herkesGonderdi && (
              <Typography.Text type="secondary">
                {d.kisiler
                  .filter((k) => !k.masraf_gonderildi_at)
                  .map((k) => k.ad)
                  .join(", ")}{" "}
                henüz göndermedi
              </Typography.Text>
            )}
          </Space>
        )}
        {y.finans &&
          d.durum === "MASRAF_FINANSTA" &&
          karar(
            "Masraf kapanışı:",
            () => harcirahAkisApi.kapanisKarari(d.id, true),
            (g) => harcirahAkisApi.kapanisKarari(d.id, false, g),
            "Onayla ve kapat",
          )}
      </Space>

      {y.masraf_girer && (
        <>
          <MasrafFormu detay={d} degisti={degisti} />
          <Popconfirm
            title="Masraflarınız gönderilsin mi?"
            description="Gönderdikten sonra değiştiremezsiniz; şefiniz iade ederse yeniden açılır."
            onConfirm={() =>
              islem.mutate(() => harcirahAkisApi.masrafGonder(d.id))
            }
          >
            <Button type="primary" block style={{ marginBottom: 12 }}>
              Masraflarımı gönder
            </Button>
          </Popconfirm>
        </>
      )}
      {y.uye &&
        ["TASLAK", "MUDUR_ONAYINDA", "FINANS_ONAYINDA"].includes(d.durum) && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            title="Görevlendirme onay bekliyor"
            description="Müdür ve finans onaylayınca masraflarınızı buraya girebilirsiniz."
          />
        )}

      {d.kisiler.map((k) => (
        <KisiKarti
          key={`${k.user_id}-${k.avans}-${k.tahmini}`}
          detay={d}
          k={k}
          degisti={degisti}
        />
      ))}
      {kapanisAcik && (
        <KapanisPenceresi
          detay={d}
          acik={kapanisAcik}
          kapat={() => setKapanisAcik(false)}
          degisti={degisti}
        />
      )}
    </Drawer>
  );
}

// --- Listeler ---------------------------------------------------------------------

function Yolculuklarim({ ac }: { ac: (id: number) => void }) {
  const liste = useQuery({
    queryKey: ["harcirah-akis", "liste", "benim"],
    queryFn: () => harcirahAkisApi.liste("benim"),
  });
  if (liste.isLoading) return <Spin />;
  if (!liste.data?.length)
    return <Empty description="Size yazılmış bir yol görevlendirmesi yok." />;
  return (
    <Space direction="vertical" style={{ width: "100%" }}>
      {liste.data.map((g) => {
        const b = g.benim!;
        const bekliyor = g.durum === "ONAYLANDI" && !b.masraf_gonderildi_at;
        return (
          <Card key={g.id} size="small" hoverable onClick={() => ac(g.id)}>
            <Space wrap style={{ marginBottom: 4 }}>
              <Typography.Text strong>{g.il}</Typography.Text>
              <Typography.Text type="secondary">{aralik(g)}</Typography.Text>
              <Tag color={DURUM_RENGI[g.durum]}>{g.durum_adi}</Tag>
              {bekliyor && (
                <Tag color="orange">
                  {b.iade_notu ? "İade edildi" : "Masraflarını gir"}
                </Tag>
              )}
            </Space>
            <div>
              <Typography.Text type="secondary">{isBasligi(g)}</Typography.Text>
            </div>
            <Space wrap size="large" style={{ marginTop: 4 }}>
              <span>Gündelik {tl(b.gunluk_hak)}</span>
              <span>Masraf {tl(b.masraf)}</span>
              {!!Number(b.avans) && <span>Avans {tl(b.avans)}</span>}
              {["MASRAF_FINANSTA", "KAPANDI"].includes(g.durum) && (
                <NetMetni net={b.net} />
              )}
            </Space>
          </Card>
        );
      })}
    </Space>
  );
}

function TumGorevlendirmeler({
  ac,
  durum,
  setDurum,
}: {
  ac: (id: number) => void;
  durum: GorevDurumu | null;
  setDurum: (d: GorevDurumu | null) => void;
}) {
  const liste = useQuery({
    queryKey: ["harcirah-akis", "liste", "tum", durum],
    queryFn: () => harcirahAkisApi.liste("tum", durum),
  });
  return (
    <>
      <Space wrap style={{ marginBottom: 12 }}>
        <Select
          allowClear
          placeholder="Bütün durumlar"
          style={{ width: 220 }}
          value={durum ?? undefined}
          onChange={(v) => setDurum(v ?? null)}
          options={DURUM_SECENEKLERI}
        />
      </Space>
      <Table<GorevSatiri>
        rowKey="id"
        size="small"
        loading={liste.isLoading}
        dataSource={liste.data ?? []}
        scroll={{ x: 900 }}
        onRow={(g) => ({
          onClick: () => ac(g.id),
          style: { cursor: "pointer" },
        })}
        pagination={{ pageSize: 50, hideOnSinglePage: true }}
        columns={[
          { title: "İş", render: (_, g) => isBasligi(g) },
          { title: "İl", dataIndex: "il", width: 120 },
          { title: "Tarih", width: 190, render: (_, g) => aralik(g) },
          {
            title: "Kişi",
            width: 110,
            render: (_, g) =>
              g.durum === "ONAYLANDI"
                ? `${g.gonderen_sayisi}/${g.kisi_sayisi} gönderdi`
                : g.kisi_sayisi,
          },
          {
            title: "Durum",
            width: 170,
            render: (_, g) => (
              <Space size={4} wrap>
                <Tag color={DURUM_RENGI[g.durum]}>{g.durum_adi}</Tag>
                {g.durum === "TASLAK" && g.red_gerekcesi && (
                  <Tag color="red">Geri çevrildi</Tag>
                )}
                {!!g.odenmeyen_sayisi && (
                  <Tag color="gold">{g.odenmeyen_sayisi} ödeme</Tag>
                )}
              </Space>
            ),
          },
          {
            title: "Tahmini",
            align: "right",
            width: 120,
            render: (_, g) => tl(g.tahmini_toplam),
          },
          {
            title: "Gerçekleşen",
            align: "right",
            width: 120,
            render: (_, g) =>
              g.gerceklesen_toplam != null ? tl(g.gerceklesen_toplam) : "—",
          },
        ]}
      />
    </>
  );
}

export default function HarcirahPage() {
  const { yetkili } = useAuth();
  const [arama, setArama] = useSearchParams();
  const genis = [
    "harcirah.onayla",
    "harcirah.finans",
    "maliyet.gor",
    "servis.planla",
  ].some((k) => yetkili(k));
  const sekme = genis && arama.get("sekme") === "tum" ? "tum" : "benim";
  const durum = (arama.get("durum") as GorevDurumu | null) ?? null;
  const acik = Number(arama.get("g")) || null;
  const guncelle = (degis: Record<string, string | null>) => {
    const yeni = new URLSearchParams(arama);
    for (const [k, v] of Object.entries(degis)) {
      if (v == null) yeni.delete(k);
      else yeni.set(k, v);
    }
    setArama(yeni, { replace: true });
  };
  const ac = (id: number) => guncelle({ g: String(id) });
  return (
    <div>
      <Typography.Title level={3} style={{ marginTop: 0 }}>
        Yol Harcırahı
      </Typography.Title>
      {genis ? (
        <Tabs
          activeKey={sekme}
          onChange={(k) => guncelle({ sekme: k === "tum" ? "tum" : null })}
          items={[
            {
              key: "benim",
              label: "Yolculuklarım",
              children: <Yolculuklarim ac={ac} />,
            },
            {
              key: "tum",
              label: "Onay ve kapanış",
              children: (
                <TumGorevlendirmeler
                  ac={ac}
                  durum={durum}
                  setDurum={(d) => guncelle({ durum: d })}
                />
              ),
            },
          ]}
        />
      ) : (
        <Yolculuklarim ac={ac} />
      )}
      {acik && <GorevCekmecesi id={acik} kapat={() => guncelle({ g: null })} />}
    </div>
  );
}
