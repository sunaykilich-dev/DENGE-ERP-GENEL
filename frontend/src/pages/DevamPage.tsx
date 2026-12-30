/**
 * İnsan Kaynakları › Devam Takibi (PDKS aşama 1).
 *
 * - Kişi kendi ayını, yönetici doğrudan bağlılarını, İK (`pdks.yonet`)
 *   herkesi görür (K5).
 * - Günlük / Haftalık / Aylık görünüm; ekibi olan "Tüm personel"i de seçebilir.
 * - Kapılar sekmesi (`pdks.yonet`): kapıdaki QR'ı bir kez okutup tanıtır;
 *   metin saklanmaz, özeti eşleştirilir.
 */
import { DeleteOutlined, EnvironmentOutlined, LeftOutlined, PrinterOutlined, QrcodeOutlined, RightOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Collapse, DatePicker, Form, Input, Modal, Popconfirm, QRCode, Segmented, Select, Space, Spin, Table, Tabs, Tag, Tooltip, Typography } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useState } from "react";

import type { ApiError } from "../api/client";
import { DURUM_RENGI, kapiQrAdresi, pdksApi, type AyToplu, type GunDurumu, type GunOzeti, type GunToplu, type HaftaToplu, type PdksKapisi } from "../api/pdks";
import { useAuth } from "../auth/AuthContext";
import KapiKonumPenceresi from "../components/KapiKonumPenceresi";
import KameraOkuyucu from "../components/barkod/KameraOkuyucu";

const { Text } = Typography;

const sure = (dk: number | null) => (dk == null ? "—" : `${Math.floor(dk / 60)} sa ${dk % 60} dk`);

const mesafe = (m: number) => (m < 1000 ? `${m} m` : `${(m / 1000).toFixed(1).replace(".", ",")} km`);

const SAYAC_SIRASI: GunDurumu[] = ["TAM", "GEC", "CIKIS_YOK", "GIRIS_YOK", "KAYIT_YOK", "IZINLI", "TATIL", "MESAI_DISI"];
const SAYAC_ADI: Record<GunDurumu, string> = {
  TAM: "Zamanında",
  GEC: "Geç",
  CIKIS_YOK: "Çıkış yok",
  GIRIS_YOK: "Giriş yok",
  KAYIT_YOK: "Kayıt yok",
  HAFTA_SONU: "Hafta sonu",
  MESAI_DISI: "Mesai dışı",
  IZINLI: "İzinli / eğitimde",
  TATIL: "Resmî tatil",
};

/** Kişi seçicide "Tüm personel" (gerçek kullanıcı kimliği 0 olamaz). */
const TUMU = 0;

function Sayaclar({ sayac }: { sayac: Partial<Record<GunDurumu, number>> }) {
  return (
    <Space wrap style={{ marginBottom: 12 }}>
      {SAYAC_SIRASI.filter((s) => sayac[s]).map((s) => (
        <Tag key={s} color={DURUM_RENGI[s]}>
          {SAYAC_ADI[s]}: {sayac[s]}
        </Tag>
      ))}
    </Space>
  );
}

const saatHucresi = (v: string | null) => <span className="mono">{v ?? "—"}</span>;

const durumSutunu = {
  title: "Durum",
  dataIndex: "durum",
  render: (v: GunDurumu, r: GunOzeti) => (
    <Space size={4} wrap>
      <Tag color={DURUM_RENGI[v]}>{r.durum_adi}</Tag>
      {r.gec_dk > 0 && <Text type="warning">{r.gec_dk} dk</Text>}
      {r.sirket_disi_qr && (
        <Tooltip title="Kapı QR'ı okutulurken telefonun konumu şirket dışındaymış">
          <Tag color="gold">QR · şirket dışı</Tag>
        </Tooltip>
      )}
    </Space>
  ),
};

const saatSutunlari = [
  { title: "Giriş", dataIndex: "ilk_giris", render: saatHucresi },
  { title: "Çıkış", dataIndex: "son_cikis", render: saatHucresi },
  { title: "Süre", dataIndex: "calisilan_dk", responsive: ["sm" as const], render: sure },
];

/** Satır açılınca günün tek tek okutmaları. */
const kayitAcilimi = {
  rowExpandable: (r: GunOzeti) => (r.kayitlar?.length ?? 0) > 0,
  expandedRowRender: (r: GunOzeti) => (
    <Space orientation="vertical" size={2}>
      {r.kayitlar?.map((k) => (
        <Space key={k.id} size={6} wrap>
          <Text className="mono">{k.saat}</Text>
          {k.yon_adi}
          <Text type="secondary">{k.kapi ?? k.kaynak_adi}</Text>
          {k.yer_etiketi === "SIRKET" && <Tag color="green">Şirkette</Tag>}
          {k.yer_etiketi === "DIS" && <Tag color="gold">Şirket dışı{k.uzaklik_m != null && ` · ${mesafe(k.uzaklik_m)}`}</Tag>}
          {k.yer_etiketi === "BILINMIYOR" && <Tag>Kapının konumu girilmemiş</Tag>}
          {k.konum_durumu === "ALINAMADI" && <Tag>Konum alınamadı</Tag>}
          {k.enlem != null && (
            <a href={`https://www.google.com/maps?q=${k.enlem},${k.boylam}`} target="_blank" rel="noreferrer">
              Konum
            </a>
          )}
        </Space>
      ))}
    </Space>
  ),
};

type KisiSec = (id: number) => void;

function kisiSutunu<T extends { kisi: { id: number; ad: string } }>(onKisi: KisiSec) {
  return {
    title: "Personel",
    key: "kisi",
    sorter: (a: T, b: T) => a.kisi.ad.localeCompare(b.kisi.ad, "tr"),
    render: (_: unknown, r: T) => (
      <Tooltip title="Kişinin ayını aç">
        <Typography.Link onClick={() => onKisi(r.kisi.id)}>{r.kisi.ad}</Typography.Link>
      </Tooltip>
    ),
  };
}

function MesaiBilgisi({ mesai }: { mesai?: GunToplu["mesai"] }) {
  return mesai ? (
    <Text type="secondary" style={{ display: "block", marginBottom: 8 }}>
      Mesai {mesai.baslangic}–{mesai.bitis}, {mesai.tolerans_dk} dk tolerans
    </Text>
  ) : null;
}

function HataSatiri({ hata }: { hata: Error | null }) {
  return hata ? <Alert type="error" showIcon message={hata.message} style={{ marginBottom: 12 }} /> : null;
}

/** Bir gün, tüm personel ya da tek kişi. Bugün açıkken kendini yeniler. */
function GunlukTablo({ gun, kisiId, onKisi }: { gun: Dayjs; kisiId: number; onKisi: KisiSec }) {
  const veri = useQuery({
    queryKey: ["pdks-gun", gun.format("YYYY-MM-DD")],
    queryFn: () => pdksApi.gun(gun.format("YYYY-MM-DD")),
    refetchInterval: gun.isSame(dayjs(), "day") ? 60_000 : false,
  });
  type Satir = GunToplu["satirlar"][number];
  const satirlar = (veri.data?.satirlar ?? []).filter((r) => kisiId === TUMU || r.kisi.id === kisiId);
  return (
    <>
      <HataSatiri hata={veri.error} />
      <MesaiBilgisi mesai={veri.data?.mesai} />
      {veri.data && kisiId === TUMU && <Sayaclar sayac={veri.data.sayac} />}
      <Table<Satir>
        size="small"
        rowKey={(r) => r.kisi.id}
        loading={veri.isLoading}
        dataSource={satirlar}
        pagination={false}
        expandable={kayitAcilimi}
        columns={[
          kisiSutunu<Satir>(onKisi),
          {
            ...durumSutunu,
            ...(kisiId === TUMU && {
              filters: (Object.keys(veri.data?.sayac ?? {}) as GunDurumu[]).map((s) => ({ text: SAYAC_ADI[s], value: s })),
              onFilter: (v: unknown, r: Satir) => r.durum === v,
            }),
          },
          ...saatSutunlari,
        ]}
      />
    </>
  );
}

/** Haftanın pazartesisi (dayjs dil ayarından bağımsız). */
const haftaBasi = (t: Dayjs) => t.startOf("day").subtract((t.day() + 6) % 7, "day");

const haftaAdi = (t: Dayjs) => {
  const ilk = haftaBasi(t);
  return `${ilk.format("D MMM")} – ${ilk.add(6, "day").format("D MMM YYYY")}`;
};

/** Haftalık çizelgenin bir hücresi: saatler ve yalnız dikkat isteyen durum. */
function HaftaHucresi({ ozet, onAc }: { ozet?: GunOzeti; onAc: () => void }) {
  if (!ozet) return null;
  if (!ozet.kayit_sayisi) {
    return ozet.durum === "HAFTA_SONU" ? (
      <Text type="secondary">—</Text>
    ) : (
      <Tag color={DURUM_RENGI[ozet.durum]}>{ozet.durum_adi}</Tag>
    );
  }
  return (
    <Space orientation="vertical" size={2}>
      <Typography.Link className="mono" onClick={onAc} style={{ whiteSpace: "nowrap" }}>
        {ozet.ilk_giris ?? "—"} – {ozet.son_cikis ?? "—"}
      </Typography.Link>
      {ozet.durum !== "TAM" && (
        <Tag color={DURUM_RENGI[ozet.durum]}>
          {ozet.durum_adi}
          {ozet.gec_dk > 0 && ` · ${ozet.gec_dk} dk${ozet.durum === "GEC" ? "" : " geç"}`}
        </Tag>
      )}
      {ozet.sirket_disi_qr && <Tag color="gold">QR · şirket dışı</Tag>}
    </Space>
  );
}

/** Pazartesiden pazara, kişi başına bir satır. Saate tıklayınca o gün açılır. */
function HaftalikTablo({ hafta, kisiId, onKisi, onGun }: {
  hafta: Dayjs; kisiId: number; onKisi: KisiSec; onGun: (gun: Dayjs) => void;
}) {
  const ilk = haftaBasi(hafta);
  const veri = useQuery({
    queryKey: ["pdks-hafta", ilk.format("YYYY-MM-DD")],
    queryFn: () => pdksApi.hafta(ilk.format("YYYY-MM-DD")),
    refetchInterval: ilk.isSame(haftaBasi(dayjs()), "day") ? 60_000 : false,
  });
  type Satir = HaftaToplu["satirlar"][number];
  return (
    <>
      <HataSatiri hata={veri.error} />
      <MesaiBilgisi mesai={veri.data?.mesai} />
      <Table<Satir>
        size="small"
        rowKey={(r) => r.kisi.id}
        loading={veri.isLoading}
        dataSource={(veri.data?.satirlar ?? []).filter((r) => kisiId === TUMU || r.kisi.id === kisiId)}
        pagination={false}
        scroll={{ x: "max-content" }}
        columns={[
          { ...kisiSutunu<Satir>(onKisi), fixed: "left" },
          ...Array.from({ length: 7 }, (_, i) => {
            const gun = ilk.add(i, "day");
            const anahtar = gun.format("YYYY-MM-DD");
            return {
              title: gun.format("ddd D MMM"),
              key: anahtar,
              render: (_v: unknown, r: Satir) => (
                <HaftaHucresi ozet={r.gunler.find((g) => g.gun === anahtar)} onAc={() => onGun(gun)} />
              ),
            };
          }),
          {
            title: "Toplam gecikme",
            dataIndex: "gec_dk",
            align: "right",
            sorter: (a, b) => a.gec_dk - b.gec_dk,
            render: (v: number) => (v ? sure(v) : "—"),
          },
          {
            title: "Toplam süre",
            dataIndex: "calisilan_dk",
            align: "right",
            sorter: (a, b) => a.calisilan_dk - b.calisilan_dk,
            render: (v: number) => (v ? sure(v) : "—"),
          },
        ]}
      />
    </>
  );
}

/** Tüm personelin ayı: kişi başına bir satır. */
function AylikToplu({ ay, onKisi }: { ay: Dayjs; onKisi: KisiSec }) {
  const veri = useQuery({
    queryKey: ["pdks-ay-toplu", ay.year(), ay.month() + 1],
    queryFn: () => pdksApi.ayToplu(ay.year(), ay.month() + 1),
  });
  type Satir = AyToplu["satirlar"][number];
  const sayacSutunu = (s: GunDurumu) => ({
    title: SAYAC_ADI[s],
    key: s,
    align: "right" as const,
    sorter: (a: Satir, b: Satir) => (a.sayac[s] ?? 0) - (b.sayac[s] ?? 0),
    render: (_: unknown, r: Satir) => r.sayac[s] ?? "—",
  });
  return (
    <>
      <HataSatiri hata={veri.error} />
      <MesaiBilgisi mesai={veri.data?.mesai} />
      <Table<Satir>
        size="small"
        rowKey={(r) => r.kisi.id}
        loading={veri.isLoading}
        dataSource={veri.data?.satirlar ?? []}
        pagination={false}
        scroll={{ x: "max-content" }}
        columns={[
          kisiSutunu<Satir>(onKisi),
          {
            title: "Geldiği gün",
            dataIndex: "gelinen_gun",
            align: "right",
            sorter: (a, b) => a.gelinen_gun - b.gelinen_gun,
          },
          sayacSutunu("TAM"),
          sayacSutunu("GEC"),
          {
            title: "Toplam gecikme",
            dataIndex: "gec_dk",
            align: "right",
            sorter: (a, b) => a.gec_dk - b.gec_dk,
            render: (v: number) => (v ? sure(v) : "—"),
          },
          sayacSutunu("GIRIS_YOK"),
          sayacSutunu("CIKIS_YOK"),
          sayacSutunu("KAYIT_YOK"),
          sayacSutunu("IZINLI"),
          {
            title: "Toplam süre",
            dataIndex: "calisilan_dk",
            align: "right",
            sorter: (a, b) => a.calisilan_dk - b.calisilan_dk,
            render: (v: number) => (v ? sure(v) : "—"),
          },
        ]}
      />
    </>
  );
}

/** Tek kişinin ayı, gün gün. */
function AylikKisi({ ay, kisiId }: { ay: Dayjs; kisiId?: number }) {
  const veri = useQuery({
    queryKey: ["pdks-ay", ay.year(), ay.month() + 1, kisiId],
    queryFn: () => pdksApi.ay(ay.year(), ay.month() + 1, kisiId),
  });
  const d = veri.data;
  return (
    <>
      <HataSatiri hata={veri.error} />
      <MesaiBilgisi mesai={veri.data?.mesai} />
      {d && <Sayaclar sayac={d.sayac} />}
      <Table<GunOzeti>
        size="small"
        rowKey="gun"
        loading={veri.isLoading}
        dataSource={d?.gunler ?? []}
        pagination={false}
        expandable={kayitAcilimi}
        columns={[
          { title: "Gün", dataIndex: "gun", render: (v: string) => dayjs(v).format("DD.MM ddd") },
          durumSutunu,
          ...saatSutunlari,
        ]}
      />
    </>
  );
}

type Gorunum = "gunluk" | "haftalik" | "aylik";

const GORUNUM_BIRIMI = { gunluk: "day", haftalik: "week", aylik: "month" } as const;
const GORUNUM_ADI = { gunluk: "gün", haftalik: "hafta", aylik: "ay" } as const;

function DevamTablosu() {
  const { kullanici } = useAuth();
  const [tarih, setTarih] = useState<Dayjs>(dayjs());
  const [gorunumSecimi, setGorunum] = useState<Gorunum>();
  const [kisiSecimi, setKisi] = useState<number>();
  const kisiler = useQuery({ queryKey: ["pdks-kisiler"], queryFn: pdksApi.kisiler });
  // Ekibi olan (yönetici, İK) sayfayı bugünkü tüm personelle açar; tek kişi kendi ayıyla.
  const ekipli = (kisiler.data?.length ?? 0) > 1;
  const gorunum = gorunumSecimi ?? (ekipli ? "gunluk" : "aylik");
  const kisiId = kisiSecimi ?? (ekipli ? TUMU : (kullanici?.id ?? TUMU));
  const birim = GORUNUM_BIRIMI[gorunum];
  const sonDonem =
    gorunum === "haftalik" ? haftaBasi(tarih).isSame(haftaBasi(dayjs()), "day") : tarih.isSame(dayjs(), birim);

  const kisininAyi = (id: number) => {
    setKisi(id);
    setGorunum("aylik");
  };
  const kaydir = (n: number) => setTarih((t) => (t.add(n, birim).isAfter(dayjs()) ? dayjs() : t.add(n, birim)));

  if (kisiler.isLoading) return <Spin />;
  return (
    <>
      <Space wrap style={{ marginBottom: 12 }}>
        <Segmented<Gorunum>
          value={gorunum}
          onChange={setGorunum}
          options={[
            { value: "gunluk", label: "Günlük" },
            { value: "haftalik", label: "Haftalık" },
            { value: "aylik", label: "Aylık" },
          ]}
        />
        {ekipli && (
          <Select
            showSearch
            optionFilterProp="label"
            style={{ width: 260 }}
            value={kisiId}
            onChange={setKisi}
            options={[
              { value: TUMU, label: `Tüm personel (${kisiler.data?.length})` },
              ...(kisiler.data ?? []).map((k) => ({ value: k.id, label: k.ad })),
            ]}
          />
        )}
        <Space.Compact>
          <Button icon={<LeftOutlined />} aria-label={`Önceki ${GORUNUM_ADI[gorunum]}`} onClick={() => kaydir(-1)} />
          <DatePicker
            picker={gorunum === "gunluk" ? "date" : gorunum === "haftalik" ? "week" : "month"}
            format={gorunum === "gunluk" ? "DD.MM.YYYY dddd" : gorunum === "haftalik" ? haftaAdi : "MMMM YYYY"}
            allowClear={false}
            value={tarih}
            onChange={(v) => v && setTarih(v.isAfter(dayjs()) ? dayjs() : v)}
            disabledDate={(v) => v.isAfter(dayjs(), birim)}
          />
          <Button
            icon={<RightOutlined />}
            aria-label={`Sonraki ${GORUNUM_ADI[gorunum]}`}
            disabled={sonDonem}
            onClick={() => kaydir(1)}
          />
        </Space.Compact>
      </Space>
      {gorunum === "gunluk" ? (
        <GunlukTablo gun={tarih} kisiId={kisiId} onKisi={kisininAyi} />
      ) : gorunum === "haftalik" ? (
        <HaftalikTablo
          hafta={tarih}
          kisiId={kisiId}
          onKisi={kisininAyi}
          onGun={(g) => {
            setTarih(g);
            setGorunum("gunluk");
          }}
        />
      ) : kisiId === TUMU ? (
        <AylikToplu ay={tarih} onKisi={kisininAyi} />
      ) : (
        <AylikKisi ay={tarih} kisiId={kisiId === kullanici?.id ? undefined : kisiId} />
      )}
    </>
  );
}

/** Kapıya asılacak QR sayfasını yeni pencerede açıp yazdırır (A5, tek sayfa). */
function qrYazdir(kapiAdi: string, kanvas: HTMLCanvasElement | null) {
  if (!kanvas) return;
  const resim = kanvas.toDataURL("image/png");
  const w = window.open("", "_blank", "width=720,height=960");
  if (!w) return;
  const kacis = (t: string) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] ?? c);
  w.document.write(`<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><title>${kacis(kapiAdi)} — PDKS QR</title>
<style>
@page { size: A5 portrait; margin: 12mm; }
body { font-family: Archivo, Arial, sans-serif; text-align: center; color: #1b2a4a; margin: 0; }
.logo { height: 64px; margin: 8mm 0 6mm; }
.qr { width: 92mm; height: 92mm; image-rendering: pixelated; }
h1 { font-size: 20pt; margin: 6mm 0 2mm; }
p { font-size: 13pt; margin: 2mm 0; }
.kapi { font-size: 11pt; color: #5b6b86; margin-top: 6mm; }
</style></head><body>
<img class="logo" src="${window.location.origin}/brand/denge-grup.svg" alt="">
<div><img class="qr" src="${resim}" alt="QR"></div>
<h1>İşe giriş ve çıkışta okutun</h1>
<p>Telefonunuzun kamerasını QR'a tutun, açılan ERP sayfasında düğmeye dokunun.</p>
<div class="kapi">${kacis(kapiAdi)}</div>
<script>window.onload = () => { window.print(); };</script>
</body></html>`);
  w.document.close();
}

function KapiQrPenceresi({ kapi, onKapat }: { kapi: PdksKapisi | null; onKapat: () => void }) {
  const adres = kapi?.qr_kodu ? kapiQrAdresi(kapi.qr_kodu) : "";
  return (
    <Modal
      open={!!kapi}
      title={kapi ? `${kapi.ad} — kapı QR'ı` : ""}
      onCancel={onKapat}
      footer={[
        <Button key="k" onClick={onKapat}>
          Kapat
        </Button>,
        <Button
          key="y"
          type="primary"
          icon={<PrinterOutlined />}
          onClick={() => kapi && qrYazdir(kapi.ad, document.querySelector<HTMLCanvasElement>("#pdks-kapi-qr canvas"))}
        >
          Yazdır
        </Button>,
      ]}
    >
      {kapi && (
        <Space orientation="vertical" align="center" style={{ width: "100%" }}>
          <div id="pdks-kapi-qr">
            <QRCode value={adres} size={260} type="canvas" errorLevel="M" bordered={false} />
          </div>
          <Typography.Text type="secondary" copyable={{ text: adres }} style={{ fontSize: 12 }}>
            {adres}
          </Typography.Text>
          <Typography.Paragraph type="secondary" style={{ textAlign: "center", marginBottom: 0 }}>
            Telefonun kendi kamerasıyla okutulunca ERP açılır; kişi oturum açıksa tek dokunuşla giriş ya da çıkış yapar.
            ERP'deki Mesai düğmesinden okutmak da çalışır.
          </Typography.Paragraph>
        </Space>
      )}
    </Modal>
  );
}

function Kapilar() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<{ ad: string; qr: string }>();
  const [yeniForm] = Form.useForm<{ ad: string }>();
  const [kamera, setKamera] = useState(false);
  const [gosterilen, setGosterilen] = useState<PdksKapisi | null>(null);
  const [konumlanan, setKonumlanan] = useState<PdksKapisi | null>(null);
  const liste = useQuery({ queryKey: ["pdks-kapilar"], queryFn: pdksApi.kapilar });
  const olustur = useMutation({
    mutationFn: (ad: string) => pdksApi.kapiOlustur(ad),
    onSuccess: (k) => {
      message.success(`${k.ad} için QR oluşturuldu`);
      yeniForm.resetFields();
      void qc.invalidateQueries({ queryKey: ["pdks-kapilar"] });
      setGosterilen({
        id: k.id, ad: k.ad, qr_kodu: k.qr_kodu, tanitildi: new Date().toISOString(),
        enlem: null, boylam: null, yaricap_m: 150,
      });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  const tanit = useMutation({
    mutationFn: (v: { ad: string; qr: string }) => pdksApi.kapiTanit(v.ad, v.qr),
    onSuccess: (k) => {
      message.success(`${k.ad} tanıtıldı`);
      form.resetFields();
      void qc.invalidateQueries({ queryKey: ["pdks-kapilar"] });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });
  const kaldir = useMutation({
    mutationFn: pdksApi.kapiKaldir,
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["pdks-kapilar"] }),
    onError: (e: ApiError) => void message.error(e.message),
  });

  return (
    <Space orientation="vertical" style={{ width: "100%" }} size="middle">
      <Card size="small" title="Yeni kapı QR'ı (telefon kamerasıyla okutulur)">
        <Typography.Paragraph type="secondary">
          ERP bu kapı için bir QR üretir; yazdırıp kapıya asın. Personel telefonunun kamerasıyla okuttuğunda ERP açılır,
          günün ilk okutması mesai başlangıcı, sonraki mesai bitişi olur. Kapının konumunu girin: telefonu
          bu konumdan uzakta olanın kaydı "şirket dışı" işaretlenir.
        </Typography.Paragraph>
        <Form form={yeniForm} layout="inline" onFinish={(v) => olustur.mutate(v.ad)}>
          <Form.Item name="ad" rules={[{ required: true, min: 2, message: "Kapı adı" }]}>
            <Input placeholder="Kapı adı (ör. Merkez ofis giriş)" style={{ width: 260 }} maxLength={80} />
          </Form.Item>
          <Button type="primary" htmlType="submit" icon={<QrcodeOutlined />} loading={olustur.isPending}>
            QR oluştur
          </Button>
        </Form>
      </Card>
      {liste.data?.some((k) => k.enlem == null) && (
        <Alert
          type="warning"
          showIcon
          title="Konumu girilmemiş kapı var. O kapıda okutanın şirkette olup olmadığı anlaşılamaz."
        />
      )}
      <Table
        size="small"
        rowKey="id"
        loading={liste.isLoading}
        dataSource={liste.data ?? []}
        pagination={false}
        locale={{ emptyText: "Henüz kapı yok" }}
        columns={[
          { title: "Kapı", dataIndex: "ad" },
          {
            title: "QR",
            key: "tur",
            render: (_: unknown, r: PdksKapisi) =>
              r.qr_kodu ? <Tag color="blue">ERP QR'ı · kamerayla</Tag> : <Tag>Mevcut QR · yalnız ERP içinden</Tag>,
          },
          {
            title: "Konum",
            key: "konum",
            render: (_: unknown, r: PdksKapisi) => (
              <Button size="small" danger={r.enlem == null} icon={<EnvironmentOutlined />} onClick={() => setKonumlanan(r)}>
                {r.enlem == null ? "Konum girin" : `${r.yaricap_m} m içinde`}
              </Button>
            ),
          },
          { title: "Eklendi", dataIndex: "tanitildi", render: (v: string) => dayjs(v).format("DD.MM.YYYY") },
          {
            title: "",
            key: "x",
            align: "right",
            render: (_: unknown, r: PdksKapisi) => (
              <Space size={4}>
                {r.qr_kodu && (
                  <Button size="small" icon={<PrinterOutlined />} onClick={() => setGosterilen(r)}>
                    QR / Yazdır
                  </Button>
                )}
                <Popconfirm title={`${r.ad} kaldırılsın mı? Kapıdaki QR artık kabul edilmez.`} onConfirm={() => kaldir.mutate(r.id)}>
                  <Button size="small" type="text" danger icon={<DeleteOutlined />} aria-label="Kaldır" />
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      <Collapse
        size="small"
        items={[
          {
            key: "mevcut",
            label: "Kapıdaki mevcut QR'ı tanıt (yalnız ERP'deki Mesai düğmesinden okutulur)",
            children: (
              <Form form={form} layout="inline" onFinish={(v) => tanit.mutate(v)}>
                <Form.Item name="ad" rules={[{ required: true, min: 2, message: "Kapı adı" }]}>
                  <Input placeholder="Kapı adı" style={{ width: 220 }} maxLength={80} />
                </Form.Item>
                <Form.Item name="qr" rules={[{ required: true, message: "QR'ı okutun" }]}>
                  <Space.Compact>
                    <Input.Password placeholder="QR içeriği" style={{ width: 200 }} visibilityToggle />
                    <Button icon={<QrcodeOutlined />} onClick={() => setKamera(true)} aria-label="Kamerayla okut" />
                  </Space.Compact>
                </Form.Item>
                <Button htmlType="submit" loading={tanit.isPending}>
                  Tanıt
                </Button>
              </Form>
            ),
          },
        ]}
      />
      <KameraOkuyucu
        acik={kamera}
        baslik="Kapıdaki QR'ı kameraya gösterin"
        onKapat={() => setKamera(false)}
        onOkundu={(m) => {
          setKamera(false);
          form.setFieldValue("qr", m);
        }}
      />
      {konumlanan && <KapiKonumPenceresi key={konumlanan.id} kapi={konumlanan} onKapat={() => setKonumlanan(null)} />}
      <KapiQrPenceresi kapi={gosterilen} onKapat={() => setGosterilen(null)} />
    </Space>
  );
}

export default function DevamPage() {
  const { yetkili } = useAuth();
  const yonetir = yetkili("pdks.yonet");
  return (
    <Card title="Devam Takibi">
      <Tabs
        destroyOnHidden
        items={[
          { key: "devam", label: "Giriş-çıkış", children: <DevamTablosu /> },
          ...(yonetir ? [{ key: "kapilar", label: "Kapı QR'ları", children: <Kapilar /> }] : []),
        ]}
      />
    </Card>
  );
}
