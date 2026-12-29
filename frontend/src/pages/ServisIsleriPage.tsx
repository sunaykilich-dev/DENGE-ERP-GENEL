/**
 * Servis İşleri — liste, Drawer, durum/bekleme/sonuç/tayin/onay pencereleri (TS-033, TS-036).
 *
 * - Görünüm SAP Fiori liste raporu (`fiori/ListeRaporu`, rehber §3): tür
 *   kategori şeridi, "Kayıt Sayısı", durum çubuğu (YENİ · TAYİN · İŞLEM …),
 *   radyo seçimli tablo ve alt eylem çubuğu (Liste, Saat Aç/Kapa, Tayin Et,
 *   İptal, Düzenle, PDF). Görünen dil "tayin"dir; API alanları (`atama`,
 *   `atanmamis`) aynı kalır. `ServisIsListesi` Planlı Bakım ekranında da
 *   kullanılır (PLANSIZ/PLANLI kategorileriyle).
 * - Liste SUNUCUDA süzülür ve sayfalanır (`X-Toplam-Kayit`); süzgeç URL'de
 *   durur ki panel kutusu (`?kpi=<kod>&donem=`) ve geri tuşu aynı listeyi açsın.
 * - Durum düğmeleri sunucunun `gecisler` listesinden (makine + uç + izin)
 *   çizilir; ekran kendi geçiş kuralı yazmaz. Yetkisiz düğme görünmez.
 * - Faz A: kapanmış iş YENİDEN AÇILMAZ (M1.7); "Bağlı yeni iş" bu işe bağlı
 *   yeni iş açar ve iki yönlü bağ ayrıntıda görünür. Tamamlanan işe "Kalite
 *   onayı" verilir (D3.4/G4.6); işte çalışmış kişiye düğme kapalıdır (sunucu
 *   da 403 döner). Süzgeçte "Kalite onayı bekleyenler" vardır.
 * - Rol testi tur 2 (KARARLAR 2026-11-04 §7.3/§7.4/§7.9/§7.13): tamamlanmış işte
 *   "Reddet / geri gönder" (gerekçe ≥10, İşlemde ya da Planlamada'ya döner);
 *   kalite onayı bekleyen listede çoklu seçimle "Seçilenleri onayla" (atlananlar
 *   nedeniyle gösterilir); yola çıkılmış işte "Yola çıkışı geri al" (gerekçeli);
 *   bağlı yeni işte bağ türü; "Teklif sunulacak" sonuç süzgeci.
 * - Her yazma isteği ekranda görülen durumu (`beklenen_durum`) ya da sürümü
 *   taşır; başkası değiştirdiyse sunucu 409 döner, kayıt yeniden yüklenir ve
 *   kullanıcıya "yenilendi" denir (sessiz üzerine yazma yok).
 * - 375 px: tablo yatay kayar, ikincil sütunlar gizlenir, Drawer tam ekran.
 */
import {
  ClockCircleOutlined,
  EditOutlined,
  FilePdfOutlined,
  PlusOutlined,
  ReloadOutlined,
  SafetyCertificateOutlined,
  StopOutlined,
  UnorderedListOutlined,
  UserAddOutlined,
  UserOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Checkbox,
  Collapse,
  Col,
  DatePicker,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Grid,
  Input,
  List,
  Modal,
  Popover,
  Radio,
  Row,
  Segmented,
  Select,
  Space,
  Tabs,
  Tag,
  Timeline,
  Tooltip,
  Typography,
} from "antd";
import type { MenuProps } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";

import { ApiError } from "../api/client";
import { BIRIM_ETIKETLERI, personelApi } from "../api/personel";
import { operasyonApi } from "../api/servisOperasyon";
import { gecenSure, servisZaman, ZAMAN_SORGULARI } from "../api/servisZaman";
import {
  DONEMLER,
  DURUM_RENKLERI,
  donemAraligiMetni,
  imzaYukle,
  KPI_ADLARI,
  ONAY_TURLERI,
  HABERLESME_NITELIKLERI,
  ONCELIK_ADLARI,
  ONCELIK_RENKLERI,
  teknikServisApi,
  BAGLI_IS_ILISKILERI,
  type AtamaSatiri,
  type Programlama,
  type BagliIsIliskisi,
  type BagliIsSatiri,
  type FormVerileri,
  type GecmisBilgi,
  type IsSatiri,
  type IsSuzgeci,
  type OnayGirdisi,
  type TopluKaliteSonucu,
  type UlasimBilgisi,
} from "../api/teknikServis";
import { useAuth } from "../auth/AuthContext";
import { useSirket } from "../auth/SirketContext";
import {
  beklemeNedeniAdi,
  durumGrubuBul,
  ONCELIK_ETIKETLERI,
  SERVIS_DURUM_GRUPLARI,
  SERVIS_KATEGORI_SIRASI,
  SERVIS_TUR_ETIKETLERI,
  servisDurumEtiketi,
  TAYIN,
  type FioriDurumGrubu,
} from "../fiori/etiketler";
import { IcerikCekmecesi } from "../fiori/icerikCekmecesi";
import ListeRaporu, { type FioriEylem, type FioriKategori } from "../fiori/ListeRaporu";
import { useYeniParametresi } from "../fiori/useYeniParametresi";
import { yerelOku, yerelYaz } from "../fiori/yerelDepo";
import EkYukleyici from "../components/EkYukleyici";
import { IsEkibiBelgeleri } from "../components/OzlukDosyasi";
import UlasimPenceresi, { ulasimGerekiyor } from "../components/UlasimPenceresi";
import { CihazlarBolumu } from "../components/CihazBilgileri";
import ServisFisiDugmesi, { fisTuru } from "../components/ServisFisiDugmesi";
import GuvenlikFormuDugmeleri, { guvenlikFormAdi, guvenlikFormluMu } from "../components/GuvenlikFormu";
import { ServisGozlemleri } from "../components/GozlemFormu";
import KayitGorevleri from "../components/KayitGorevleri";
import OncekiIsler from "../components/OncekiIsler";
import { PlanGecmisiSekmesi, ZamanSekmesi } from "../components/ServisIsSekmeleri";
import ImzaAlani, { tuvalPng } from "../components/ImzaAlani";
import ServisParcalari from "../components/ServisParcalari";
import { okumaDogrula, okumaGovdesi, OkumaliSeriAlani } from "../components/barkod/SeriAlani";
import { seriAnahtari } from "../components/SeriOkutucu";
import SlaEtiketi, { SlaKartiPenceresi, useSlaYururlukte } from "../components/SlaEtiketi";
import BakimFormu from "./BakimFormu";
import CihazBilgisiFormu from "./CihazBilgisiFormu";
import RoleMontajFormu from "./RoleMontajFormu";
import ServisIsFormu from "./ServisIsFormu";

const SAYFA_BOYU = 50;
const zaman = (d?: string | null) => (d ? dayjs(d).format("DD.MM.YYYY HH:mm") : "—");

function suzgecOku(p: URLSearchParams): IsSuzgeci {
  return {
    q: p.get("q") ?? undefined,
    birim: p.get("birim") ?? undefined,
    tur: p.get("tur") ?? undefined,
    oncelik: p.get("oncelik") ?? undefined,
    durum_grubu: p.get("durum_grubu") ?? undefined,
    durum: p.getAll("durum").length ? p.getAll("durum") : undefined,
    atanmamis: p.get("atanmamis") === "true" || undefined,
    kapali_dahil: p.get("kapali_dahil") === "true" || undefined,
    gecmis: p.get("gecmis") === "true" || undefined,
    kpi: p.get("kpi") ?? undefined,
    donem: p.get("donem") ?? undefined,
    alan: p.get("alan") ?? undefined,
    teknisyen_id: p.get("teknisyen_id") ? Number(p.get("teknisyen_id")) : undefined,
    // Ana Panel bağlantıları (2026-11-04 §4): şef süzgeci ve açılış tarih aralığı.
    sef_id: p.get("sef_id") ? Number(p.get("sef_id")) : undefined,
    bas: p.get("bas") ?? undefined,
    bit: p.get("bit") ?? undefined,
    musteri_id: p.get("musteri_id") ? Number(p.get("musteri_id")) : undefined,
    // Müşteri servis kartından tesis bazlı açık iş (TS-192) bağlantısı.
    adres_id: p.get("adres_id") ? Number(p.get("adres_id")) : undefined,
    siralama: p.get("siralama") ?? undefined,
    kalite: p.get("kalite") ?? undefined,
    sonuc: p.get("sonuc") ?? undefined,
  };
}

function suzgecYaz(s: IsSuzgeci): URLSearchParams {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(s)) {
    if (v === undefined || v === null || v === "" || v === false) continue;
    if (Array.isArray(v)) v.forEach((x) => p.append(k, String(x)));
    else p.set(k, String(v));
  }
  return p;
}

/** 409 = ekrandaki hâl eskidi: kullanıcıya söylenir, kayıt yenilenir. */
function useHata(yenile: () => void) {
  const { message } = App.useApp();
  return (e: unknown) => {
    if (e instanceof ApiError && e.status === 409) {
      message.warning(`${e.message}. Kayıt yeniden yüklendi.`, 5);
      yenile();
      return;
    }
    message.error((e as Error).message);
  };
}

/** Durum rozeti — SAP dilinde etiket (rehber §5); ipucunda sunucunun adı. */
function DurumEtiketi({ kod, sozluk, bekleme }: { kod: string; sozluk?: FormVerileri; bekleme?: string | null }) {
  const ad = sozluk?.durumlar.find((d) => d.kod === kod)?.ad ?? kod;
  return (
    <Tag color={DURUM_RENKLERI[kod]} title={ad} style={{ fontWeight: 600 }}>
      {servisDurumEtiketi(kod, bekleme)}
    </Tag>
  );
}

/** Tekil ya da ziyaret (çoklu iş) müşteri onayı penceresi (TS-036). */
function OnayPenceresi({
  isIdler,
  acik,
  kapat,
  bitti,
}: {
  isIdler: number[];
  acik: boolean;
  kapat: () => void;
  bitti: () => void;
}) {
  const { message } = App.useApp();
  const [form] = Form.useForm<OnayGirdisi & { form_ek_id?: number }>();
  const tur = Form.useWatch("tur", form);
  const [imzaBos, setImzaBos] = useState(true);
  const [gonderiliyor, setGonderiliyor] = useState(false);
  const imzaKutusu = useRef<HTMLDivElement | null>(null);
  const ziyaret = isIdler.length > 1;
  const formEkleri = useQuery({
    queryKey: ["ekler", "service_orders", isIdler[0]],
    queryFn: () =>
      fetch(`/api/ekler/service_orders/${isIdler[0]}`, { credentials: "same-origin" }).then(
        (r) => r.json() as Promise<{ id: number; kind: string; file_name: string }[]>,
      ),
    enabled: acik && tur === "BASILI_FORM",
  });

  useEffect(() => {
    if (acik) {
      form.resetFields();
      setImzaBos(true);
    }
  }, [acik, form]);

  async function gonder(v: OnayGirdisi & { form_ek_id?: number }) {
    setGonderiliyor(true);
    try {
      let ekId: number | null = null;
      if (v.tur === "IMZA") {
        const png = await tuvalPng(imzaKutusu.current);
        if (!png || imzaBos) throw new Error("Müşteri imzası çizilmedi");
        ekId = await imzaYukle(isIdler[0], png);
      } else if (v.tur === "BASILI_FORM") {
        ekId = v.form_ek_id ?? null;
      }
      const govde: OnayGirdisi = {
        tur: v.tur,
        imzalayan_ad: v.imzalayan_ad || null,
        imzalayan_unvan: v.imzalayan_unvan || null,
        eksik_nedeni: v.eksik_nedeni || null,
        ek_id: ekId,
      };
      if (ziyaret) await teknikServisApi.ziyaretOnayi(isIdler, govde);
      else await teknikServisApi.onayAl(isIdler[0], govde);
      message.success(ziyaret ? `${isIdler.length} işe ziyaret onayı yazıldı` : "Onay kaydedildi");
      bitti();
    } catch (e) {
      message.error((e as Error).message);
    } finally {
      setGonderiliyor(false);
    }
  }

  return (
    <Modal
      title={ziyaret ? `Ziyaret onayı (${isIdler.length} iş)` : "Müşteri onayı"}
      open={acik}
      onCancel={kapat}
      onOk={() => form.submit()}
      okText="Kaydet"
      cancelText="Vazgeç"
      confirmLoading={gonderiliyor}
      destroyOnHidden
    >
      {ziyaret && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message="Ziyaret onayı yalnız aynı müşteri, aynı lokasyon ve aynı gündeki işlere verilir."
        />
      )}
      <Typography.Paragraph type="secondary" style={{ fontSize: 12 }}>
        Onay değiştirilemez; yeni onay öncekini geçersiz kılar ve ikisi de geçmişte kalır.
      </Typography.Paragraph>
      <Form form={form} layout="vertical" onFinish={(v) => void gonder(v)} initialValues={{ tur: "IMZA" }}>
        <Form.Item name="tur" label="Onay biçimi">
          <Radio.Group options={ONAY_TURLERI.map((t) => ({ value: t.kod, label: t.ad }))} />
        </Form.Item>
        {(tur === "IMZA" || tur === "SOZLU" || tur === "BASILI_FORM") && (
          <Row gutter={8}>
            <Col xs={24} sm={14}>
              <Form.Item
                name="imzalayan_ad"
                label="Onaylayan"
                rules={
                  tur === "BASILI_FORM" ? [] : [{ required: true, whitespace: true, message: "Ad zorunlu" }]
                }
              >
                <Input maxLength={120} />
              </Form.Item>
            </Col>
            <Col xs={24} sm={10}>
              <Form.Item name="imzalayan_unvan" label="Unvan">
                <Input maxLength={80} />
              </Form.Item>
            </Col>
          </Row>
        )}
        {tur === "IMZA" && (
          <div ref={imzaKutusu}>
            <Form.Item label="İmza">
              <ImzaAlani onDegisti={setImzaBos} />
            </Form.Item>
          </div>
        )}
        {tur === "BASILI_FORM" && (
          <Form.Item
            name="form_ek_id"
            label="İmzalı formun fotoğrafı"
            extra="Önce 'Ekler' sekmesinden 'Servis formu' olarak yükleyin."
            rules={[{ required: true, message: "Formun ekini seçin" }]}
          >
            <Select
              loading={formEkleri.isFetching}
              options={(formEkleri.data ?? [])
                .filter((e) => e.kind === "SERVIS_FORMU")
                .map((e) => ({ value: e.id, label: e.file_name }))}
            />
          </Form.Item>
        )}
        {tur === "ALINAMADI" && (
          <Form.Item
            name="eksik_nedeni"
            label="Neden alınamadı?"
            rules={[{ required: true, whitespace: true, message: "Neden zorunlu" }]}
          >
            <Input.TextArea rows={2} maxLength={300} />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}

// --- Tayin (API: atama) ------------------------------------------------------------------

function AtamaPenceresi({
  birim,
  isIdler,
  mevcut,
  acik,
  kapat,
  bitti,
}: {
  birim: string;
  isIdler: number[];
  mevcut: AtamaSatiri[];
  acik: boolean;
  kapat: () => void;
  bitti: () => void;
}) {
  const { message } = App.useApp();
  const toplu = isIdler.length > 1;
  const [kisiler, setKisiler] = useState<number[]>([]);
  const [sorumlu, setSorumlu] = useState<number | undefined>();
  const [mod, setMod] = useState<"EKLE" | "DEGISTIR">("DEGISTIR");
  const aday = useQuery({
    queryKey: ["atanabilir", birim],
    queryFn: () => personelApi.atanabilir(birim),
    enabled: acik && !!birim,
  });

  useEffect(() => {
    if (acik) {
      setKisiler(mevcut.map((m) => m.user_id));
      setSorumlu(mevcut.find((m) => m.is_lead)?.user_id);
      setMod("DEGISTIR");
    }
  }, [acik, mevcut]);

  const rolu = (id: number): "SEF" | "TEKNISYEN" =>
    aday.data?.find((k) => k.id === id)?.saha_rolu === "SEF" ? "SEF" : "TEKNISYEN";

  const kaydet = useMutation({
    mutationFn: () => {
      const satirlar: AtamaSatiri[] = kisiler.map((id) => ({
        user_id: id,
        rol: rolu(id),
        is_lead: id === sorumlu,
      }));
      return toplu
        ? teknikServisApi.topluAta(isIdler, satirlar, mod).then((r) => r.uyarilar ?? [])
        : teknikServisApi.ataUyarili(isIdler[0], satirlar).then((r) => r.uyarilar);
    },
    onSuccess: (uyarilar: string[]) => {
      message.success(toplu ? `${isIdler.length} işe ekip tayin edildi` : "Ekip tayin edildi");
      if (uyarilar.length) {
        // TS-198 / E08-22: yetkinlik eksikliği tayini engellemez, yalnız uyarır.
        Modal.warning({
          title: TAYIN.yetkinlikUyarisiylaTayinEdildi,
          content: (
            <ul style={{ paddingLeft: 18, margin: 0 }}>
              {uyarilar.map((u) => (
                <li key={u}>{u}</li>
              ))}
            </ul>
          ),
        });
      }
      bitti();
    },
    onError: (e: Error) => void message.error(e.message),
  });

  const secenekler = (aday.data ?? []).map((k) => ({
    value: k.id,
    label: `${k.ad}${k.giris_acik ? "" : " (girişsiz)"} · ${k.saha_rolu}`,
  }));

  return (
    <Modal
      title={toplu ? `${TAYIN.topluTayin} (${isIdler.length} iş)` : TAYIN.ekipTayini}
      open={acik}
      onCancel={kapat}
      onOk={() => kaydet.mutate()}
      okText="Kaydet"
      cancelText="Vazgeç"
      confirmLoading={kaydet.isPending}
      destroyOnHidden
    >
      <Space orientation="vertical" style={{ width: "100%" }}>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {BIRIM_ETIKETLERI[birim] ?? birim} biriminin tayin edilebilir saha personeli. Sorumlu
          teknisyen ya da şef olabilir; açık sayacı olan kişi ekipten çıkarılamaz.
        </Typography.Text>
        {toplu && (
          <Radio.Group
            value={mod}
            onChange={(e) => setMod(e.target.value)}
            options={[
              { value: "DEGISTIR", label: "Tayini bununla değiştir" },
              { value: "EKLE", label: "Mevcut tayine ekle" },
            ]}
          />
        )}
        <Select
          mode="multiple"
          style={{ width: "100%" }}
          placeholder="Tayin edilecek personeli seçin"
          loading={aday.isFetching}
          value={kisiler}
          onChange={(v) => {
            setKisiler(v);
            if (sorumlu && !v.includes(sorumlu)) setSorumlu(undefined);
          }}
          options={secenekler}
          optionFilterProp="label"
        />
        <Select
          allowClear
          style={{ width: "100%" }}
          placeholder="Sorumlu (teknisyen ya da şef)"
          value={sorumlu}
          onChange={setSorumlu}
          options={secenekler.filter((s) => kisiler.includes(s.value))}
        />
      </Space>
    </Modal>
  );
}

// --- Detay Drawer ----------------------------------------------------------------------

type Pencere =
  | null
  | "duzenle"
  | "genel"
  | "bekleme"
  | "bekleme_bitir"
  | "sonuc"
  | "kapat"
  | "iptal"
  | "bagli_is"
  | "kalite"
  | "kalite_red"
  | "yola_geri"
  | "geri_al"
  | "atama"
  | "onay";

/** Alt eylem çubuğundan gelen "detayı aç ve şu pencereyi göster" isteği. */
export interface PencereIstegi {
  /** "gecis": listedeki satır menüsünden seçilen, bilgi isteyen geçiş (uc + hedef). */
  pencere: "duzenle" | "iptal" | "kalite" | "gecis";
  uc?: string;
  hedef?: string;
  /** Aynı pencere ikinci kez istenince de çalışsın diye artan sayaç. */
  n: number;
}

/** Bağlı iş bağlantısı: kapsam dışı iş maskeli (tıklanamaz). */
function BagliIsBaglantisi({ s, ac }: { s: BagliIsSatiri; ac?: (id: number) => void }) {
  if (s.kapsam_disi || s.id == null || !ac) return <Tag>{s.so_no}</Tag>;
  const id = s.id;
  return (
    <Button type="link" size="small" style={{ padding: 0 }} onClick={() => ac(id)}>
      {s.so_no}
    </Button>
  );
}

/** Planlama ekranı da kullanır (KPI listesi / takvim kartından işi açmak, 2026-11-18). */
export function IsDetayCekmecesi({
  id,
  sozluk,
  kapat,
  istek,
  isAc,
}: {
  id: number;
  sozluk?: FormVerileri;
  kapat: () => void;
  istek?: PencereIstegi | null;
  /** Başka bir işin ayrıntısını aç (bağlı iş bağlantıları). */
  isAc?: (id: number) => void;
}) {
  const { yetkili, kullanici } = useAuth();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const git = useNavigate();
  const ekran = Grid.useBreakpoint();
  const [pencere, setPencere] = useState<Pencere>(null);
  const [hedef, setHedef] = useState<string | null>(null);
  const [sureEksikSoruldu, setSureEksikSoruldu] = useState<string | null>(null);
  const [form] = Form.useForm();
  const [notMetni, setNotMetni] = useState("");
  const [bakimFormuAcik, setBakimFormuAcik] = useState(false);
  const [roleFormuAcik, setRoleFormuAcik] = useState(false);
  const [cihazFormuAcik, setCihazFormuAcik] = useState(false);
  const [slaKartiAcik, setSlaKartiAcik] = useState(false);

  const detay = useQuery({ queryKey: ["servis-is", id], queryFn: () => teknikServisApi.getir(id) });
  // SLA kartı (TS-081/084): etiket sunucudan; PB ve atölye işleri SLA dışı.
  const slaTabi = !!detay.data && !["PB", "ATOLYE"].includes(detay.data.tur);
  const slaKarti = useQuery({
    queryKey: ["is-sla", id],
    queryFn: () => operasyonApi.isSla(id),
    enabled: slaTabi,
  });
  // SLA yürürlükte değilken "SLA kartı" düğmesi gizli; tekrar arıza teyidi gibi
  // kapanış bilgisi istenirse (sunucu `kapanis_icin_gerekenler`) yine görünür.
  const slaYururlukte = useSlaYururlukte();
  const slaKartiGerekli = (slaKarti.data?.kapanis_icin_gerekenler.length ?? 0) > 0;
  const gecmis = useQuery({ queryKey: ["servis-is-gecmis", id], queryFn: () => teknikServisApi.gecmis(id) });
  const onaylar = useQuery({ queryKey: ["servis-is-onay", id], queryFn: () => teknikServisApi.onaylar(id) });
  const beklemeler = useQuery({
    queryKey: ["servis-is-bekleme", id],
    queryFn: () => teknikServisApi.beklemeler(id),
  });

  const yenile = () => {
    void qc.invalidateQueries({ queryKey: ["servis-is", id] });
    void qc.invalidateQueries({ queryKey: ["servis-is-gecmis", id] });
    void qc.invalidateQueries({ queryKey: ["servis-is-onay", id] });
    void qc.invalidateQueries({ queryKey: ["servis-is-bekleme", id] });
    void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
    void qc.invalidateQueries({ queryKey: ["is-sla", id] });
  };
  const hata = useHata(yenile);
  const d = detay.data;
  const birim = d?.birim;

  const arizaNedenleri = useQuery({
    queryKey: ["ariza-nedenleri", birim],
    queryFn: () => teknikServisApi.arizaNedenleri(birim as string),
    enabled: !!birim && pencere === "sonuc",
  });

  const pencereAc = (p: Pencere, h: string | null = null) => {
    form.resetFields();
    setSureEksikSoruldu(null);
    setHedef(h);
    setPencere(p);
  };
  const pencereKapat = () => setPencere(null);

  // KARARLAR 2026-11-20 §1: saha işinde işleme alırken ulaşım, yerinde
  // tamamlarken aracın son km'si önce sorulur (kural sunucuda).
  const [ulasim, setUlasim] = useState<{
    bilgi: UlasimBilgisi;
    mod: "baslangic" | "bitis";
    v: Record<string, unknown>;
  } | null>(null);
  const ulasimlaIslem = async (v: Record<string, unknown>) => {
    if (d) {
      const mod =
        pencere === "genel" && hedef === "ISLEMDE"
          ? "baslangic"
          : pencere === "sonuc" &&
              v.cozum_kanali === "YERINDE" &&
              (v.sonuc === "COZULDU" || v.sonuc === "COZULEMEDI")
            ? "bitis"
            : null;
      if (mod) {
        try {
          const b = await ulasimGerekiyor(d.id, mod);
          if (b) {
            setUlasim({ bilgi: b, mod, v });
            return;
          }
        } catch (e) {
          message.error((e as Error).message);
          return;
        }
      }
    }
    islem.mutate(v);
  };

  const islem = useMutation({
    mutationFn: async (v: Record<string, unknown>) => {
      if (!d) throw new Error("Kayıt yok");
      const beklenen = d.status;
      switch (pencere) {
        case "genel":
          return teknikServisApi.durum(d.id, hedef as string, beklenen, (v.gerekce as string) || undefined);
        case "bekleme":
          return teknikServisApi.beklet(d.id, {
            neden: v.neden as string,
            aciklama: (v.aciklama as string) || undefined,
            beklenen_durum: beklenen,
            beklenen_bitis_at: v.beklenen_bitis_at ? dayjs(v.beklenen_bitis_at as string).toISOString() : null,
          });
        case "bekleme_bitir":
          return teknikServisApi.beklemeyiBitir(d.id, (v.not as string) || undefined);
        case "sonuc":
          return teknikServisApi.sonuc(d.id, {
            sonuc: v.sonuc as string,
            cozum_kanali: v.cozum_kanali as string,
            yapilan_islem: (v.yapilan_islem as string).trim(),
            ariza_nedeni_id: (v.ariza_nedeni_id as number) ?? null,
            saha_seri_no: (v.saha_seri_no as string) || null,
            saha_bolge: (v.saha_bolge as string) || null,
            sure_eksik_onay: !!v.sure_eksik_onay,
            kapanis_okuma: okumaGovdesi(v.kapanis_okuma as Parameters<typeof okumaGovdesi>[0]),
          });
        case "kapat":
          return teknikServisApi.kapat(d.id, beklenen, (v.gerekce as string) || undefined);
        case "iptal":
          return teknikServisApi.iptal(d.id, v.gerekce as string, beklenen);
        case "kalite":
          return teknikServisApi.kaliteOnayi(d.id, d.version, (v.not as string)?.trim() || undefined);
        case "kalite_red":
          return teknikServisApi.kaliteReddi(
            d.id,
            d.version,
            (v.gerekce as string).trim(),
            (v.hedef as "ISLEMDE" | "PLANLAMADA") ?? "PLANLAMADA",
          );
        case "yola_geri":
          return teknikServisApi.yolaCikisGeriAl(d.id, d.version, (v.gerekce as string).trim());
        case "geri_al":
          return teknikServisApi.geriAl(d.id, d.version, hedef as string, (v.gerekce as string).trim());
        case "bagli_is":
          return teknikServisApi.bagliYeniIs(d.id, {
            konu: (v.konu as string).trim(),
            aciklama: (v.aciklama as string)?.trim() || null,
            talep_kanali: v.talep_kanali as string,
            iletisim_ad: (v.iletisim_ad as string)?.trim() || null,
            iletisim_telefon: (v.iletisim_telefon as string)?.trim() || null,
            // Çok cihazlı eski işte yeni işin TEK cihazı seçilir (M1.6).
            ...(d.seriler.length > 1 ? { seriler: v.seri ? [v.seri as string] : [] } : {}),
            // Rol testi tur 2 (B8): bağın türü; boşsa yalnız "devamı" bağı.
            iliski_turu: (v.iliski_turu as BagliIsIliskisi) ?? null,
          });
        default:
          throw new Error("Bilinmeyen işlem");
      }
    },
    onSuccess: (sonuc) => {
      if (pencere === "bagli_is" && sonuc && typeof sonuc === "object" && "so_no" in sonuc) {
        pencereKapat();
        yenile();
        // Rol testi B8: "yalnız kendi işleri" kapsamındaki kişi tayinsiz yeni işi
        // göremez (sunucu 404); ayrıntıyı açıp hata göstermek yerine söylenir.
        if (kullanici?.role.scope === "KENDI_ISLERI") {
          message.info(
            `Bağlı yeni iş açıldı: ${sonuc.so_no}. Tayin için şefe iletildi; size tayin edilince İşlerim'de görünür.`,
            6,
          );
          return;
        }
        message.success(`Bağlı yeni iş açıldı: ${sonuc.so_no}`);
        if (isAc) isAc(sonuc.id);
        return;
      }
      if (pencere === "sonuc" && sonuc && typeof sonuc === "object" && "sonuc" in sonuc && sonuc.sonuc?.kapanis_seri_farkli) {
        message.warning("Kapanışta okutulan seri açılıştaki seriden farklı; kayda not düşüldü.", 6);
      }
      message.success(
        pencere === "kalite_red"
          ? "Kalite reddedildi; iş düzeltme için geri gönderildi"
          : pencere === "yola_geri"
            ? "Yola çıkış geri alındı; iş Tayin Edildi durumuna döndü"
            : "Kaydedildi",
      );
      pencereKapat();
      yenile();
    },
    onError: (e: Error) => {
      // TS-076 (D1-G kancası): süre kaydı eksik/kısmi işte kapanış ayrıca onay ister.
      if (pencere === "sonuc" && e instanceof ApiError && e.status === 409 && /süre kaydı/i.test(e.message)) {
        setSureEksikSoruldu(e.message);
        return;
      }
      hata(e);
    },
  });

  const notEkle = useMutation({
    mutationFn: () => teknikServisApi.notEkle(id, notMetni.trim()),
    onSuccess: () => {
      setNotMetni("");
      void qc.invalidateQueries({ queryKey: ["servis-is-gecmis", id] });
    },
    onError: (e: Error) => void message.error(e.message),
  });

  // Alt çubuktaki Düzenle / İptal: kayıt yüklenince ilgili pencere açılır;
  // geçiş sunucunun `gecisler` listesinde yoksa (yetki/durum) söylenir.
  const islenenIstek = useRef(0);
  useEffect(() => {
    if (!istek || !d || istek.n === islenenIstek.current) return;
    islenenIstek.current = istek.n;
    if (istek.pencere === "duzenle") {
      if (yetkili("servis.yaz") && d.status !== "IPTAL") pencereAc("duzenle");
      else message.warning("Bu iş düzenlenemez");
      return;
    }
    if (istek.pencere === "kalite") {
      if (d.kalite.verebilir) pencereAc("kalite");
      else message.warning(d.kalite.engel ?? "Bu işe kalite onayı verilemez");
      return;
    }
    if (istek.pencere === "gecis") {
      // Satır menüsünden: geçiş hâlâ geçerliyse (iş arada değişmiş olabilir) penceresi açılır.
      const g = (d.gecisler ?? []).find((x) => x.uc === istek.uc && x.hedef === istek.hedef && x.yetkili);
      if (g) gecisTiklandi(g.uc, g.hedef);
      else message.warning("Bu geçiş artık uygulanamıyor; iş başka bir duruma geçmiş olabilir");
      return;
    }
    const g = (d.gecisler ?? []).find((x) => x.uc === "iptal" && x.yetkili);
    if (g) pencereAc("iptal", g.hedef);
    else message.warning("Bu iş bu durumda iptal edilemez");
    // pencereAc her çizimde yeniden üretilir; istek sayacı tek kez işlenir.
  }, [istek, d]);

  if (detay.isError) {
    return (
      <Drawer open onClose={kapat} title="Servis işi" width={ekran.md ? 760 : "100%"}>
        <Empty description={(detay.error as Error).message} />
      </Drawer>
    );
  }

  // `yazabilir`: iş açan/başlığını düzenleyen (`servis.yaz`). `sahaYazabilir`: işe not,
  // ek, onay, bekleme girer — saha teknisyeni (`servis.saha_yaz`) da (2026-12-03).
  const yazabilir = yetkili("servis.yaz");
  const sahaYazabilir = yazabilir || yetkili("servis.saha_yaz");
  const kapali = d ? ["TAMAMLANDI", "KAPATILDI", "IPTAL"].includes(d.status) : false;
  const ekYazabilir = sahaYazabilir && (!kapali || yetkili("servis.kapat"));
  const gecisDugmeleri = (d?.gecisler ?? []).filter((g) => g.yetkili);

  const gecisTiklandi = (uc: string, h: string) => {
    if (uc === "planla") {
      git(`/servis-planlama?is=${id}`);
      return;
    }
    // Rol testi tur 2 (§7.4): yola çıkılmış işte PLANLANDI'ya dönüş kendi ucundan.
    if (uc === "yola_cikis_geri_al") {
      pencereAc("yola_geri", h);
      return;
    }
    const harita: Record<string, Pencere> = {
      genel: "genel",
      bekleme: "bekleme",
      sonuc: "sonuc",
      kapat: "kapat",
      iptal: "iptal",
      geri_al: "geri_al",
    };
    pencereAc(harita[uc] ?? null, h);
  };

  const pencereBasligi: Record<string, string> = {
    genel: `Durum: ${sozluk?.durumlar.find((x) => x.kod === hedef)?.ad ?? hedef ?? ""}`,
    bekleme: "Beklemeye al",
    bekleme_bitir: "Beklemeyi bitir",
    sonuc: "Sonuç gir ve tamamla",
    kapat: "İşi kapat",
    iptal: "İşi iptal et",
    bagli_is: "Bu işe bağlı yeni iş aç",
    kalite: "Ekip lideri onayı",
    kalite_red: "Kaliteyi reddet / geri gönder",
    yola_geri: "Yola çıkışı geri al",
    geri_al: `Durumu değiştir: ${sozluk?.durumlar.find((x) => x.kod === hedef)?.ad ?? hedef ?? ""}`,
  };
  const iliski = d?.iliskili_isler;
  const sureEksik = !!d && kapali && ["EKSIK", "KISMI"].includes(d.sure_durumu);
  const kanallar = (sozluk?.talep_kanallari ?? []).filter((k) => k.kod !== "BAKIM_OTOMATIK");
  const bagliIsBaslangic =
    d && pencere === "bagli_is"
      ? {
          konu: d.konu,
          talep_kanali: d.talep_kanali && d.talep_kanali !== "BAKIM_OTOMATIK" ? d.talep_kanali : undefined,
          iletisim_ad: d.iletisim_ad ?? undefined,
          iletisim_telefon: d.iletisim_telefon ?? undefined,
          seri: d.seriler.length > 1 ? undefined : d.seriler[0]?.seri_no,
          // Bakımdan açılan bağlı iş çoğunlukla bulgudur; arıza işinde seçim
          // kullanıcıya bırakılır (yanlışlıkla "tekrar arıza" sayılmasın).
          iliski_turu: ["PB", "PLANSIZ_BAKIM"].includes(d.tur) ? "BAKIM_BULGUSU" : undefined,
        }
      : undefined;
  // Kalite reddi: yalnız tamamlanmış, kapatılmamış, onaysız saha işi (atölye
  // işi atölye kaydından düzeltilir — sunucu 409).
  const reddedilebilir =
    !!d && d.kalite.bekliyor && d.status === "TAMAMLANDI" && d.kategori !== "ATOLYE";
  // Kayıtlı irtibat kişisinin telefonu varsa ad/telefon boş bırakılabilir.
  const irtibatTam = !!d?.irtibat?.full_name && !!d?.irtibat?.telefon;

  return (
    <Drawer
      open
      onClose={kapat}
      width={ekran.md ? 760 : "100%"}
      title={
        d ? (
          <Space wrap size={4}>
            <Typography.Text strong copyable>
              {d.so_no}
            </Typography.Text>
            <DurumEtiketi kod={d.status} sozluk={sozluk} bekleme={d.bekleme?.neden_adi} />
            {d.oncelik !== "NORMAL" && <Tag color={ONCELIK_RENKLERI[d.oncelik]}>{ONCELIK_ADLARI[d.oncelik]}</Tag>}
            {slaTabi && <SlaEtiketi sla={slaKarti.data?.sla} />}
          </Space>
        ) : (
          "Servis işi"
        )
      }
      extra={
        <Space>
          <Button icon={<ReloadOutlined />} onClick={yenile} aria-label="Yenile" />
          {/* 2026-12-03: Güvenlik işinde fiş/servis formu yerine Denge kâğıt formları. */}
          {d && guvenlikFormluMu(d.birim) && (
            <GuvenlikFormuDugmeleri
              isId={d.id}
              tur={d.tur}
              etiket={ekran.sm}
            />
          )}
          {d && !guvenlikFormluMu(d.birim) && (
            <Button icon={<FilePdfOutlined />} href={teknikServisApi.servisFormuYolu(d.id)} target="_blank">
              {ekran.sm ? "Servis formu" : ""}
            </Button>
          )}
          {d && !guvenlikFormluMu(d.birim) && fisTuru(d.tur) && (
            <ServisFisiDugmesi
              id={d.id}
              tur={fisTuru(d.tur)!}
              fiyatli={yetkili("teklif.gor") || yetkili("maliyet.gor")}
              etiket={ekran.sm}
            />
          )}
        </Space>
      }
      loading={detay.isLoading}
    >
      {d && (
        <Space orientation="vertical" style={{ width: "100%" }} size="middle">
          <Space wrap>
            {gecisDugmeleri.map((g) => (
              <Button
                key={g.hedef}
                type={g.uc === "sonuc" || g.uc === "kapat" ? "primary" : "default"}
                danger={g.uc === "iptal"}
                onClick={() => gecisTiklandi(g.uc, g.hedef)}
              >
                {g.uc === "sonuc"
                  ? "Sonuç gir"
                  : g.uc === "kapat"
                    ? "Kapat"
                    : g.uc === "iptal"
                      ? "İptal et"
                      : g.uc === "planla"
                        ? "Planla"
                        : g.uc === "yola_cikis_geri_al"
                          ? "Yola çıkışı geri al"
                          : g.uc === "geri_al"
                            ? `${g.ad} durumuna al`
                            : g.uc === "bekleme" && kapali
                              ? "Askıya al"
                              : g.ad}
              </Button>
            ))}
            {d.kalite.bekliyor && yetkili("servis.kalite_onay") && (
              <Tooltip title={d.kalite.verebilir ? "Tamamlanan işi kalite yönünden onayla" : d.kalite.engel}>
                <Button
                  icon={<SafetyCertificateOutlined />}
                  disabled={!d.kalite.verebilir}
                  onClick={() => pencereAc("kalite")}
                >
                  Ekip lideri onayı
                </Button>
              </Tooltip>
            )}
            {reddedilebilir && yetkili("servis.kalite_onay") && (
              <Tooltip
                title={
                  d.kalite.verebilir
                    ? "Kalite uygun değil: gerekçeyle düzeltmeye ya da yeniden ziyarete geri gönder"
                    : d.kalite.engel
                }
              >
                <Button danger disabled={!d.kalite.verebilir} onClick={() => pencereAc("kalite_red")}>
                  Reddet / geri gönder
                </Button>
              </Tooltip>
            )}
            {yazabilir && kapali && (
              <Tooltip title="Arızanın devamı için bu işe bağlı yeni iş açılır">
                <Button icon={<PlusOutlined />} onClick={() => pencereAc("bagli_is")}>
                  Bağlı yeni iş
                </Button>
              </Tooltip>
            )}
            {d.status === "BEKLEMEDE" && sahaYazabilir && (
              <Button onClick={() => pencereAc("bekleme_bitir")}>Beklemeyi bitir</Button>
            )}
            {yazabilir && !["IPTAL"].includes(d.status) && (
              <Button onClick={() => pencereAc("duzenle")}>Düzenle</Button>
            )}
            {yetkili("servis.planla") && !kapali && (
              <Button icon={<UserAddOutlined />} onClick={() => pencereAc("atama")}>
                {d.ekip.length ? TAYIN.tayiniDegistir : TAYIN.tayinEt}
              </Button>
            )}
            {sahaYazabilir && !["IPTAL", "KAPATILDI"].includes(d.status) && (
              <Button onClick={() => pencereAc("onay")}>Müşteri onayı</Button>
            )}
            {/* Rol testi tur 2 (§7.5): sözleşmesiz bakımda (PLANSIZ_BAKIM) da form açılır. */}
            {["PB", "PLANSIZ_BAKIM"].includes(d.tur) && (
              <Button type="dashed" onClick={() => setBakimFormuAcik(true)}>
                Bakım Formu
              </Button>
            )}
            {/* KARARLAR §10: Haberleşme kurulum/montaj işinde zorunlu, kapanışı engeller. */}
            {d.role_montaj_eksik != null && (
              <Button
                type="dashed"
                danger={d.role_montaj_eksik.length > 0}
                onClick={() => setRoleFormuAcik(true)}
              >
                Röle Montaj Bilgileri
              </Button>
            )}
            {/* KARARLAR §12: arıza işinde kütükten seri / kayıtlı frekans; eksikse kapanmaz. */}
            {d.cihaz_bilgisi_eksik != null && (
              <Button
                type="dashed"
                danger={d.cihaz_bilgisi_eksik.length > 0}
                onClick={() => setCihazFormuAcik(true)}
              >
                {d.cihaz_bilgisi_kurali === "FREKANS" ? "Cihaz ve frekans" : "Cihaz seri no"}
              </Button>
            )}
            {slaTabi && (slaYururlukte || slaKartiGerekli) && (
              <Button
                danger={slaKartiGerekli}
                onClick={() => setSlaKartiAcik(true)}
              >
                SLA kartı
              </Button>
            )}
            {yetkili("teklif.yaz") && !["IPTAL", "KAPATILDI"].includes(d.status) && (
              <Button onClick={() => git(`/teklifler?servis_isi=${d.id}`)}>Teklif hazırla</Button>
            )}
          </Space>
          {slaKarti.data && slaKarti.data.kapanis_icin_gerekenler.length > 0 && (
            <Alert
              type="warning"
              showIcon
              title="Kapatmadan önce SLA kartından kapanış bilgisi girilmeli"
              action={
                <Button size="small" onClick={() => setSlaKartiAcik(true)}>
                  Gir
                </Button>
              }
            />
          )}
          <SlaKartiPenceresi
            soId={slaKartiAcik ? d.id : null}
            onKapat={() => {
              setSlaKartiAcik(false);
              void qc.invalidateQueries({ queryKey: ["is-sla", id] });
            }}
          />
          <CihazBilgisiFormu
            soId={cihazFormuAcik ? d.id : null}
            kapali={["KAPATILDI", "IPTAL"].includes(d.status)}
            onKapat={() => {
              setCihazFormuAcik(false);
              yenile();
            }}
          />
          <RoleMontajFormu
            soId={roleFormuAcik ? d.id : null}
            kapali={["KAPATILDI", "IPTAL"].includes(d.status)}
            onKapat={() => {
              setRoleFormuAcik(false);
              yenile();
            }}
          />
          <BakimFormu
            soId={bakimFormuAcik ? d.id : null}
            onKapat={() => {
              setBakimFormuAcik(false);
              yenile();
            }}
          />

          <Tabs
            items={[
              {
                key: "genel",
                label: "Genel",
                children: (
                  <Space orientation="vertical" style={{ width: "100%" }}>
                    <Descriptions size="small" column={{ xs: 1, sm: 2 }} bordered>
                      <Descriptions.Item label="Birim">{BIRIM_ETIKETLERI[d.birim] ?? d.birim}</Descriptions.Item>
                      <Descriptions.Item label="Tür">
                        {sozluk?.turler.find((t) => t.kod === d.tur)?.ad ?? d.tur}
                      </Descriptions.Item>
                      <Descriptions.Item label="Çalışma yeri">
                        {d.calisma_yeri === "ATOLYE" ? "Atölye / Laboratuvar" : "Saha"}
                        {d.calisma_yeri !== "ATOLYE" && d.status === "ATOLYEDE" && " (şu an atölyede)"}
                      </Descriptions.Item>
                      {d.nitelikler && (
                        <Descriptions.Item label="İşin niteliği" span={2}>
                          {d.nitelikler.map((n) => (
                            <Tag key={n}>{HABERLESME_NITELIKLERI.find((x) => x.kod === n)?.ad ?? n}</Tag>
                          ))}
                        </Descriptions.Item>
                      )}
                      {d.cihaz_bilgisi_eksik != null && (
                        <Descriptions.Item
                          label={d.cihaz_bilgisi_kurali === "FREKANS" ? "Kayıtlı frekans" : "Cihaz seri no"}
                          span={2}
                        >
                          {d.cihaz_bilgisi_eksik.length ? (
                            <Tag color="orange">
                              Kütükte yok — teknisyen girmeli, iş kapatılamaz
                            </Tag>
                          ) : d.cihazsiz && d.cihaz_bilgisi_kurali !== "FREKANS" ? (
                            <Tag>Cihazsız iş, seri istenmiyor</Tag>
                          ) : (
                            <Tag color="green">Tamam</Tag>
                          )}
                        </Descriptions.Item>
                      )}
                      {d.role_montaj_eksik != null && (
                        <Descriptions.Item label="Röle montaj bilgileri" span={2}>
                          {d.role_montaj_eksik.length ? (
                            <Tag color="orange">
                              {d.role_montaj_eksik.length} zorunlu alan eksik — iş kapatılamaz
                            </Tag>
                          ) : (
                            <Tag color="green">Tamam</Tag>
                          )}
                        </Descriptions.Item>
                      )}
                      <Descriptions.Item label="Müşteri" span={2}>
                        {d.musteri?.title ?? d.customer_name_raw ?? "—"}
                      </Descriptions.Item>
                      <Descriptions.Item label="Lokasyon" span={2}>
                        {d.lokasyon
                          ? [d.lokasyon.ad, d.lokasyon.il].filter(Boolean).join(" · ")
                          : (d.location_raw ?? "—")}
                      </Descriptions.Item>
                      {d.is_emri_veren && (
                        <Descriptions.Item label="İş emrini veren" span={2}>
                          {d.is_emri_veren}
                        </Descriptions.Item>
                      )}
                      {(d.gecmis_bilgi?.plakalar ?? d.arac_plaka) && (
                        <Descriptions.Item label="Araç plakası" span={2}>
                          {d.gecmis_bilgi?.plakalar ?? d.arac_plaka}
                        </Descriptions.Item>
                      )}
                      <Descriptions.Item label="Saha yetkilisi">
                        {d.irtibat?.full_name ?? d.iletisim_ad ?? "—"}
                      </Descriptions.Item>
                      <Descriptions.Item label="Telefon">
                        {d.irtibat?.telefon ?? d.iletisim_telefon ?? "—"}
                      </Descriptions.Item>
                      <Descriptions.Item label="Konu" span={2}>
                        {d.konu}
                      </Descriptions.Item>
                      {d.aciklama && (
                        <Descriptions.Item label="Açıklama" span={2}>
                          <Typography.Paragraph style={{ whiteSpace: "pre-wrap", margin: 0 }}>
                            {d.aciklama}
                          </Typography.Paragraph>
                        </Descriptions.Item>
                      )}
                      <Descriptions.Item label="Seri" span={2}>
                        {d.seriler.length
                          ? d.seriler.map((s) => (
                              <Tag
                                key={s.id}
                                color={s.okuma_kaynagi === "ELLE" ? "orange" : s.okuma_kaynagi === "OKUTMA" ? "green" : undefined}
                                title={s.okuma_etiketi ?? "Eski kayıt (nasıl girildiği bilinmiyor)"}
                              >
                                {s.seri_no}
                                {s.okuma_etiketi && <span style={{ marginLeft: 4, fontSize: 11 }}>· {s.okuma_etiketi}</span>}
                              </Tag>
                            ))
                          : "—"}
                      </Descriptions.Item>
                      <Descriptions.Item label="Bildirim">{zaman(d.reported_at)}</Descriptions.Item>
                      <Descriptions.Item label="Açılış">{zaman(d.created_at)}</Descriptions.Item>
                      {d.completed_at && (
                        <Descriptions.Item label="Tamamlanma">{zaman(d.completed_at)}</Descriptions.Item>
                      )}
                      {d.closed_at && <Descriptions.Item label="Kapanış">{zaman(d.closed_at)}</Descriptions.Item>}
                      {d.cancel_reason && (
                        <Descriptions.Item label="İptal gerekçesi" span={2}>
                          {d.cancel_reason}
                        </Descriptions.Item>
                      )}
                      {iliski?.onceki && (
                        <Descriptions.Item label="Önceki iş (devamı olduğu)" span={2}>
                          <BagliIsBaglantisi s={iliski.onceki} ac={isAc} />
                        </Descriptions.Item>
                      )}
                      {!!iliski?.sonrakiler.length && (
                        <Descriptions.Item label="Bağlı yeni işler" span={2}>
                          <Space wrap size={4}>
                            {iliski.sonrakiler.map((s) => (
                              <BagliIsBaglantisi key={s.so_no} s={s} ac={isAc} />
                            ))}
                          </Space>
                        </Descriptions.Item>
                      )}
                      {(iliski?.ust || !!iliski?.alt.length) && (
                        <Descriptions.Item label="İlişkili işler" span={2}>
                          <Space wrap size={4}>
                            {iliski?.ust && <BagliIsBaglantisi s={iliski.ust} ac={isAc} />}
                            {iliski?.alt.map((s) => <BagliIsBaglantisi key={s.so_no} s={s} ac={isAc} />)}
                          </Space>
                        </Descriptions.Item>
                      )}
                      {(d.kalite.onay_at || d.kalite.bekliyor) && (
                        <Descriptions.Item label="Ekip lideri onayı" span={2}>
                          {d.kalite.onay_at ? (
                            <Space orientation="vertical" size={0}>
                              <span>
                                <Tag color="green">Onaylandı</Tag>
                                {zaman(d.kalite.onay_at)} · {d.kalite.onaylayan?.ad ?? "—"}
                              </span>
                              {d.status === "TAMAMLANDI" && (
                                <Tag color="gold" style={{ width: "fit-content" }}>
                                  Müdür son onayı (kapatma) bekliyor
                                </Tag>
                              )}
                              {d.kalite.notu && <Typography.Text type="secondary">{d.kalite.notu}</Typography.Text>}
                            </Space>
                          ) : (
                            <Tag color="orange">Ekip lideri onayı bekliyor</Tag>
                          )}
                        </Descriptions.Item>
                      )}
                      {sureEksik && (
                        <Descriptions.Item label="Süre kaydı" span={2}>
                          <Tag color="warning">Süre kaydı eksik</Tag>
                          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                            Raporlarda "süre eksik" sayılır (0 saat değil).
                          </Typography.Text>
                        </Descriptions.Item>
                      )}
                      <Descriptions.Item label={TAYIN.tayinEdilenEkip} span={2}>
                        {d.ekip.length
                          ? d.ekip.map((e) => (
                              <Tag key={e.user_id} color={e.is_lead ? "blue" : undefined}>
                                {e.ad}
                                {e.is_lead ? " (sorumlu)" : ""}
                                {e.giris_acik ? "" : " · girişsiz"}
                              </Tag>
                            ))
                          : <Typography.Text type="warning">{TAYIN.tayinEdilmemis}</Typography.Text>}
                      </Descriptions.Item>
                    </Descriptions>
                    {d.programlama && <ProgramlamaBolumu p={d.programlama} />}
                    <OncekiIsler isId={d.id} />
                    {d.seriler.length > 0 && (
                      <CihazlarBolumu
                        isId={d.id}
                        birim={d.birim}
                        tur={d.tur}
                        seriler={d.seriler}
                        duzenlenebilir={
                          (yetkili("servis.yaz") || yetkili("servis.saha_yaz")) &&
                          !["KAPATILDI", "IPTAL"].includes(d.status)
                        }
                        onKaydedildi={yenile}
                      />
                    )}
                    {d.bekleme && (
                      <Alert
                        type="warning"
                        showIcon
                        message={`Beklemede: ${d.bekleme.neden_adi}`}
                        description={[
                          d.bekleme.aciklama,
                          `Başlangıç ${zaman(d.bekleme.started_at)}`,
                          d.bekleme.beklenen_bitis_at ? `Beklenen bitiş ${zaman(d.bekleme.beklenen_bitis_at)}` : null,
                        ]
                          .filter(Boolean)
                          .join(" · ")}
                      />
                    )}
                    {d.gecmis_bilgi && <GecmisKayit b={d.gecmis_bilgi} />}
                    {d.sonuc && (
                      <Card size="small" title="Sonuç">
                        <Space orientation="vertical" size={2}>
                          <span>
                            {sozluk?.sonuclar.find((s) => s.kod === d.sonuc?.sonuc)?.ad ?? d.sonuc.sonuc} ·{" "}
                            {sozluk?.cozum_kanallari.find((s) => s.kod === d.sonuc?.cozum_kanali)?.ad ??
                              d.sonuc.cozum_kanali}
                            {d.sonuc.ariza_nedeni ? ` · ${d.sonuc.ariza_nedeni}` : ""}
                          </span>
                          <Typography.Text style={{ whiteSpace: "pre-wrap" }}>{d.sonuc.yapilan_islem}</Typography.Text>
                          {d.sonuc.kapanis_seri_no && (
                            <span>
                              Kapanış serisi: <Tag>{d.sonuc.kapanis_seri_no}</Tag>
                              <Tag color={d.sonuc.kapanis_okuma?.okuma_kaynagi === "ELLE" ? "orange" : "green"}>
                                {d.sonuc.kapanis_okuma?.etiket}
                              </Tag>
                              {d.sonuc.kapanis_seri_farkli && <Tag color="red">Açılıştaki seriden farklı</Tag>}
                            </span>
                          )}
                        </Space>
                      </Card>
                    )}
                  </Space>
                ),
              },
              {
                key: "tayin",
                label: `${TAYIN.tayin}${d.ekip.length ? ` (${d.ekip.length})` : ""}`,
                children: (
                  <Space orientation="vertical" style={{ width: "100%" }}>
                    {yetkili("servis.planla") && !kapali && (
                      <Button size="small" icon={<UserAddOutlined />} onClick={() => pencereAc("atama")}>
                        {d.ekip.length ? TAYIN.tayiniDegistir : TAYIN.tayinEt}
                      </Button>
                    )}
                    <List
                      size="small"
                      locale={{ emptyText: TAYIN.tayinEdilmemis }}
                      dataSource={d.ekip}
                      renderItem={(e) => (
                        <List.Item>
                          <Space orientation="vertical" size={0}>
                            <Space wrap size={4}>
                              <Typography.Text strong>{e.ad}</Typography.Text>
                              <Tag>{e.rol === "SEF" ? "Şef" : "Teknisyen"}</Tag>
                              {e.is_lead && <Tag color="blue">Sorumlu</Tag>}
                              {!e.giris_acik && <Tag>girişsiz</Tag>}
                            </Space>
                            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                              {TAYIN.tayinEdildi}: {zaman(e.assigned_at)}
                            </Typography.Text>
                          </Space>
                        </List.Item>
                      )}
                    />
                    {/* Özlük: işe atanmış personelin işte paylaşılabilir belgeleri
                        (SRC, İSG…; 2026-11-20). Açılmadan sorgulanmaz. */}
                    {(yetkili("servis.planla") || yetkili("operasyon.gor")) && d.ekip.length > 0 && (
                      <Collapse
                        size="small"
                        items={[
                          {
                            key: "belgeler",
                            label: "Ekip belgeleri (SRC, İSG, ehliyet…)",
                            children: <IsEkibiBelgeleri soId={d.id} />,
                          },
                        ]}
                      />
                    )}
                  </Space>
                ),
              },
              {
                key: "gecmis",
                label: "Geçmiş",
                children: (
                  <Space orientation="vertical" style={{ width: "100%" }}>
                    {sahaYazabilir && (
                      <Space.Compact style={{ width: "100%" }}>
                        <Input
                          placeholder="Not ekle (irtibat adı/telefonu yazmayın)"
                          maxLength={500}
                          value={notMetni}
                          onChange={(e) => setNotMetni(e.target.value)}
                          onPressEnter={() => notMetni.trim() && notEkle.mutate()}
                        />
                        <Button
                          type="primary"
                          loading={notEkle.isPending}
                          disabled={!notMetni.trim()}
                          onClick={() => notEkle.mutate()}
                        >
                          Ekle
                        </Button>
                      </Space.Compact>
                    )}
                    {gecmis.data?.length ? (
                      <Timeline
                        items={gecmis.data
                          .slice()
                          .reverse()
                          .map((o) => ({
                            key: o.id,
                            color: o.olay_turu === "DURUM" ? "blue" : o.olay_turu === "EK_SIL" ? "red" : "gray",
                            children: (
                              <Space orientation="vertical" size={0}>
                                <Typography.Text strong>{o.olay_adi}</Typography.Text>
                                <Typography.Text>{o.ozet}</Typography.Text>
                                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                                  {zaman(o.olusma_zamani)} · {o.kullanici?.ad ?? "Sistem"}
                                </Typography.Text>
                              </Space>
                            ),
                          }))}
                      />
                    ) : (
                      <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Olay yok" />
                    )}
                  </Space>
                ),
              },
              {
                key: "ekler",
                label: "Ekler",
                children: (
                  <Space orientation="vertical" style={{ width: "100%" }}>
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      Ek yalnız yükleyen kişi tarafından 24 saat içinde silinebilir; kapalı işte ek ekleme ve
                      silme kapatma yetkisi ister. Onaya bağlı ek silinemez.
                    </Typography.Text>
                    <EkYukleyici
                      entity="service_orders"
                      entityId={d.id}
                      kind="SERVIS_ONCESI"
                      baslik="Servis öncesi fotoğraflar"
                      yazabilir={ekYazabilir}
                      accept="image/*"
                      capture="environment"
                    />
                    <EkYukleyici
                      entity="service_orders"
                      entityId={d.id}
                      kind="SERVIS_SONRASI"
                      baslik="Servis sonrası fotoğraflar"
                      yazabilir={ekYazabilir}
                      accept="image/*"
                      capture="environment"
                    />
                    <EkYukleyici
                      entity="service_orders"
                      entityId={d.id}
                      kind="SERVIS_FORMU"
                      baslik="İmzalı servis formu"
                      yazabilir={ekYazabilir}
                      accept="image/*,application/pdf"
                    />
                    {d.birim === "HABERLESME" && (
                      <EkYukleyici
                        entity="service_orders"
                        entityId={d.id}
                        kind="KONFIGURASYON"
                        yalnizTur
                        baslik="Telsiz ve repeater konfigürasyon dosyaları"
                        aciklama="Programlama yazılımının kaydettiği dosya (codeplug) her uzantıda yüklenebilir; tıklayınca indirilir. En fazla 25 MB."
                        yazabilir={ekYazabilir}
                      />
                    )}
                    <EkYukleyici
                      entity="service_orders"
                      entityId={d.id}
                      kind="IMZA"
                      baslik="Müşteri imzaları"
                      yazabilir={false}
                    />
                  </Space>
                ),
              },
              {
                key: "onay",
                label: `Onay${onaylar.data?.length ? ` (${onaylar.data.length})` : ""}`,
                children: onaylar.data?.length ? (
                  <List
                    size="small"
                    dataSource={onaylar.data.slice().reverse()}
                    renderItem={(o) => {
                      const gecersiz = (onaylar.data ?? []).some((x) => x.gecersiz_kilan_id === o.id);
                      return (
                        <List.Item>
                          <Space orientation="vertical" size={0}>
                            <Space wrap size={4}>
                              <Typography.Text strong delete={gecersiz}>
                                {ONAY_TURLERI.find((t) => t.kod === o.tur)?.ad ?? o.tur}
                              </Typography.Text>
                              {gecersiz ? <Tag>Geçersiz kılındı</Tag> : <Tag color="green">Geçerli</Tag>}
                              {o.onay_grubu && <Tag color="purple">Ziyaret onayı</Tag>}
                            </Space>
                            <Typography.Text>
                              {[o.imzalayan_ad, o.imzalayan_unvan, o.eksik_nedeni].filter(Boolean).join(" · ") || "—"}
                            </Typography.Text>
                            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                              {zaman(o.approved_at)}
                            </Typography.Text>
                          </Space>
                        </List.Item>
                      );
                    }}
                  />
                ) : (
                  <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="Müşteri onayı yok" />
                ),
              },
              {
                key: "zaman",
                label: "Zaman",
                children: <ZamanSekmesi isId={d.id} soNo={d.so_no} />,
              },
              {
                key: "plan",
                label: "Plan Geçmişi",
                children: <PlanGecmisiSekmesi isId={d.id} />,
              },
              // Kullanılan parçalar (TS-133, D2-D): PB formu ve atölyeyle aynı bileşen.
              {
                key: "parca",
                label: "Parçalar",
                children: <ServisParcalari soId={d.id} />,
              },
              // Saha gözlemi (TS-156, D2-F): iş no ve birim kilitli form.
              ...(yetkili("egitim.gor") || yetkili("egitim.gozlem")
                ? [
                    {
                      key: "gozlem",
                      label: "Saha Gözlemleri",
                      children: <ServisGozlemleri soId={d.id} soNo={d.so_no} birim={d.birim} />,
                    },
                  ]
                : []),
              ...(yetkili("gorev.gor")
                ? [
                    {
                      key: "gorev",
                      label: "Görevler",
                      children: <KayitGorevleri entity="servis_isi" entityId={d.id} />,
                    },
                  ]
                : []),
              {
                key: "bekleme",
                label: "Beklemeler",
                children: (
                  <Space orientation="vertical" style={{ width: "100%" }}>
                    <Typography.Text>
                      Toplam bekleme: {beklemeler.data?.toplam_dk ?? 0} dk
                    </Typography.Text>
                    <List
                      size="small"
                      locale={{ emptyText: "Bekleme yok" }}
                      dataSource={beklemeler.data?.beklemeler ?? []}
                      renderItem={(b) => (
                        <List.Item>
                          <Space orientation="vertical" size={0}>
                            <Typography.Text strong>{b.neden_adi}</Typography.Text>
                            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                              {zaman(b.started_at)} → {b.released_at ? zaman(b.released_at) : "sürüyor"}
                              {b.sure_dk != null ? ` · ${b.sure_dk} dk` : ""}
                            </Typography.Text>
                            {b.aciklama && <Typography.Text>{b.aciklama}</Typography.Text>}
                          </Space>
                        </List.Item>
                      )}
                    />
                  </Space>
                ),
              },
            ]}
          />
        </Space>
      )}

      {d && (
        <IcerikCekmecesi
          title="Servis işini düzenle"
          open={pencere === "duzenle"}
          onClose={pencereKapat}
          destroyOnHidden
        >
          <ServisIsFormu
            is={d}
            formVerileri={sozluk}
            onKaydedildi={() => {
              pencereKapat();
              yenile();
            }}
            onVazgec={pencereKapat}
            onCakisma={() => {
              pencereKapat();
              yenile();
            }}
          />
        </IcerikCekmecesi>
      )}

      {d && (
        <Modal
          title={pencereBasligi[pencere ?? ""] ?? ""}
          open={!!pencere && pencere in pencereBasligi}
          onCancel={pencereKapat}
          onOk={() => form.submit()}
          cancelText="Vazgeç"
          okText={
            pencere === "bagli_is"
              ? "Yeni işi aç"
              : pencere === "kalite"
                ? "Onayla"
                : pencere === "kalite_red"
                  ? "Reddet ve geri gönder"
                  : pencere === "yola_geri"
                    ? "Geri al"
                    : "Kaydet"
          }
          okButtonProps={{ danger: pencere === "iptal" || pencere === "kalite_red" }}
          confirmLoading={islem.isPending}
          destroyOnHidden
        >
          <Form
            form={form}
            layout="vertical"
            initialValues={bagliIsBaslangic}
            onFinish={(v) => void ulasimlaIslem(v)}
          >
            {pencere === "genel" && (
              <Form.Item name="gerekce" label="Not (isteğe bağlı)">
                <Input maxLength={500} />
              </Form.Item>
            )}
            {(pencere === "geri_al" || (pencere === "bekleme" && kapali)) && (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 12 }}
                title="İş yeniden açık olur: tamamlanma, kapanış ve ekip lideri onayı düşer; iş bitince sonuç yeniden girilir."
              />
            )}
            {pencere === "geri_al" && (
              <Form.Item
                name="gerekce"
                label="Gerekçe"
                rules={[
                  { required: true, whitespace: true, message: "Gerekçe zorunlu" },
                  { min: 3, message: "Gerekçe en az 3 karakter olmalı" },
                ]}
              >
                <Input.TextArea rows={2} maxLength={500} placeholder="Ör. arıza sürüyor" />
              </Form.Item>
            )}
            {pencere === "bekleme" && (
              <>
                <Form.Item name="neden" label="Bekleme nedeni" rules={[{ required: true, message: "Neden seçin" }]}>
                  <Select
                    options={(sozluk?.bekleme_nedenleri ?? []).map((n) => ({ value: n.kod, label: n.ad }))}
                  />
                </Form.Item>
                <Form.Item noStyle shouldUpdate>
                  {() => {
                    const zorunlu = !!sozluk?.bekleme_nedenleri.find(
                      (n) => n.kod === form.getFieldValue("neden"),
                    )?.aciklama_zorunlu;
                    return (
                      <Form.Item
                        name="aciklama"
                        label="Açıklama"
                        rules={zorunlu ? [{ required: true, whitespace: true, message: "Açıklama zorunlu" }] : []}
                      >
                        <Input.TextArea rows={2} maxLength={500} />
                      </Form.Item>
                    );
                  }}
                </Form.Item>
                <Form.Item name="beklenen_bitis_at" label="Beklenen bitiş">
                  <DatePicker
                    showTime={{ format: "HH:mm" }}
                    format="DD.MM.YYYY HH:mm"
                    style={{ width: "100%" }}
                    disabledDate={(x) => x.isBefore(dayjs(), "day")}
                  />
                </Form.Item>
              </>
            )}
            {pencere === "bekleme_bitir" && (
              <Form.Item name="not" label="Not" extra={
                  ["TAMAMLANDI", "KAPATILDI"].includes(d.bekleme?.onceki_durum ?? "")
                    ? "İş yeniden yapılmak üzere tayin edilmiş duruma (ekibi yoksa Planlamada) döner."
                    : "İş beklemeden önceki durumuna döner."
                }>
                <Input maxLength={200} />
              </Form.Item>
            )}
            {pencere === "sonuc" && (
              <>
                <Row gutter={8}>
                  <Col xs={24} sm={12}>
                    <Form.Item name="sonuc" label="Sonuç" rules={[{ required: true, message: "Sonuç seçin" }]}>
                      <Select options={(sozluk?.sonuclar ?? []).map((s) => ({ value: s.kod, label: s.ad }))} />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name="cozum_kanali"
                      label="Çözüm kanalı"
                      rules={[{ required: true, message: "Kanal seçin" }]}
                    >
                      <Select options={(sozluk?.cozum_kanallari ?? []).map((s) => ({ value: s.kod, label: s.ad }))} />
                    </Form.Item>
                  </Col>
                </Row>
                <Form.Item
                  name="yapilan_islem"
                  label="Yapılan işlem"
                  rules={[{ required: true, whitespace: true, message: "Yapılan işlemi yazın" }]}
                >
                  <Input.TextArea rows={3} maxLength={4000} />
                </Form.Item>
                <Form.Item name="ariza_nedeni_id" label="Arıza nedeni">
                  <Select
                    allowClear
                    loading={arizaNedenleri.isFetching}
                    options={(arizaNedenleri.data ?? [])
                      .filter((n) => n.is_active)
                      .map((n) => ({ value: n.id, label: n.ad }))}
                  />
                </Form.Item>
                <Form.Item noStyle shouldUpdate>
                  {() => {
                    const istenir =
                      !!d.seri_okutma_zorunlu &&
                      ["COZULDU", "COZULEMEDI"].includes(form.getFieldValue("sonuc")) &&
                      !["TELEFON", "UZAKTAN"].includes(form.getFieldValue("cozum_kanali"));
                    if (!istenir) return null;
                    const okunan = (form.getFieldValue("kapanis_okuma") as { seri_no?: string } | undefined)?.seri_no;
                    const farkli =
                      !!okunan?.trim() &&
                      d.seriler.length > 0 &&
                      !d.seriler.some((s) => seriAnahtari(s.seri_no) === seriAnahtari(okunan));
                    return (
                      <Form.Item
                        name="kapanis_okuma"
                        label="Cihaz seri numarası (kapanış okutması)"
                        required
                        extra={
                          farkli
                            ? `Açılıştaki seriden farklı (${d.seriler.map((s) => s.seri_no).join(", ")}); kaydedilir, not düşülür.`
                            : "Cihazın barkodunu el okuyucuyla ya da kamera düğmesiyle okutun."
                        }
                        rules={[{ validator: (_, x) => okumaDogrula(x, true) }]}
                      >
                        <OkumaliSeriAlani />
                      </Form.Item>
                    );
                  }}
                </Form.Item>
                <Row gutter={8}>
                  <Col xs={24} sm={12}>
                    <Form.Item name="saha_seri_no" label="Sahada görülen seri (farklıysa)">
                      <Input maxLength={200} />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={12}>
                    <Form.Item name="saha_bolge" label="Bölge / konum">
                      <Input maxLength={120} />
                    </Form.Item>
                  </Col>
                </Row>
                {sureEksikSoruldu && (
                  <>
                    <Alert type="warning" showIcon message={sureEksikSoruldu} style={{ marginBottom: 8 }} />
                    <Form.Item
                      name="sure_eksik_onay"
                      valuePropName="checked"
                      rules={[
                        {
                          validator: (_, v) =>
                            v ? Promise.resolve() : Promise.reject(new Error("Kapatmak için onaylayın")),
                        },
                      ]}
                    >
                      <Checkbox>Süre kaydı eksik olduğunu biliyorum, yine de tamamla</Checkbox>
                    </Form.Item>
                  </>
                )}
              </>
            )}
            {pencere === "kapat" && (
              <Form.Item name="gerekce" label="Not (isteğe bağlı)">
                <Input maxLength={500} />
              </Form.Item>
            )}
            {pencere === "kalite" && (
              <>
                <Alert
                  type="info"
                  showIcon
                  style={{ marginBottom: 12 }}
                  title="Tamamlanan işin kalite yönünden uygun olduğunu onaylarsınız. İşte tayinli ya da süre kaydı olan kişi onay veremez."
                />
                <Form.Item name="not" label="Kalite notu (isteğe bağlı)">
                  <Input.TextArea rows={2} maxLength={500} />
                </Form.Item>
              </>
            )}
            {pencere === "kalite_red" && (
              <>
                <Alert
                  type="warning"
                  showIcon
                  style={{ marginBottom: 12 }}
                  title="Geçerli sonuç geçersiz olur; bakım formu varsa taslağa döner. Ekip ve şef zilde uyarı görür."
                />
                <Form.Item name="hedef" label="Geri gönder" initialValue="PLANLAMADA">
                  <Radio.Group
                    options={[
                      { value: "PLANLAMADA", label: "Yeniden ziyaret (Planlamaya)" },
                      { value: "ISLEMDE", label: "Kayıt/sonuç düzeltmesi (İşlemde)" },
                    ]}
                  />
                </Form.Item>
                <Form.Item
                  name="gerekce"
                  label="Gerekçe"
                  rules={[
                    { required: true, whitespace: true, message: "Gerekçe zorunlu" },
                    { min: 10, message: "Gerekçe en az 10 karakter olmalı" },
                  ]}
                >
                  <Input.TextArea rows={2} maxLength={500} showCount placeholder="Ör. etiket eksik, servis sonrası fotoğraf yok" />
                </Form.Item>
              </>
            )}
            {pencere === "yola_geri" && (
              <>
                <Alert
                  type="info"
                  showIcon
                  style={{ marginBottom: 12 }}
                  title="İş Tayin Edildi durumuna döner; ekibin bu işteki açık yol sayaçları iptal edilir (kişi-saate girmez). Kişi sahadaysa geri alınamaz."
                />
                <Form.Item
                  name="gerekce"
                  label="Gerekçe"
                  rules={[
                    { required: true, whitespace: true, message: "Gerekçe zorunlu" },
                    { min: 10, message: "Gerekçe en az 10 karakter olmalı" },
                  ]}
                >
                  <Input.TextArea rows={2} maxLength={500} showCount placeholder="Ör. yanlış işe basıldı" />
                </Form.Item>
              </>
            )}
            {pencere === "bagli_is" && (
              <>
                <Alert
                  type="info"
                  showIcon
                  style={{ marginBottom: 12 }}
                  title={`Müşteri, lokasyon ve cihaz ${d.so_no} işinden kopyalanır; yeni iş bu işe bağlanır.`}
                />
                {["PB", "ATOLYE"].includes(d.tur) && (
                  <Typography.Paragraph type="secondary">Yeni iş “Arıza” türünde açılır.</Typography.Paragraph>
                )}
                <Form.Item
                  name="konu"
                  label="Arıza tanımı"
                  rules={[{ required: true, whitespace: true, message: "Arıza tanımı zorunlu" }]}
                >
                  <Input maxLength={200} />
                </Form.Item>
                <Form.Item name="iliski_turu" label="Bağ türü (isteğe bağlı)">
                  <Select
                    allowClear
                    placeholder="Yalnız devamı olarak bağla"
                    options={BAGLI_IS_ILISKILERI.map((r) => ({ value: r.kod, label: r.ad, title: r.ipucu }))}
                  />
                </Form.Item>
                <Form.Item name="aciklama" label="Açıklama">
                  <Input.TextArea rows={2} maxLength={4000} />
                </Form.Item>
                <Form.Item
                  name="talep_kanali"
                  label="Talep kanalı"
                  rules={[{ required: true, message: "Talep kanalı seçin" }]}
                >
                  <Select options={kanallar.map((k) => ({ value: k.kod, label: k.ad }))} />
                </Form.Item>
                <Row gutter={8}>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name="iletisim_ad"
                      label="Talep eden kişi"
                      extra={irtibatTam ? `Boşsa kayıtlı irtibat: ${d.irtibat?.full_name}` : undefined}
                      rules={irtibatTam ? [] : [{ required: true, whitespace: true, message: "Ad zorunlu" }]}
                    >
                      <Input maxLength={120} />
                    </Form.Item>
                  </Col>
                  <Col xs={24} sm={12}>
                    <Form.Item
                      name="iletisim_telefon"
                      label="Telefon"
                      rules={irtibatTam ? [] : [{ required: true, whitespace: true, message: "Telefon zorunlu" }]}
                    >
                      <Input maxLength={20} />
                    </Form.Item>
                  </Col>
                </Row>
                {d.seriler.length > 1 ? (
                  <Form.Item
                    name="seri"
                    label="Cihaz (seri no)"
                    extra="Arıza işinde tek cihaz olur; her cihaz için ayrı iş açın."
                  >
                    <Select
                      allowClear
                      options={d.seriler.map((s) => ({ value: s.seri_no, label: s.seri_no }))}
                    />
                  </Form.Item>
                ) : (
                  <Typography.Paragraph type="secondary">
                    Cihaz: {d.seriler[0]?.seri_no ?? "—"}
                  </Typography.Paragraph>
                )}
              </>
            )}
            {pencere === "iptal" && (
              <Form.Item
                name="gerekce"
                label="Gerekçe"
                rules={[{ required: true, whitespace: true, min: 3, message: "Gerekçe zorunlu (en az 3 karakter)" }]}
              >
                <Input.TextArea rows={2} maxLength={500} />
              </Form.Item>
            )}
          </Form>
        </Modal>
      )}

      {d && (
        <AtamaPenceresi
          birim={d.birim}
          isIdler={[d.id]}
          mevcut={d.ekip.map((e) => ({ user_id: e.user_id, rol: e.rol, is_lead: e.is_lead }))}
          acik={pencere === "atama"}
          kapat={pencereKapat}
          bitti={() => {
            pencereKapat();
            yenile();
          }}
        />
      )}
      {d && (
        <OnayPenceresi
          isIdler={[d.id]}
          acik={pencere === "onay"}
          kapat={pencereKapat}
          bitti={() => {
            pencereKapat();
            yenile();
          }}
        />
      )}
      {d && (
        <UlasimPenceresi
          isId={d.id}
          birim={d.birim}
          bilgi={ulasim?.bilgi ?? null}
          mod={ulasim?.mod ?? "baslangic"}
          onKapat={() => setUlasim(null)}
          onTamam={() => {
            const v = ulasim?.v;
            setUlasim(null);
            if (v) islem.mutate(v);
          }}
        />
      )}
    </Drawer>
  );
}

// --- Fiori liste raporu ------------------------------------------------------------------

/** Kategori şeridi öğesi: hangi süzgeç alanlarını (tur / kpi) koyduğu ile. */
export interface ServisKategorisi extends FioriKategori {
  suzgec: Pick<IsSuzgeci, "tur" | "kpi" | "birim">;
}

/** Kategori şeridinin URL'de eşlediği alanlar (İş Emri Onayı birimle de eşler). */
export type KategoriAlani = "tur" | "kpi" | "birim";

const TUMU_KATEGORISI: ServisKategorisi = {
  kod: "TUMU",
  ad: "TÜMÜ",
  renk: "mavi",
  ikon: <UnorderedListOutlined />,
  suzgec: {},
};

/** Servis İşleri şeridi: TÜMÜ + `SERVIS_TURLERI` (PB hariç, ayrı ekranda). */
export const SERVIS_KATEGORILERI: ServisKategorisi[] = [
  TUMU_KATEGORISI,
  ...SERVIS_KATEGORI_SIRASI.map((t) => ({
    kod: t,
    ad: SERVIS_TUR_ETIKETLERI[t].ad,
    renk: SERVIS_TUR_ETIKETLERI[t].renk,
    suzgec: { tur: t },
  })),
];

const KATEGORI_ALANLARI: readonly KategoriAlani[] = ["tur", "kpi"];

const gunu = (d?: string | null) => (d ? dayjs(d).format("DD/MM/YYYY") : "—");
const saati = (d?: string | null) => (d ? dayjs(d).format("HH:mm:ss") : "—");
const KAPALI_DURUMLAR = ["TAMAMLANDI", "KAPATILDI", "IPTAL"];

/** Personel sütunu: tayin edilen ekip özeti + Tayin Et kısayolu. */
function PersonelDugmesi({ satir, onTayin }: { satir: IsSatiri; onTayin?: () => void }) {
  const bos = !satir.sorumlu && !satir.ekip_sayisi;
  return (
    <Popover
      trigger="click"
      title={TAYIN.tayinEdilenEkip}
      content={
        <Space orientation="vertical" size={4} style={{ maxWidth: 240 }}>
          {bos ? (
            <Typography.Text type="warning">{TAYIN.tayinEdilmemis}</Typography.Text>
          ) : (
            <>
              <span>Sorumlu: {satir.sorumlu?.ad ?? "—"}</span>
              <Typography.Text type="secondary">{satir.ekip_sayisi} kişi tayin edildi</Typography.Text>
            </>
          )}
          {onTayin && !KAPALI_DURUMLAR.includes(satir.status) && (
            <Button size="small" type="primary" icon={<UserAddOutlined />} onClick={onTayin}>
              {bos ? TAYIN.tayinEt : TAYIN.tayiniDegistir}
            </Button>
          )}
        </Space>
      }
    >
      <button
        type="button"
        className={`fl-personel${bos ? " bos" : ""}`}
        aria-label={`${satir.so_no} ${TAYIN.tayinEdilenEkip}`}
      >
        <UserOutlined />
      </button>
    </Popover>
  );
}

/** Tek iş için tayin: mevcut ekip sunucudan okunur, pencere onunla açılır. */
function TekliTayin({ satir, kapat }: { satir: IsSatiri; kapat: (yenile: boolean) => void }) {
  const ekip = useQuery({ queryKey: ["servis-is-ekip", satir.id], queryFn: () => teknikServisApi.ekip(satir.id) });
  const mevcut = useMemo(
    () => (ekip.data ?? []).map((e) => ({ user_id: e.user_id, rol: e.rol, is_lead: e.is_lead })),
    [ekip.data],
  );
  if (ekip.isLoading) return null;
  return (
    <AtamaPenceresi
      birim={satir.birim}
      isIdler={[satir.id]}
      mevcut={mevcut}
      acik
      kapat={() => kapat(false)}
      bitti={() => kapat(true)}
    />
  );
}

/** Seçili işte canlı sayaç (sunucu saatine göre, saniyelik). */
function CanliSayac({ soNo, baslangic }: { soNo: string | null; baslangic: string }) {
  const [, setTik] = useState(0);
  useEffect(() => {
    const t = window.setInterval(() => setTik((x) => x + 1), 1000);
    return () => window.clearInterval(t);
  }, []);
  return (
    <span className="fl-sayac" title="Açık sayaç">
      <ClockCircleOutlined />
      {soNo ?? ""} {gecenSure(baslangic)}
    </span>
  );
}

export interface ServisIsListesiProps {
  kategoriler?: ServisKategorisi[];
  /** Hiçbir kategori uymazsa uygulanacak kategori (Planlı Bakım: PLANLI). */
  varsayilanKategori?: string;
  durumGruplari?: FioriDurumGrubu[];
  /** Açık ayrıntı (Drawer) kimliği; null = kapalı. */
  detayId: number | null;
  detayAc: (id: number | null) => void;
  /** Süzgeç URL'ye yazılırken korunacak parametreler (ör. `sekme`). */
  sabitParametreler?: Record<string, string>;
  /** İş no sarı rozetle mi (fotoğraf 0–6) düz mü (fotoğraf 9) gösterilsin. */
  noRozeti?: boolean;
  /** Yeni kayıt düğmesi (Planlı Bakım'da PB elle açılmaz). */
  yeniKayit?: boolean;
  /**
   * Verilirse kişisel süzgeçler (durum, öncelik, sıralama, onay kutuları)
   * kullanıcı başına bu adla hatırlanır (KARARLAR 2026-11-04 §5).
   */
  hatirlaAnahtari?: string;
  /** Kategori eşleme alanları (varsayılan tür + kpi). */
  kategoriAlanlari?: readonly KategoriAlani[];
  /**
   * Kategori seçimini sayfa üstlenmek isterse (ör. başka şirketin birimi →
   * şirket geçişi) `true` döner; liste kendi süzgecini değiştirmez.
   */
  kategoriSecimi?: (kod: string) => boolean;
  /** Kategori açılır listesinin yer tutucusu (ör. "Birim"). */
  kategoriBasligi?: string;
  /**
   * İş Emri Onayı ekranı (2026-11-17): çoklu seçim hep açık; "Seçilenleri
   * onayla" her işe onaylayanın sıradaki adımını verir (ekip lideri onayı
   * ya da müdür son onayı/kapatma; `POST /isler/toplu-onay`).
   */
  onayEkrani?: boolean;
  /** Saha / Atölye-Laboratuvar / Tümü anahtarı (2026-12-15; yalnız Servis İşleri). */
  alanAnahtari?: boolean;
}

/**
 * Hatırlanan süzgeç alanları. Birim/tür/kpi HATIRLANMAZ: onlar menüden
 * seçilen "nereye baktığım"dır (Güvenlik › Kurulum); hatırlansaydı "Tüm
 * Servis İşleri" tıklaması eski birimi açardı.
 */
const HATIRLANAN_SUZGECLER = [
  "durum",
  "oncelik",
  "siralama",
  "atanmamis",
  "kapali_dahil",
  "kalite",
  "teknisyen_id",
  "alan",
] as const;
const gun = (t: string | null) => (t ? dayjs(t).format("DD.MM.YYYY") : "—");

/** Kâğıt formdan aktarılan eski iş: her gidiş ayrı satır (2026-12-29). */
function GecmisKayit({ b }: { b: GecmisBilgi }) {
  const gidisler = b.gidisler ?? [];
  return (
    <Card size="small" title={`Geçmiş kayıt · servis formları (${gidisler.length})`}>
      <Space orientation="vertical" size={8} style={{ width: "100%" }}>
        {b.kontrol && <Alert type="warning" showIcon message={`Formda kesin okunamayan: ${b.kontrol}`} />}
        {gidisler.map((g, i) => (
          <div key={i}>
            <Typography.Text strong>
              {i + 1}. gidiş · {gun(g.tarih ?? null)}
              {g.baslangic || g.bitis ? ` · ${g.baslangic ?? "?"}–${g.bitis ?? "?"}` : ""}
            </Typography.Text>
            <div>
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {[
                  g.form_no && `Form ${g.form_no}`,
                  g.teknisyenler,
                  g.plaka,
                  g.is_emri_veren && `İş emri: ${g.is_emri_veren}`,
                  g.imzalayan && `İmzalayan: ${g.imzalayan}`,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </Typography.Text>
            </div>
            {g.planlanan_is && <div>Planlanan: {g.planlanan_is}</div>}
            <Typography.Text style={{ whiteSpace: "pre-wrap" }}>{g.yapilan}</Typography.Text>
          </div>
        ))}
        {!!b.cihazlar?.length && (
          <div>
            <Typography.Text strong>Cihazlar: </Typography.Text>
            {b.cihazlar
              .map((c) => [c.model, c.seri, c.supheli && "(seri kesin değil)"].filter(Boolean).join(" "))
              .join(" · ")}
          </div>
        )}
        {!!b.parcalar?.length && (
          <div>
            <Typography.Text strong>Takılan parçalar: </Typography.Text>
            {b.parcalar.map((p) => `${p.parca ?? "?"}${p.adet ? ` × ${p.adet}` : ""}`).join(" · ")}
          </div>
        )}
        {b.ek_iletisim && <div>Diğer irtibat: {b.ek_iletisim}</div>}
      </Space>
    </Card>
  );
}

/** Telsiz programlama kaydı (Frekans Ayarlama işi; düzenleme "Düzenle" penceresinden). */
function ProgramlamaBolumu({ p }: { p: Programlama }) {
  return (
    <Descriptions
      size="small"
      bordered
      column={{ xs: 1, md: 2 }}
      style={{ marginTop: 12 }}
      title="Programlama kaydı"
    >
      <Descriptions.Item label="Sipariş">{p.siparis?.no ?? p.siparis_no ?? "—"}</Descriptions.Item>
      <Descriptions.Item label="İrsaliye / depo çıkış">{p.irsaliye_no ?? "—"}</Descriptions.Item>
      <Descriptions.Item label="Satış temsilcisi">{p.satis_temsilcisi?.ad ?? "—"}</Descriptions.Item>
      <Descriptions.Item label="Çıkış tarihi">{gun(p.cikis_tarihi)}</Descriptions.Item>
      <Descriptions.Item label="Teslim alan">{p.teslim_alan ?? "—"}</Descriptions.Item>
      <Descriptions.Item label="Programlama türü">{p.programlama_turu_ad}</Descriptions.Item>
      <Descriptions.Item label="Programlama tarihi">{gun(p.programlama_tarihi)}</Descriptions.Item>
      <Descriptions.Item label="Cihaz adedi">{p.cihaz_adedi}</Descriptions.Item>
      {p.programlama_maliyeti_usd !== undefined && (
        <Descriptions.Item label="Maliyet (USD)">
          {p.programlama_maliyeti_usd != null
            ? `${Number(p.programlama_maliyeti_usd).toFixed(2)} × ${p.cihaz_adedi} = ${Number(p.programlama_maliyet_toplam_usd ?? 0).toFixed(2)}`
            : "—"}
        </Descriptions.Item>
      )}
      {p.notlar && <Descriptions.Item label="Not" span={2}>{p.notlar}</Descriptions.Item>}
    </Descriptions>
  );
}

/** Çalışma yeri anahtarı (2026-12-15 kullanıcı kararı). */
const ALAN_SECENEKLERI = [
  { value: "SAHA", label: "Saha" },
  { value: "ATOLYE", label: "Atölye / Lab" },
  { value: "TUMU", label: "Tümü" },
];
const LAB_ROLLERI = new Set(["ATOLYE"]);
const SAHA_ROLLERI = new Set(["SERVIS_TEKNISYEN", "SAHA_TEKNISYEN"]);
function varsayilanAlan(rol: string | undefined): string {
  if (rol && LAB_ROLLERI.has(rol)) return "ATOLYE";
  if (rol && SAHA_ROLLERI.has(rol)) return "SAHA";
  return "TUMU";
}

const hatirlananAlan = (k: string) => (HATIRLANAN_SUZGECLER as readonly string[]).includes(k);

/**
 * Boş liste: ne yapılacağını söyler (KARARLAR 2026-11-04 §5). Süzgeç varsa
 * temizleme, yoksa ilk kaydı açma yolunu gösterir.
 */
function BosListeMesaji({
  suzgecli,
  yeniAcabilir,
  temizle,
  yeni,
}: {
  suzgecli: boolean;
  yeniAcabilir: boolean;
  temizle: () => void;
  yeni: () => void;
}) {
  return (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description={
        suzgecli
          ? "Bu süzgeçle eşleşen servis işi yok. Süzgeci temizleyin ya da durum çubuğundan başka bir durum seçin."
          : "Burada henüz servis işi yok."
      }
    >
      <Space wrap style={{ justifyContent: "center" }}>
        {suzgecli && (
          <Button size="small" onClick={temizle}>
            Süzgeci temizle
          </Button>
        )}
        {yeniAcabilir && (
          <Button size="small" type="primary" icon={<PlusOutlined />} onClick={yeni}>
            Yeni servis işi aç
          </Button>
        )}
      </Space>
    </Empty>
  );
}

export function ServisIsListesi({
  // 2026-11-17: Servis İşleri'nde tür şeridi yok (tür sol menüde).
  kategoriler = [],
  varsayilanKategori,
  durumGruplari = SERVIS_DURUM_GRUPLARI,
  detayId,
  detayAc,
  sabitParametreler,
  noRozeti = true,
  yeniKayit = true,
  hatirlaAnahtari,
  kategoriAlanlari = KATEGORI_ALANLARI,
  kategoriSecimi,
  kategoriBasligi,
  onayEkrani = false,
  alanAnahtari = false,
}: ServisIsListesiProps) {
  const { yetkili, kullanici } = useAuth();
  const { message, modal } = App.useApp();
  const listedenGit = useNavigate();
  const qc = useQueryClient();
  const [arama, setArama] = useSearchParams();
  const ekran = Grid.useBreakpoint();
  const urlSuzgeci = useMemo(() => suzgecOku(arama), [arama]);
  const [sayfa, setSayfa] = useState(1);
  const [secili, setSecili] = useState<number[]>([]);
  const [suzgecAcik, setSuzgecAcik] = useState(false);
  const [yeniAcik, setYeniAcik] = useState(false);
  const [topluAtamaAcik, setTopluAtamaAcik] = useState(false);
  const [tekliTayin, setTekliTayin] = useState<IsSatiri | null>(null);
  const [ziyaretAcik, setZiyaretAcik] = useState(false);
  const [topluKaliteAcik, setTopluKaliteAcik] = useState(false);
  const [topluKaliteNotu, setTopluKaliteNotu] = useState("");
  const [topluKaliteSonucu, setTopluKaliteSonucu] = useState<TopluKaliteSonucu | null>(null);
  const [istek, setIstek] = useState<PencereIstegi | null>(null);
  // Birim süzgeci: `/auth/me` `gorunur_birimler` ∩ etkin şirket (SirketContext).
  const { menuBirimleri } = useSirket();
  const [aramaMetni, setAramaMetni] = useState(urlSuzgeci.q ?? "");
  const [hatirlandi, setHatirlandi] = useState(false);

  // Kişisel süzgeç hatırlama: ilk açılışta adreste kişisel süzgeç (ve panel
  // kpi'si) yoksa son kullanılan eklenir; sonra her değişiklik kaydedilir.
  const ilkAcilis = useRef(true);
  useEffect(() => {
    if (!hatirlaAnahtari || !kullanici) return;
    const ad = `suzgec.${hatirlaAnahtari}`;
    if (ilkAcilis.current) {
      ilkAcilis.current = false;
      const kisiselVar = HATIRLANAN_SUZGECLER.some((k) => arama.has(k));
      const kayitli = yerelOku<string>(kullanici.id, ad, "");
      if (!kisiselVar && !arama.has("kpi") && kayitli) {
        const p = new URLSearchParams(arama);
        new URLSearchParams(kayitli).forEach((v, k) => {
          if (hatirlananAlan(k)) p.append(k, v);
        });
        if (p.toString() !== arama.toString()) {
          setHatirlandi(true);
          setArama(p, { replace: true });
          return;
        }
      }
    }
    const kayit = new URLSearchParams();
    arama.forEach((v, k) => {
      if (hatirlananAlan(k)) kayit.append(k, v);
    });
    yerelYaz(kullanici.id, ad, kayit.toString());
  }, [arama, hatirlaAnahtari, kullanici, setArama]);

  // Kategori: URL'deki tur/kpi'ye birebir uyan öğe; yoksa varsayılan uygulanır.
  const kategoriUyar = (k: ServisKategorisi, s: IsSuzgeci) =>
    kategoriAlanlari.every((a) => (k.suzgec[a] ?? undefined) === (s[a] ?? undefined));
  const uyanKategori = kategoriler.find((k) => kategoriUyar(k, urlSuzgeci));
  const varsayilan =
    !uyanKategori && varsayilanKategori && !kategoriAlanlari.some((a) => urlSuzgeci[a])
      ? kategoriler.find((k) => k.kod === varsayilanKategori)
      : undefined;
  // Adreste (ya da hatırlanan süzgeçte) seçim yoksa rolden: laboratuvar
  // teknisyeni atölyeyi, saha teknisyeni sahayı, öteki herkes tümünü görür.
  const alan = alanAnahtari ? (urlSuzgeci.alan ?? varsayilanAlan(kullanici?.role.code)) : undefined;
  const suzgec = useMemo<IsSuzgeci>(() => {
    const ham = varsayilan ? { ...urlSuzgeci, ...varsayilan.suzgec } : urlSuzgeci;
    const s = alan ? { ...ham, alan } : ham;
    // İş Emri Onayı'nda durum çubuğu/süzgeç paneli yok: liste yalnız
    // kategori (kpi + birim) ve aramayla süzülür; eski adresteki durum vb.
    // görünmez bir süzgeç olarak kalmaz (UI/UX revize S5).
    return onayEkrani ? { kpi: s.kpi, birim: s.birim, q: s.q } : s;
  }, [urlSuzgeci, varsayilan, onayEkrani, alan]);
  // Atölye tarafında yol/saha düğmeleri, saha tarafında ATÖLYEDE düğmesi
  // hep boş liste verirdi (ATOLYEDE işi atölye tarafında sayılır).
  // Kapatılan işi sunucu yalnız `servis.kapali_gor` sahibine döner (2026-12-25);
  // diğerlerinde KAPATILDI düğmesi de yok.
  const kapaliGorur = yetkili("servis.kapali_gor");
  const gorunenGruplar = durumGruplari.filter(
    (g) =>
      (kapaliGorur || g.kod !== "KAPATILDI") &&
      (alan === "ATOLYE" ? !["YOLA_CIKILDI", "SAHADA"].includes(g.kod) : alan === "SAHA" ? g.kod !== "ATOLYEDE" : true),
  );
  const seciliKategori = (uyanKategori ?? varsayilan)?.kod;

  const sozluk = useQuery({
    queryKey: ["servis-form-verileri"],
    queryFn: teknikServisApi.formVerileri,
    staleTime: 5 * 60_000,
  });
  const birimSecenekleri = (sozluk.data?.birimler ?? []).filter(
    (b) => !menuBirimleri || menuBirimleri.has(b.kod),
  );
  const tekBirim = birimSecenekleri.length === 1 ? birimSecenekleri[0].kod : undefined;
  const liste = useQuery({
    queryKey: ["servis-isleri", suzgec, sayfa],
    queryFn: () => teknikServisApi.liste(suzgec, SAYFA_BOYU, (sayfa - 1) * SAYFA_BOYU),
  });

  // Saat Aç / Saat Kapa: mevcut zaman uçları (TS-070…078); sunucu saati tek kaynak.
  const sayacYetkili = yetkili("zaman.yaz");
  const benim = useQuery({
    queryKey: ["zaman-benim"],
    queryFn: servisZaman.benim,
    enabled: sayacYetkili,
    refetchInterval: 60_000,
  });
  const acikBolum = benim.data?.acik_bolum ?? null;
  const zamanTazele = () => {
    for (const k of ZAMAN_SORGULARI) void qc.invalidateQueries({ queryKey: k });
    void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
    void qc.invalidateQueries({ queryKey: ["is-zamani"] });
    void qc.invalidateQueries({ queryKey: ["servis-is"] });
  };
  const saatAc = useMutation({
    mutationFn: (r: IsSatiri) =>
      r.tur === "ATOLYE"
        ? servisZaman.baslat({ is_id: r.id, eylem: "DIGER", faaliyet: "ATOLYE" })
        : servisZaman.baslat({ is_id: r.id, eylem: "SAHAYA_VARDIM" }),
    onSuccess: (_, r) => {
      message.success(`${r.so_no} için saat açıldı`);
      zamanTazele();
    },
    onError: (e: Error) => {
      message.error(e.message);
      zamanTazele();
    },
  });
  const saatKapa = useMutation({
    mutationFn: () => {
      if (!acikBolum) throw new Error("Açık sayaç yok");
      return servisZaman.bitir(acikBolum);
    },
    onSuccess: () => {
      message.success("Saat kapatıldı");
      zamanTazele();
    },
    onError: (e: Error) => {
      message.error(e.message);
      zamanTazele();
    },
  });

  const suzgecDegistir = (yeni: IsSuzgeci) => {
    const p = suzgecYaz(yeni);
    for (const [k, v] of Object.entries(sabitParametreler ?? {})) p.set(k, v);
    setArama(p);
    setSayfa(1);
    setSecili([]);
  };

  const kategoriSec = (kod: string) => {
    if (kategoriSecimi?.(kod)) return;
    const k = kategoriler.find((x) => x.kod === kod);
    if (!k) return;
    const yeni: IsSuzgeci = { ...urlSuzgeci };
    for (const a of kategoriAlanlari) delete yeni[a];
    if (urlSuzgeci.kpi && !k.suzgec.kpi) delete yeni.donem;
    suzgecDegistir({ ...yeni, ...k.suzgec });
  };

  const kayitlar = liste.data?.kayitlar ?? [];
  const seciliSatirlar = kayitlar.filter((r) => secili.includes(r.id));
  const seciliBirimler = new Set(seciliSatirlar.map((r) => r.birim));
  const tek = seciliSatirlar.length === 1 ? seciliSatirlar[0] : null;
  const tekKapali = tek ? KAPALI_DURUMLAR.includes(tek.status) : false;
  const aktarabilir = yetkili("servis.gor", "servis_rapor.disaaktar");
  const durumAdi = (k: string) => sozluk.data?.durumlar.find((d) => d.kod === k)?.ad ?? k;
  const beklemeAdi = (k: string | null) => beklemeNedeniAdi(k, sozluk.data?.bekleme_nedenleri);
  const banaAit = !!kullanici && suzgec.teknisyen_id === kullanici.id;
  const seciliGrup = durumGrubuBul(gorunenGruplar, suzgec.durum);
  const planlayabilir = yetkili("servis.planla");
  const yazabilir = yetkili("servis.yaz");
  // Yeni iş: `servis.yaz` ya da yalnız KURULUM açan satış destek
  // (`servis.kurulum_ac`, KARARLAR 2026-11-04 §6.5; tür formda daralır).
  const acabilir = yazabilir || yetkili("servis.kurulum_ac");
  // "+ Hızlı oluştur" → `?yeni=1`: yeni iş penceresi açılır.
  useYeniParametresi(() => setYeniAcik(true), yeniKayit && acabilir);
  const ac = (id: number) => detayAc(id);

  const kaliteYetkili = yetkili("servis.kalite_onay");
  const kaliteBekliyor = (r: IsSatiri) => ["TAMAMLANDI", "KAPATILDI"].includes(r.status) && !r.kalite_onay_at;
  const tekKaliteBekliyor = !!tek && kaliteBekliyor(tek);
  // Toplu kalite onayı (§7.3): kalite bekleyen listede çoklu seçim kendiliğinden açık.
  const kaliteListesi = kaliteYetkili && suzgec.kalite === "BEKLEYEN";
  // İş Emri Onayı: lider (kalite) ya da müdür (son onay = kapatma) onaylar.
  const onaylayabilir = kaliteYetkili || (onayEkrani && yetkili("servis.kapat"));
  // Onay ekranında yalnız TAMAMLANDI iş seçilir (2026-11-25: kapanan iş onayda yok).
  const onayBekliyor = (r: IsSatiri) => (onayEkrani ? r.status === "TAMAMLANDI" : kaliteBekliyor(r));
  const topluKaliteSatirlari = seciliSatirlar.filter(onayBekliyor);
  const topluKalite = useMutation({
    mutationFn: () =>
      (onayEkrani ? teknikServisApi.topluOnay : teknikServisApi.topluKaliteOnayi)(
        topluKaliteSatirlari.map((r) => ({ id: r.id, version: r.version })),
        topluKaliteNotu.trim() || undefined,
      ),
    onSuccess: (r) => {
      setTopluKaliteAcik(false);
      setTopluKaliteNotu("");
      setSecili([]);
      void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
      void qc.invalidateQueries({ queryKey: ["servis-is"] });
      if (r.atlanan.length) setTopluKaliteSonucu(r);
      else if (onayEkrani) {
        const kapanan = r.onaylanan.filter((o) => o.adim === "kapanis").length;
        const lider = r.onaylanan.length - kapanan;
        message.success(
          [lider && `${lider} işe ekip lideri onayı verildi`, kapanan && `${kapanan} iş son onayla kapatıldı`]
            .filter(Boolean)
            .join(", "),
        );
      } else message.success(`${r.onaylanan.length} işe kalite onayı verildi`);
    },
    onError: (e: Error) => void message.error(e.message),
  });

  const ekSuzgecSayisi = [
    suzgec.birim,
    suzgec.oncelik,
    suzgec.atanmamis,
    suzgec.kapali_dahil,
    suzgec.gecmis,
    suzgec.kalite,
    suzgec.sonuc,
    suzgec.siralama,
    suzgec.durum?.length && !seciliGrup ? 1 : undefined,
    suzgec.musteri_id,
    suzgec.adres_id,
  ].filter(Boolean).length;

  const sutunlar: ColumnsType<IsSatiri> = [
    {
      title: "Durum",
      dataIndex: "status",
      width: 150,
      align: "center",
      render: (v: string, r) => (
        <button
          type="button"
          className={`fl-durum${v === "IPTAL" ? " olumsuz" : KAPALI_DURUMLAR.includes(v) ? " kapali" : ""}`}
          title={durumAdi(v)}
          onClick={() => ac(r.id)}
        >
          {servisDurumEtiketi(v, beklemeAdi(r.aktif_bekleme))}
        </button>
      ),
    },
    {
      title: "İş No",
      dataIndex: "so_no",
      width: 170,
      align: "center",
      render: (v: string, r) => (
        <>
          <span
            // Rozet rengi işin önceliğinden (2026-11-18): kritik kırmızı, yüksek turuncu, normal sade.
            className={noRozeti ? `fl-no-rozet${r.oncelik === "KRITIK" ? " kritik" : r.oncelik === "YUKSEK" ? " yuksek" : ""}` : "fl-no-duz"}
            role="link"
            tabIndex={0}
            onClick={() => ac(r.id)}
            onKeyDown={(e) => e.key === "Enter" && ac(r.id)}
          >
            {v}
          </span>
          {ONCELIK_ETIKETLERI[r.oncelik] && (
            <span className={`fl-alt-not ${r.oncelik === "KRITIK" ? "kritik" : "uyari"}`}>
              {ONCELIK_ETIKETLERI[r.oncelik]}
            </span>
          )}
          {r.gecmis_kayit && <span className="fl-alt-not">Geçmiş kayıt</span>}
        </>
      ),
    },
    {
      title: "Bildirim\nTarihi",
      key: "tarih",
      width: 100,
      align: "center",
      responsive: ["sm"],
      render: (_, r) => gunu(r.reported_at ?? r.created_at),
    },
    {
      title: "Bildirim\nSaati",
      key: "saat",
      width: 90,
      align: "center",
      responsive: ["md"],
      render: (_, r) => saati(r.reported_at ?? r.created_at),
    },
    {
      title: "Açıklama",
      dataIndex: "konu",
      width: 320,
      render: (v: string, r) => (
        <button type="button" className="fl-aciklama" title={v} onClick={() => ac(r.id)}>
          {v}
        </button>
      ),
    },
    {
      // Rol testi 1 B13: müşteri ayrı ve varsayılan görünür sütun (telefon
      // genişliği hariç); müşterisiz açılan iş "girilmedi" diye işaretlenir.
      title: "Müşteri",
      key: "musteri",
      width: 200,
      responsive: ["sm"],
      render: (_, r) =>
        r.musteri?.title || r.customer_name_raw ? (
          <span className="fl-kucuk" style={{ fontWeight: 600 }} title={r.musteri?.title ?? r.customer_name_raw ?? ""}>
            {r.musteri?.title ?? r.customer_name_raw}
          </span>
        ) : (
          <span className="fl-kucuk-gri">Müşteri girilmedi</span>
        ),
    },
    {
      title: "Ekipman",
      dataIndex: "seriler",
      width: 150,
      align: "center",
      responsive: ["lg"],
      // 2026-12-04: ekipmanın yanında cihaz tipi.
      render: (v: string[], r) => (
        <>
          {v.length > 0 && (
            <span className="fl-kucuk">{v.slice(0, 2).join(", ") + (v.length > 2 ? ` +${v.length - 2}` : "")}</span>
          )}
          {(r.cihaz_tipleri ?? []).length > 0 && (
            <span className="fl-kucuk-gri">
              {(r.cihaz_tipleri ?? []).slice(0, 2).join(", ") +
                ((r.cihaz_tipleri ?? []).length > 2 ? ` +${(r.cihaz_tipleri ?? []).length - 2}` : "")}
            </span>
          )}
          {!v.length && !(r.cihaz_tipleri ?? []).length && <span className="fl-kucuk-gri">—</span>}
        </>
      ),
    },
    {
      title: "Mahal",
      key: "mahal",
      width: 200,
      align: "center",
      responsive: ["md"],
      render: (_, r) =>
        r.lokasyon ? (
          <span className="fl-kucuk">{[r.lokasyon.ad, r.lokasyon.il].filter(Boolean).join(" · ") || "—"}</span>
        ) : (
          <span className="fl-kucuk-gri">—</span>
        ),
    },
    {
      title: "Sistem",
      key: "sistem",
      width: 140,
      align: "center",
      responsive: ["lg"],
      render: (_, r) => (
        <>
          <span className="fl-kucuk">{BIRIM_ETIKETLERI[r.birim] ?? r.birim}</span>
          <span className="fl-kucuk-gri">
            {SERVIS_TUR_ETIKETLERI[r.tur]?.ad ?? sozluk.data?.turler.find((t) => t.kod === r.tur)?.ad ?? r.tur}
          </span>
          {alan !== "ATOLYE" && (r.calisma_yeri === "ATOLYE" || r.status === "ATOLYEDE") && (
            <span className="fl-kucuk-gri">· Atölye / Lab</span>
          )}
        </>
      ),
    },
    {
      title: "Personel",
      key: "personel",
      width: 80,
      align: "center",
      render: (_, r) => (
        <PersonelDugmesi satir={r} onTayin={planlayabilir ? () => setTekliTayin(r) : undefined} />
      ),
    },
    {
      title: "Bildiren Kişi/Tel",
      key: "bildiren",
      width: 160,
      align: "center",
      responsive: ["xl"],
      render: (_, r) =>
        r.iletisim_ad || r.iletisim_telefon ? (
          <span className="fl-kucuk-gri">{[r.iletisim_ad, r.iletisim_telefon].filter(Boolean).join(" / ")}</span>
        ) : (
          <span className="fl-kucuk-gri">/</span>
        ),
    },
    {
      title: "Kaydı Açan",
      key: "acan",
      width: 130,
      align: "center",
      responsive: ["xl"],
      render: (_, r) => <span className="fl-kucuk-gri">{r.acan?.ad ?? "—"}</span>,
    },
  ];

  const listeMenusu = [
    ...(aktarabilir ? [{ key: "excel", label: "Excel'e aktar" }] : []),
    ...(yazabilir ? [{ key: "ziyaret", label: "Ziyaret onayı", disabled: !secili.length }] : []),
    { key: "ziyaret_formu", label: "Ziyaret formu (PDF)", disabled: !secili.length },
    { key: "temizle", label: "Seçimi temizle", disabled: !secili.length },
    { type: "divider" as const },
    { key: "yenile", label: "Listeyi yenile" },
  ];
  const listeMenusuTikla = (k: string) => {
    if (k === "excel") window.open(teknikServisApi.excelYolu(suzgec), "_blank");
    else if (k === "ziyaret") setZiyaretAcik(true);
    else if (k === "ziyaret_formu") window.open(teknikServisApi.ziyaretFormuYolu(secili), "_blank");
    else if (k === "temizle") setSecili([]);
    else if (k === "yenile") void liste.refetch();
  };

  const tayinEt = () => {
    if (secili.length > 1) setTopluAtamaAcik(true);
    else if (tek) setTekliTayin(tek);
  };

  // --- Satır menüsü: sağ tık / ⋯ ile hızlı durum (2026-11-18, kullanıcı isteği) ---
  // Geçişler sunucudan (`gecisler`, yalnız yetkili olunanlar). Genel saha
  // durumları (Planlamada, İşlemde, Atölyede…) tek tıkla; bilgi isteyenler
  // (Planla, Beklemeye al, Sonuç, İptal) ayrıntıda kendi penceresini açar.
  // Birden çok iş seçiliyken seçili satırda menü toplu taşıma sunar.
  const listeyiYenile = () => {
    void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
    void qc.invalidateQueries({ queryKey: ["servis-is"] });
  };
  const tekDurum = useMutation({
    mutationFn: ({ r, hedef }: { r: IsSatiri; hedef: string; ad: string }) =>
      teknikServisApi.durum(r.id, hedef, r.status),
    onSuccess: (_, { r, ad }) => {
      message.success(`${r.so_no} → ${ad}`);
      listeyiYenile();
    },
    onError: (e: Error) => {
      message.error(e.message);
      listeyiYenile();
    },
  });
  const topluDurum = useMutation({
    mutationFn: ({ satirlar, hedef }: { satirlar: IsSatiri[]; hedef: string; ad: string }) =>
      teknikServisApi.topluDurum(
        satirlar.map((x) => ({ id: x.id, version: x.version })),
        hedef,
      ),
    onSuccess: (sonuc, { ad }) => {
      setSecili([]);
      listeyiYenile();
      if (!sonuc.atlanan.length) {
        message.success(`${sonuc.tasinan.length} iş "${ad}" durumuna taşındı`);
        return;
      }
      modal.info({
        title: `${sonuc.tasinan.length} iş "${ad}" durumuna taşındı, ${sonuc.atlanan.length} iş atlandı`,
        width: 560,
        content: (
          <ul style={{ paddingInlineStart: 18, margin: 0 }}>
            {sonuc.atlanan.map((a) => (
              <li key={a.id}>
                <b>{a.so_no ?? "—"}</b>: {a.neden}
              </li>
            ))}
          </ul>
        ),
      });
    },
    onError: (e: Error) => void message.error(e.message),
  });
  const satirMenusu = (r: IsSatiri): MenuProps | null => {
    const toplu = secili.length > 1 && secili.includes(r.id);
    if (toplu) {
      const satirlar = kayitlar.filter((x) => secili.includes(x.id));
      // Seçimdeki işlerin genel geçişleri (en az birine uyanlar); her iş sunucuda ayrı sınanır.
      const hedefler = new Map<string, { ad: string; adet: number }>();
      for (const x of satirlar)
        for (const g of x.gecisler ?? [])
          if (g.uc === "genel") {
            const v = hedefler.get(g.hedef) ?? { ad: g.ad, adet: 0 };
            hedefler.set(g.hedef, { ...v, adet: v.adet + 1 });
          }
      if (!hedefler.size) return null;
      return {
        items: [
          {
            key: "baslik",
            type: "group",
            label: `Seçili ${satirlar.length} işi taşı`,
            children: [...hedefler.entries()].map(([hedef, { ad, adet }]) => ({
              key: `toplu:${hedef}`,
              label: adet === satirlar.length ? ad : `${ad} (${adet}/${satirlar.length} iş uygun)`,
            })),
          },
        ],
        onClick: ({ key }) => {
          const hedef = String(key).replace("toplu:", "");
          const ad = hedefler.get(hedef)?.ad ?? hedef;
          modal.confirm({
            title: `${satirlar.length} iş "${ad}" durumuna taşınsın mı?`,
            content: "Geçişi uygun olmayan iş atlanır ve nedeni gösterilir.",
            okText: "Taşı",
            cancelText: "Vazgeç",
            onOk: () => topluDurum.mutateAsync({ satirlar, hedef, ad }),
          });
        },
      };
    }
    const gecisler = r.gecisler ?? [];
    const items: NonNullable<MenuProps["items"]> = [];
    if (gecisler.length)
      items.push({
        key: "durum",
        type: "group",
        label: "Durumu değiştir",
        children: gecisler.map((g) => ({
          key: `g:${g.uc}:${g.hedef}`,
          // Bilgi isteyen geçiş pencere açar ("…").
          label: g.uc === "genel" ? g.ad : g.uc === "planla" ? "Planla…" : `${g.ad}…`,
          danger: g.uc === "iptal",
        })),
      });
    if (items.length) items.push({ type: "divider" });
    items.push({ key: "ac", label: "Ayrıntıyı aç" });
    return {
      items,
      onClick: ({ key }) => {
        const k = String(key);
        if (k === "ac") {
          ac(r.id);
          return;
        }
        const [, uc, hedef] = k.split(":");
        const g = gecisler.find((x) => x.uc === uc && x.hedef === hedef);
        if (!g) return;
        if (uc === "genel") tekDurum.mutate({ r, hedef, ad: g.ad });
        else if (uc === "planla") listedenGit(`/servis-planlama?is=${r.id}`);
        else {
          setIstek({ pencere: "gecis", uc, hedef, n: Date.now() });
          ac(r.id);
        }
      },
    };
  };

  const eylemler: FioriEylem[] = [
    {
      anahtar: "liste",
      ad: "Liste",
      menu: listeMenusu,
      onMenu: listeMenusuTikla,
    },
    {
      anahtar: "saat_ac",
      ad: "Saat Aç",
      gizli: !sayacYetkili || onayEkrani,
      ipucu: acikBolum ? `Açık sayaç var (${acikBolum.so_no ?? ""}); önce Saat Kapa` : "Seçili işte sayacı başlat",
      devreDisi: !tek || tekKapali || tek.status === "BEKLEMEDE" || !!acikBolum,
      yukleniyor: saatAc.isPending,
      onClick: () => tek && saatAc.mutate(tek),
    },
    {
      anahtar: "saat_kapa",
      ad: "Saat Kapa",
      gizli: !sayacYetkili || onayEkrani,
      ipucu: acikBolum ? `${acikBolum.so_no ?? ""} sayacını bitir` : "Açık sayaç yok",
      devreDisi: !acikBolum,
      yukleniyor: saatKapa.isPending,
      onClick: () => saatKapa.mutate(),
    },
    {
      anahtar: "tayin",
      ad: secili.length > 1 ? TAYIN.topluTayin : TAYIN.tayinEt,
      ikon: <UserAddOutlined />,
      yalnizIkon: true,
      gizli: !planlayabilir || onayEkrani,
      ipucu:
        secili.length > 1 && seciliBirimler.size !== 1
          ? "Toplu tayin tek birimin işleriyle yapılır"
          : secili.length > 1
            ? `${TAYIN.topluTayin} (${secili.length} iş)`
            : TAYIN.tayinEt,
      devreDisi: !secili.length || (secili.length > 1 ? seciliBirimler.size !== 1 : tekKapali),
      onClick: tayinEt,
    },
    {
      anahtar: "iptal",
      ad: "İptal Et",
      ikon: <StopOutlined />,
      yalnizIkon: true,
      tehlikeli: true,
      gizli: !yazabilir || onayEkrani,
      devreDisi: !tek || tekKapali,
      onClick: () => {
        if (!tek) return;
        setIstek({ pencere: "iptal", n: Date.now() });
        ac(tek.id);
      },
    },
    onayEkrani || secili.length > 1
      ? {
          anahtar: "kalite",
          ad: `Seçilenleri onayla (${topluKaliteSatirlari.length})`,
          ikon: <SafetyCertificateOutlined />,
          gizli: !onaylayabilir,
          ipucu: topluKaliteSatirlari.length
            ? onayEkrani
              ? "Seçilen işlere sıradaki onay: ekip lideri onayı ya da son onay (kapatma)"
              : "Seçilen tamamlanmış işlere toplu kalite onayı"
            : onayEkrani
              ? "Onaylanacak işleri soldaki kutulardan seçin"
              : "Seçimde kalite onayı bekleyen iş yok",
          devreDisi: !topluKaliteSatirlari.length,
          yukleniyor: topluKalite.isPending,
          onClick: () => setTopluKaliteAcik(true),
        }
      : {
          anahtar: "kalite",
          ad: "Kalite Onayı",
          ikon: <SafetyCertificateOutlined />,
          yalnizIkon: true,
          gizli: !kaliteYetkili,
          ipucu: !tek
            ? kaliteListesi
              ? "Kalite onayı: bir ya da birden çok iş seçin"
              : "Kalite onayı: bir iş seçin"
            : tek.kalite_onay_at
              ? "Kalite onayı verilmiş"
              : tekKaliteBekliyor
                ? "Kalite onayı ver"
                : "Kalite onayı iş tamamlandıktan sonra verilir",
          devreDisi: !tekKaliteBekliyor,
          onClick: () => {
            if (!tek) return;
            setIstek({ pencere: "kalite", n: Date.now() });
            ac(tek.id);
          },
        },
    {
      anahtar: "duzenle",
      ad: "Düzenle",
      ikon: <EditOutlined />,
      yalnizIkon: true,
      gizli: !yazabilir || onayEkrani,
      devreDisi: !tek || tek.status === "IPTAL",
      onClick: () => {
        if (!tek) return;
        setIstek({ pencere: "duzenle", n: Date.now() });
        ac(tek.id);
      },
    },
    {
      anahtar: "pdf",
      ad:
        secili.length > 1
          ? "Ziyaret formu (PDF)"
          : tek && guvenlikFormluMu(tek.birim)
            ? `${guvenlikFormAdi(tek.tur)} (PDF)`
            : "Servis formu (PDF)",
      ikon: <FilePdfOutlined />,
      yalnizIkon: true,
      devreDisi: !secili.length,
      href: tek
        ? guvenlikFormluMu(tek.birim)
          ? teknikServisApi.guvenlikFormuYolu(tek.id)
          : teknikServisApi.servisFormuYolu(tek.id)
        : secili.length
          ? teknikServisApi.ziyaretFormuYolu(secili)
          : undefined,
    },
  ];

  // "Yeni Kayıt" alt çubuktan üste, aramanın hemen altına alındı (2026-11-18).
  const yeniDugmesi =
    yeniKayit && acabilir ? (
      <Button type="primary" icon={<PlusOutlined />} onClick={() => setYeniAcik(true)}>
        Yeni Kayıt
      </Button>
    ) : undefined;

  const suzgecPaneli = (
    <Row gutter={[8, 8]}>
      <Col xs={12} md={6}>
        {/* S7.2: birim menü kökü değil, burada süzgeç. Tek birimli kullanıcıda
            kendiliğinden seçili ve kilitli (sunucu zaten o birimle süzer). */}
        <Select
          allowClear={!tekBirim}
          disabled={!!tekBirim}
          style={{ width: "100%" }}
          placeholder="Birim"
          value={suzgec.birim ?? tekBirim}
          onChange={(v) => suzgecDegistir({ ...urlSuzgeci, birim: v })}
          options={birimSecenekleri.map((b) => ({ value: b.kod, label: b.ad }))}
        />
      </Col>
      <Col xs={12} md={6}>
        <Select
          allowClear
          mode="multiple"
          maxTagCount={1}
          style={{ width: "100%" }}
          placeholder="Durum (ayrıntılı)"
          value={suzgec.durum}
          onChange={(v) => suzgecDegistir({ ...urlSuzgeci, durum: v.length ? v : undefined })}
          options={(sozluk.data?.durumlar ?? []).map((d) => ({
            value: d.kod,
            label: servisDurumEtiketi(d.kod),
          }))}
        />
      </Col>
      <Col xs={12} md={6}>
        <Select
          allowClear
          style={{ width: "100%" }}
          placeholder="Öncelik"
          value={suzgec.oncelik}
          onChange={(v) => suzgecDegistir({ ...urlSuzgeci, oncelik: v })}
          options={Object.entries(ONCELIK_ADLARI).map(([k, v]) => ({ value: k, label: v }))}
        />
      </Col>
      <Col xs={12} md={6}>
        <Select
          style={{ width: "100%" }}
          value={suzgec.siralama ?? "yeni"}
          onChange={(v) => suzgecDegistir({ ...urlSuzgeci, siralama: v === "yeni" ? undefined : v })}
          options={[
            { value: "yeni", label: "En yeni" },
            { value: "eski", label: "En eski" },
            { value: "oncelik", label: "Önceliğe göre" },
            { value: "no", label: "İş numarası" },
          ]}
        />
      </Col>
      <Col xs={24}>
        <Space wrap>
          <Checkbox
            checked={!!suzgec.atanmamis}
            onChange={(e) => suzgecDegistir({ ...urlSuzgeci, atanmamis: e.target.checked || undefined })}
          >
            {TAYIN.tayinEdilmemis}
          </Checkbox>
          <Checkbox
            checked={!!suzgec.kapali_dahil}
            onChange={(e) => suzgecDegistir({ ...urlSuzgeci, kapali_dahil: e.target.checked || undefined })}
          >
            Eski kapalı işler dahil
          </Checkbox>
          <Checkbox
            checked={!!suzgec.gecmis}
            onChange={(e) => suzgecDegistir({ ...urlSuzgeci, gecmis: e.target.checked || undefined })}
          >
            Yalnız geçmiş kayıtlar
          </Checkbox>
          <Checkbox
            checked={suzgec.kalite === "BEKLEYEN"}
            onChange={(e) => suzgecDegistir({ ...urlSuzgeci, kalite: e.target.checked ? "BEKLEYEN" : undefined })}
          >
            Ekip lideri onayı bekleyenler
          </Checkbox>
          <Checkbox
            checked={suzgec.sonuc === "TEKLIF_SUNULACAK"}
            onChange={(e) =>
              suzgecDegistir({ ...urlSuzgeci, sonuc: e.target.checked ? "TEKLIF_SUNULACAK" : undefined })
            }
          >
            Teklif sunulacak
          </Checkbox>
          {ekSuzgecSayisi > 0 && (
            <Button
              size="small"
              type="link"
              onClick={() =>
                suzgecDegistir({
                  q: urlSuzgeci.q,
                  tur: urlSuzgeci.tur,
                  kpi: urlSuzgeci.kpi,
                  donem: urlSuzgeci.donem,
                  teknisyen_id: urlSuzgeci.teknisyen_id,
                  durum: seciliGrup ? urlSuzgeci.durum : undefined,
                })
              }
            >
              Süzgeci temizle
            </Button>
          )}
        </Space>
      </Col>
    </Row>
  );

  const ustBilgi =
    suzgec.kpi && !uyanKategori?.suzgec.kpi && !varsayilan?.suzgec.kpi ? (
      <Space wrap>
        <Tag
          color="blue"
          closable
          onClose={(e) => {
            e.preventDefault();
            suzgecDegistir({ ...urlSuzgeci, kpi: undefined, donem: undefined });
          }}
        >
          Panel: {KPI_ADLARI[suzgec.kpi] ?? suzgec.kpi}
          {suzgec.donem
            ? ` · ${
                DONEMLER.find((d) => d.kod === suzgec.donem)?.ad ?? donemAraligiMetni(suzgec.donem) ?? suzgec.donem
              }`
            : ""}
        </Tag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Liste panel kutusunun süzgeciyle açıldı (sayı = liste).
        </Typography.Text>
      </Space>
    ) : hatirlandi && HATIRLANAN_SUZGECLER.some((k) => arama.has(k)) ? (
      <Space wrap>
        <Tag
          color="gold"
          closable
          onClose={(e) => {
            e.preventDefault();
            setHatirlandi(false);
            const yeni: IsSuzgeci = { ...urlSuzgeci };
            for (const k of HATIRLANAN_SUZGECLER) delete yeni[k];
            suzgecDegistir(yeni);
          }}
        >
          Son kullandığınız süzgeç uygulandı
        </Tag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Kaldırmak için etiketi kapatın.
        </Typography.Text>
      </Space>
    ) : suzgec.sonuc === "TEKLIF_SUNULACAK" ? (
      <Space wrap>
        <Tag
          color="purple"
          closable
          onClose={(e) => {
            e.preventDefault();
            suzgecDegistir({ ...urlSuzgeci, sonuc: undefined });
          }}
        >
          Sonuç: Teklif sunulacak
        </Tag>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          Sonucu "teklif sunulacak" girilmiş işler — teklif hazırlanacak liste.
        </Typography.Text>
      </Space>
    ) : suzgec.musteri_id || suzgec.adres_id ? (
      <Tag
        closable
        onClose={(e) => {
          e.preventDefault();
          suzgecDegistir({ ...urlSuzgeci, musteri_id: undefined, adres_id: undefined });
        }}
      >
        Müşteri/tesis süzgeci
      </Tag>
    ) : null;

  return (
    <>
      <ListeRaporu<IsSatiri>
        kategoriler={kategoriler}
        seciliKategori={seciliKategori}
        onKategori={kategoriSec}
        kategoriBasligi={kategoriBasligi}
        kayitSayisi={liste.data?.toplam}
        ustSag={
          <Input.Search
            allowClear
            size="small"
            style={{ width: ekran.sm ? 260 : 180 }}
            placeholder="İş no, seri, konu, müşteri…"
            value={aramaMetni}
            onChange={(e) => setAramaMetni(e.target.value)}
            onSearch={(q) => suzgecDegistir({ ...urlSuzgeci, q: q.trim() || undefined })}
          />
        }
        // İş Emri Onayı: durum çubuğu ve süzgeç rozeti yok (liste zaten
        // "onay bekleyen" süzgecidir; YENİ/TAYİN… seçimi boş liste verirdi).
        durumCubugu={
          onayEkrani
            ? undefined
            : {
                gruplar: gorunenGruplar,
                onEk: alan ? (
                  <Segmented
                    size="small"
                    className="fl-alan-anahtari"
                    value={alan}
                    options={ALAN_SECENEKLERI}
                    onChange={(v) => {
                      const yeni: IsSuzgeci = { ...urlSuzgeci, alan: String(v) };
                      // Öteki tarafta karşılığı olmayan durum seçimi düşer.
                      const grup = durumGrubuBul(durumGruplari, urlSuzgeci.durum);
                      if (grup && (v === "ATOLYE" ? ["YOLA_CIKILDI", "SAHADA"] : ["ATOLYEDE"]).includes(grup))
                        delete yeni.durum;
                      suzgecDegistir(yeni);
                    }}
                  />
                ) : undefined,
                secili: seciliGrup,
                onSec: (kod) =>
                  suzgecDegistir({
                    ...urlSuzgeci,
                    durum: kod ? durumGruplari.find((g) => g.kod === kod)?.durumlar : undefined,
                  }),
                banaAit,
                onBanaAit: kullanici
                  ? (v) => suzgecDegistir({ ...urlSuzgeci, teknisyen_id: v ? kullanici.id : undefined })
                  : undefined,
                onYenile: () => void liste.refetch(),
                yenileniyor: liste.isFetching,
                // Sunucu varsayılanı (is_emirleri.liste_sorgusu, LISTE_KAPALI_GUN):
                // durum/KPI/kalite süzgeci yokken 90 günden eski kapalı işler
                // gelmez; düğme toplamı listeyle bu yüzden tutmaz (2026-12-15).
                not:
                  suzgec.durum?.length || suzgec.durum_grubu || suzgec.kpi || suzgec.kapali_dahil || suzgec.kalite
                    ? undefined
                    : kapaliGorur
                      ? "Açık işler + son 90 günde kapananlar"
                      : "Açık işler + son 90 günde tamamlananlar",
                notIpucu:
                  "Düğme seçili değilken 90 günden eski tamamlanan, kapatılan ve iptal edilen işler listelenmez. Hepsini görmek için durum düğmesine basın.",
                onSuzgec: () => setSuzgecAcik(!suzgecAcik),
                suzgecAcik,
                suzgecSayisi: ekSuzgecSayisi,
              }
        }
        suzgecPaneli={suzgecPaneli}
        ustBilgi={ustBilgi}
        sutunlar={sutunlar}
        veri={kayitlar}
        satirAnahtari="id"
        yukleniyor={liste.isFetching}
        bosMetin={
          liste.isError ? (
            (liste.error as Error).message
          ) : onayEkrani ? (
            <Empty
              image={Empty.PRESENTED_IMAGE_SIMPLE}
              description={suzgec.q ? "Aramayla eşleşen onay bekleyen iş yok" : "Onay bekleyen iş yok"}
            >
              {suzgec.q && (
                <Button
                  size="small"
                  onClick={() => {
                    setAramaMetni("");
                    suzgecDegistir({ ...urlSuzgeci, q: undefined });
                  }}
                >
                  Aramayı temizle
                </Button>
              )}
            </Empty>
          ) : (
            <BosListeMesaji
              suzgecli={ekSuzgecSayisi > 0 || !!suzgec.durum?.length || !!suzgec.q || !!suzgec.kpi || !!suzgec.tur}
              yeniAcabilir={yeniKayit && acabilir}
              temizle={() => {
                setAramaMetni("");
                setHatirlandi(false);
                // Menüden gelen birim korunur (Güvenlik › Kurulum → Güvenlik).
                suzgecDegistir({ birim: urlSuzgeci.birim });
              }}
              yeni={() => setYeniAcik(true)}
            />
          )
        }
        // Gizlenen (responsive) sütunlar kadar daralır: 375 px'te yalnız
        // durum, no, açıklama ve personel kalır, tablo kendi içinde kayar.
        scrollX={ekran.xl ? 1540 : ekran.lg ? 1380 : ekran.md ? 1210 : ekran.sm ? 1060 : 720}
        // Seçim her zaman onay kutusuyla; başlıktaki kutu hepsini seçer (2026-11-18).
        secimModu="coklu"
        secili={secili}
        onSecim={(k) => setSecili(k as number[])}
        onSatirAc={(r) => ac(r.id)}
        sayfalama={{
          sayfa,
          boyut: SAYFA_BOYU,
          toplam: liste.data?.toplam ?? 0,
          onChange: (s) => {
            setSayfa(s);
            setSecili([]);
          },
        }}
        satirMenusu={onayEkrani ? undefined : satirMenusu}
        eylemler={eylemler}
        ustEylem={yeniDugmesi}
        eylemBilgisi={
          acikBolum ? <CanliSayac soNo={acikBolum.so_no} baslangic={acikBolum.started_at} /> : undefined
        }
      />

      <IcerikCekmecesi
        open={yeniAcik}
        title="Yeni servis işi"
        onClose={() => setYeniAcik(false)}
        destroyOnHidden
      >
        <ServisIsFormu
          formVerileri={sozluk.data}
          varsayilan={{ birim: suzgec.birim, tur: suzgec.tur }}
          onKaydedildi={(d) => {
            setYeniAcik(false);
            void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
            detayAc(d.id);
          }}
          onVazgec={() => setYeniAcik(false)}
        />
      </IcerikCekmecesi>

      {detayId != null && (
        <IsDetayCekmecesi
          key={detayId}
          id={detayId}
          sozluk={sozluk.data}
          istek={istek}
          isAc={(x) => {
            setIstek(null);
            detayAc(x);
          }}
          kapat={() => {
            setIstek(null);
            detayAc(null);
          }}
        />
      )}

      {tekliTayin && (
        <TekliTayin
          key={tekliTayin.id}
          satir={tekliTayin}
          kapat={(yenile) => {
            setTekliTayin(null);
            if (yenile) {
              void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
              void qc.invalidateQueries({ queryKey: ["servis-is", tekliTayin.id] });
              void qc.invalidateQueries({ queryKey: ["servis-is-ekip", tekliTayin.id] });
            }
          }}
        />
      )}
      {seciliBirimler.size === 1 && (
        <AtamaPenceresi
          birim={[...seciliBirimler][0]}
          isIdler={secili}
          mevcut={[]}
          acik={topluAtamaAcik}
          kapat={() => setTopluAtamaAcik(false)}
          bitti={() => {
            setTopluAtamaAcik(false);
            setSecili([]);
            void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
          }}
        />
      )}
      <Modal
        title={
          onayEkrani
            ? `Seçilen işleri onayla (${topluKaliteSatirlari.length} iş)`
            : `Toplu kalite onayı (${topluKaliteSatirlari.length} iş)`
        }
        open={topluKaliteAcik}
        onCancel={() => setTopluKaliteAcik(false)}
        onOk={() => topluKalite.mutate()}
        okText="Onayla"
        cancelText="Vazgeç"
        confirmLoading={topluKalite.isPending}
        destroyOnHidden
      >
        <Space orientation="vertical" style={{ width: "100%" }}>
          <Typography.Text type="secondary">
            {onayEkrani &&
              "Her işe sıradaki onay verilir: ekip lideri onayı bekleyen işe lider onayı, lider onayı verilmiş işe son onay (iş kapanır). "}
            Her iş ayrı sınanır: işte çalışmış olduğunuz ya da başkasının değiştirdiği iş atlanır ve nedeniyle
            listelenir; diğerleri onaylanır.
            {secili.length > topluKaliteSatirlari.length &&
              ` Seçimdeki ${secili.length - topluKaliteSatirlari.length} iş onay beklemediği için gönderilmez.`}
          </Typography.Text>
          <Input.TextArea
            rows={2}
            maxLength={500}
            placeholder={onayEkrani ? "Onay notu (isteğe bağlı, tüm işlere yazılır)" : "Kalite notu (isteğe bağlı, tüm işlere yazılır)"}
            value={topluKaliteNotu}
            onChange={(e) => setTopluKaliteNotu(e.target.value)}
          />
        </Space>
      </Modal>
      <Modal
        title={onayEkrani ? "Toplu onay sonucu" : "Toplu kalite onayı sonucu"}
        open={!!topluKaliteSonucu}
        onCancel={() => setTopluKaliteSonucu(null)}
        onOk={() => setTopluKaliteSonucu(null)}
        okText="Tamam"
        cancelButtonProps={{ style: { display: "none" } }}
      >
        {topluKaliteSonucu && (
          <Space orientation="vertical" style={{ width: "100%" }}>
            <Alert
              type={topluKaliteSonucu.onaylanan.length ? "success" : "warning"}
              showIcon
              title={`${topluKaliteSonucu.onaylanan.length} iş onaylandı, ${topluKaliteSonucu.atlanan.length} iş atlandı`}
            />
            <List
              size="small"
              header={<Typography.Text strong>Atlananlar</Typography.Text>}
              dataSource={topluKaliteSonucu.atlanan}
              renderItem={(a) => (
                <List.Item>
                  <Space orientation="vertical" size={0}>
                    {a.so_no ? (
                      <Button
                        type="link"
                        size="small"
                        style={{ padding: 0 }}
                        onClick={() => {
                          setTopluKaliteSonucu(null);
                          ac(a.id);
                        }}
                      >
                        {a.so_no}
                      </Button>
                    ) : (
                      <Typography.Text type="secondary">Kayıt</Typography.Text>
                    )}
                    <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                      {a.neden}
                    </Typography.Text>
                  </Space>
                </List.Item>
              )}
            />
          </Space>
        )}
      </Modal>
      <OnayPenceresi
        isIdler={secili}
        acik={ziyaretAcik && secili.length > 0}
        kapat={() => setZiyaretAcik(false)}
        bitti={() => {
          setZiyaretAcik(false);
          void qc.invalidateQueries({ queryKey: ["servis-isleri"] });
        }}
      />
    </>
  );
}

// --- Sayfa ----------------------------------------------------------------------------------

export default function ServisIsleriPage() {
  const git = useNavigate();
  const { id } = useParams();
  const [arama] = useSearchParams();
  const yolEki = arama.toString() ? `?${arama.toString()}` : "";
  return (
    <ServisIsListesi
      hatirlaAnahtari="servis-isleri"
      alanAnahtari
      detayId={id ? Number(id) : null}
      detayAc={(x) => git(x ? `/servis-isleri/${x}${yolEki}` : `/servis-isleri${yolEki}`)}
    />
  );
}
