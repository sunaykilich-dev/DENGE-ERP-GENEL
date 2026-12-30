/**
 * Plan Penceresi — tekli / toplu / yeniden plan (TS-041/043/045/046/047).
 *
 * Tek pencere üç işi görür; kural sunucudadır, pencere yalnız yansıtır:
 * - **tekli:** `PUT /isler/{id}/plan`; mevcut plan ön dolumu ve iyimser kilit
 *   (`beklenen_aktif_plan_id`); ekip alanlarına dokunulmadıysa ekip
 *   gönderilmez (sunucu mevcut ekibi korur). Saha önerisi yalnız BOŞ alanları
 *   doldurur.
 * - **toplu:** `POST /toplu-plan` — aynı müşteri + lokasyon + birim, plansız
 *   işler tek ziyarete; ekip zorunlu. PB toplu planlama da bu pencereyi kullanır.
 * - **yeniden:** `POST /yeniden-plan` — ziyaret kartında seçilen işler;
 *   tarih/saat değişirse neden zorunlu.
 * - **Çakışma (409 `PLAN_CAKISMA`):** liste + gerekçe (≥10 karakter) ile
 *   "Gerekçeyle Kaydet". Kapsam dışı çakışan iş "başka birim işi" olarak
 *   maskeli gelir. Diğer 409'larda iş no listesi ya da "yenileyin" mesajı.
 * - **Geçmiş tarih (409 `GECMIS_TARIH`, KARARLAR 2026-11-04 §6.9):** engel
 *   değil uyarı; kısa gerekçe (≥10 karakter) sorulur ve aynı istek
 *   `gecmis_tarih_gerekcesi` ile yinelenir (göç/geriye dönük kayıt meşru).
 * - **Sahada kimse yok:** ekip gönderilen planda en az bir teknisyen ya da
 *   sahaya giden şef gerekir (tekli ve toplu aynı kural, §6.9); pencere
 *   göndermeden önce aynı kuralı alan hatası olarak gösterir.
 * - **Planlama birimi (2026-12-30):** Gün (varsayılan; başlangıç–bitiş tarihi,
 *   saat yok), Saat ya da Dakika (tek gün, başlangıç saati ve süre).
 * - **Plan tayin değildir:** ekip seçilmeden kaydedilen iş "Planlanıyor" kalır;
 *   ekip verilince "Tayin edildi" olur.
 * - **Sorumlu:** ekipteki teknisyen ya da şef olabilir (§6.6); seçilmezse
 *   sunucu ilk teknisyeni, teknisyen yoksa sahaya giden ilk şefi seçer.
 */
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Checkbox,
  Col,
  DatePicker,
  Descriptions,
  Form,
  Input,
  InputNumber,
  List,
  Modal,
  Row,
  Segmented,
  Select,
  Tag,
  TimePicker,
  Typography,
} from "antd";
import dayjs, { type Dayjs } from "dayjs";
import { useEffect, useState } from "react";

import type { ApiError } from "../api/client";
import { personelApi } from "../api/personel";
import {
  type Cakisma,
  GEREKCE_ALT,
  gecmisTarihHatasi,
  PLAN_NEDENLERI,
  type Plan,
  type PlanGirdisi,
  type SureBirimi,
  planCakismasi,
  planlamaApi,
  sorunluIsler,
} from "../api/servisPlanlama";
import GorevlendirmePenceresi from "./GorevlendirmePenceresi";
import { TAYIN } from "../fiori/etiketler";

export type PlanModu = "tekli" | "toplu" | "yeniden";

export interface PlanPenceresiProps {
  acik: boolean;
  mod: PlanModu;
  isIdler: number[];
  /** İşlerin birimi: ekip ve araç seçenekleri bu birimden gelir. */
  birim: string;
  baslik?: string;
  /** Tekli/yeniden planda ön dolum (aktif plan). */
  mevcut?: Plan | null;
  /** Yeni planın önerilen günü (takvimde tıklanan gün). */
  varsayilanGun?: string;
  /**
   * Yeni plan için ön dolum (TS-190 bölge önerisi: önceki ziyaret bittikten
   * sonraki saat ve aynı ekip). Mevcut plan varsa yok sayılır.
   */
  varsayilan?: { baslangic_saati?: string | null; teknisyen_idler?: number[]; arac_id?: number | null };
  onKapat: () => void;
  onKaydedildi: () => void;
}

interface PlanFormu {
  sure_birimi: SureBirimi;
  plan_tarihi: Dayjs;
  /** Yalnız günlük planda. */
  bitis_tarihi?: Dayjs | null;
  baslangic_saati?: Dayjs | null;
  /** Seçili birimde (saat ya da dakika); günlük planda kullanılmaz. */
  sure?: number;
  sef_idler?: number[];
  sef_sahada?: boolean;
  teknisyen_idler?: number[];
  sorumlu_id?: number | null;
  arac_id?: number | null;
  saha_bolgesi?: string;
  saha_notu?: string;
  plan_notu?: string;
  degisim_nedeni?: string;
  degisim_notu?: string;
}

/** Bir planın azami günü (sunucu `PLAN_GUN_UST`). */
const GUN_UST = 60;
const BIRIM_SECENEKLERI: { value: SureBirimi; label: string }[] = [
  { value: "GUN", label: "Gün" },
  { value: "SAAT", label: "Saat" },
  { value: "DK", label: "Dakika" },
];
/** Süre alanının birime göre sınırları (15 dk – 24 saat). */
const SURE_SINIRI = {
  SAAT: { min: 0.5, max: 24, step: 0.5, etiket: "Planlanan süre (saat)" },
  DK: { min: 15, max: 1440, step: 15, etiket: "Planlanan süre (dk)" },
};

const EKIP_ALANLARI = ["sef_idler", "sef_sahada", "teknisyen_idler", "sorumlu_id"] as const;
const nedenSecenekleri = Object.entries(PLAN_NEDENLERI).map(([value, label]) => ({ value, label }));
const ALAN_ADLARI: Record<string, string> = {
  tesis_adi: "Tesis",
  il: "İl",
  ilce: "İlçe",
  acik_adres: "Açık adres",
  erisim_notu: "Erişim notu",
  irtibat_adi: "Saha yetkilisi",
  irtibat_telefon: "Telefon",
};
const TEKNISYEN_EKI: Record<string, string> = { STAJYER: " (stajyer)", KIRALAMA: " (kiralama)" };
const SAHADA_KIMSE_YOK =
  "Sahada kimse yok: en az bir teknisyen seçin ya da \"Şef sahaya gidiyor\" kutusunu işaretleyin.";
const CAKISMA_TURLERI: Record<string, string> = {
  KISI: "Personel",
  ARAC: "Araç",
  MUSAITLIK: "Müsaitlik bloğu",
};

export default function PlanPenceresi({
  acik,
  mod,
  isIdler,
  birim,
  baslik,
  mevcut,
  varsayilanGun,
  varsayilan,
  onKapat,
  onKaydedildi,
}: PlanPenceresiProps) {
  const { message } = App.useApp();
  const [form] = Form.useForm<PlanFormu>();
  const [cakismalar, setCakismalar] = useState<Cakisma[] | null>(null);
  const [gerekce, setGerekce] = useState("");
  const [bekleyen, setBekleyen] = useState<PlanGirdisi | null>(null);
  // 409 GECMIS_TARIH: sunucunun mesajı (null = pencere kapalı) ve gerekçe.
  const [gecmisMesaji, setGecmisMesaji] = useState<string | null>(null);
  const [gecmisGerekce, setGecmisGerekce] = useState("");
  // Yol görevlendirmesi ve harcırah (2026-12-16): ekip ve gün plandan gelir.
  const [gorev, setGorev] = useState<{ personel: number[]; gidis: string | null } | null>(null);

  const kisiler = useQuery({
    queryKey: ["atanabilir", birim],
    queryFn: () => personelApi.atanabilir(birim),
    enabled: acik && !!birim,
  });
  const araclar = useQuery({
    queryKey: ["servis-araclar", birim, true],
    queryFn: () => planlamaApi.araclar(birim, true),
    enabled: acik && !!birim,
  });
  const tekIs = mod === "tekli" && isIdler.length === 1 ? isIdler[0] : null;
  const oneri = useQuery({
    queryKey: ["saha-onerisi", tekIs],
    queryFn: () => planlamaApi.sahaOnerisi(tekIs!),
    enabled: acik && tekIs != null,
  });

  useEffect(() => {
    if (!acik) return;
    setCakismalar(null);
    setGerekce("");
    setGecmisMesaji(null);
    setGecmisGerekce("");
    form.resetFields();
    const sefler = mevcut?.ekip.filter((u) => u.rol === "SEF") ?? [];
    const ilkGun = dayjs(mevcut?.plan_tarihi ?? varsayilanGun ?? undefined);
    // Yeni plan gün bazlıdır; saat önerisiyle gelen (bölge önerisi) saatli açılır.
    const birimi: SureBirimi = mevcut?.sure_birimi ?? (varsayilan?.baslangic_saati ? "SAAT" : "GUN");
    form.setFieldsValue({
      sure_birimi: birimi,
      plan_tarihi: ilkGun,
      bitis_tarihi: mevcut ? dayjs(mevcut.bitis_tarihi) : ilkGun,
      baslangic_saati: mevcut
        ? mevcut.baslangic_saati
          ? dayjs(mevcut.baslangic_saati, "HH:mm")
          : null
        : dayjs(varsayilan?.baslangic_saati ?? "09:00", "HH:mm"),
      sure: birimi === "DK" ? (mevcut?.sure_dk ?? 60) : mevcut?.sure_dk ? mevcut.sure_dk / 60 : 1,
      sef_idler: sefler.map((u) => u.user_id),
      sef_sahada: sefler.some((u) => u.sahaya_gidiyor),
      teknisyen_idler: mevcut
        ? mevcut.ekip.filter((u) => u.rol === "TEKNISYEN").map((u) => u.user_id)
        : varsayilan?.teknisyen_idler,
      arac_id: mevcut ? mevcut.arac_id : (varsayilan?.arac_id ?? null),
      saha_bolgesi: mevcut?.saha_bolgesi ?? undefined,
      saha_notu: mevcut?.saha_notu ?? undefined,
      plan_notu: mevcut?.plan_notu ?? undefined,
    });
  }, [acik, mevcut, varsayilanGun, varsayilan, form]);

  // Saha önerisi yalnız boş alanları doldurur (kullanıcının yazdığı ezilmez).
  useEffect(() => {
    if (!oneri.data) return;
    for (const a of oneri.data.alanlar) {
      if (a.alan !== "saha_bolgesi" && a.alan !== "saha_notu") continue;
      if (!form.getFieldValue(a.alan) && !form.isFieldTouched(a.alan)) {
        form.setFieldValue(a.alan, String(a.deger));
      }
    }
  }, [oneri.data, form]);

  const kaydet = useMutation({
    mutationFn: async (g: PlanGirdisi) => {
      if (mod === "tekli") return planlamaApi.planla(isIdler[0], g);
      if (mod === "toplu") return planlamaApi.topluPlan(isIdler, g);
      return planlamaApi.yenidenPlan(isIdler, g);
    },
    onSuccess: (sonuc) => {
      if (sonuc && "plan" in sonuc && !sonuc.plan.ekip.length) {
        message.warning("Plan kaydedildi. Ekip seçilmedi: iş henüz tayin edilmedi.");
      } else {
        message.success(
          mod === "toplu" ? `${isIdler.length} iş tek ziyarette planlandı` : "Plan kaydedildi",
        );
      }
      const uyarilar = sonuc?.uyarilar ?? [];
      if (uyarilar.length) {
        // TS-198: yetkinlik eksikliği planı engellemez, yalnız uyarır.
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
      setCakismalar(null);
      setGecmisMesaji(null);
      onKaydedildi();
    },
    onError: (e: ApiError, g) => {
      const gecmis = gecmisTarihHatasi(e);
      if (gecmis) {
        // Gerekçe sorulur; çakışma penceresi açıksa kapanır (yanıt sırası sunucuda).
        setBekleyen(g);
        setCakismalar(null);
        setGecmisMesaji(gecmis);
        return;
      }
      const liste = planCakismasi(e);
      if (liste) {
        setBekleyen(g);
        setGecmisMesaji(null);
        setCakismalar(liste);
        return;
      }
      if (/sahada kimse yok/i.test(e.message)) {
        // Sunucu reddi (tekli/toplu aynı kural): ilgili alanın altında da göster.
        setCakismalar(null);
        setGecmisMesaji(null);
        form.setFields([{ name: "teknisyen_idler", errors: [SAHADA_KIMSE_YOK] }]);
        message.error(SAHADA_KIMSE_YOK);
        return;
      }
      const isler = sorunluIsler(e);
      if (isler.length) {
        message.error(e.message);
      } else if (e.cakisma) {
        message.error(`${e.message} Gerekirse sayfayı yenileyip tekrar deneyin.`);
      } else {
        message.error(e.message);
      }
    },
  });

  const girdiUret = (v: PlanFormu): PlanGirdisi => {
    const sefler = v.sef_idler ?? [];
    const teknisyenler = v.teknisyen_idler ?? [];
    // Ekip alanına dokunulup boş bırakıldıysa plan ekipsizdir (tayin sonra yapılır).
    const ekipsiz = !sefler.length && !teknisyenler.length && !mevcut?.ekip.length;
    const ekipDegisti =
      mod !== "tekli" || (!ekipsiz && EKIP_ALANLARI.some((a) => form.isFieldTouched(a)));
    const gunluk = v.sure_birimi === "GUN";
    return {
      plan_tarihi: v.plan_tarihi.format("YYYY-MM-DD"),
      bitis_tarihi: gunluk ? (v.bitis_tarihi ?? v.plan_tarihi).format("YYYY-MM-DD") : null,
      baslangic_saati: !gunluk && v.baslangic_saati ? v.baslangic_saati.format("HH:mm") : null,
      sure_birimi: v.sure_birimi,
      sure_dk: gunluk ? null : Math.round(v.sure! * (v.sure_birimi === "SAAT" ? 60 : 1)),
      ekip:
        mod === "yeniden" && !EKIP_ALANLARI.some((a) => form.isFieldTouched(a))
          ? null
          : ekipDegisti
            ? {
                sef_idler: sefler,
                sahaya_giden_sefler: v.sef_sahada ? sefler : [],
                teknisyen_idler: teknisyenler,
                // Ekipten çıkarılmış kişi sorumlu gönderilmez (sunucu 400 verirdi).
                sorumlu_id:
                  v.sorumlu_id != null && (teknisyenler.includes(v.sorumlu_id) || sefler.includes(v.sorumlu_id))
                    ? v.sorumlu_id
                    : null,
              }
            : null,
      arac_id: v.arac_id ?? null,
      saha_bolgesi: v.saha_bolgesi || null,
      saha_notu: v.saha_notu || null,
      plan_notu: v.plan_notu || null,
      degisim_nedeni: v.degisim_nedeni || null,
      degisim_notu: v.degisim_notu || null,
      beklenen_aktif_plan_id: mod === "tekli" ? (mevcut?.id ?? null) : null,
    };
  };

  const gonder = async () => {
    const v = await form.validateFields();
    const g = girdiUret(v);
    // Ekip gönderiliyorsa sahada en az bir kişi (sunucuyla aynı kural, §6.9).
    if (g.ekip && !g.ekip.teknisyen_idler.length && !g.ekip.sahaya_giden_sefler.length) {
      form.setFields([{ name: "teknisyen_idler", errors: [SAHADA_KIMSE_YOK] }]);
      return;
    }
    kaydet.mutate(g);
  };

  const sefSecenekleri = (kisiler.data ?? [])
    .filter((k) => k.saha_rolu === "SEF")
    .map((k) => ({ value: k.id, label: k.giris_acik ? k.ad : `${k.ad} (girişsiz)` }));
  const teknisyenSecenekleri = (kisiler.data ?? [])
    .filter((k) => k.saha_rolu !== "SEF")
    .map((k) => ({ value: k.id, label: `${k.ad}${TEKNISYEN_EKI[k.saha_rolu] ?? ""}` }));
  const kisiAdi = (id: number | null) =>
    (kisiler.data ?? []).find((k) => k.id === id)?.ad ?? (id ? `#${id}` : "");
  const aracSecenekleri = (araclar.data ?? []).map((a) => ({
    value: a.id,
    label: a.birim ? a.plaka : `${a.plaka} (ortak havuz)`,
  }));
  const secilenTeknisyenler: number[] = Form.useWatch("teknisyen_idler", form) ?? [];
  const secilenSefler: number[] = Form.useWatch("sef_idler", form) ?? [];
  // Sorumlu: ekipteki teknisyen ya da şef (§6.6).
  const sorumluAdaylari = [...secilenTeknisyenler, ...secilenSefler.filter((id) => !secilenTeknisyenler.includes(id))];
  const secilenTarih: Dayjs | undefined = Form.useWatch("plan_tarihi", form);
  const secilenBitis: Dayjs | null | undefined = Form.useWatch("bitis_tarihi", form);
  const sureBirimi: SureBirimi = Form.useWatch("sure_birimi", form) ?? "GUN";
  const gunSayisi =
    secilenTarih && secilenBitis ? secilenBitis.startOf("day").diff(secilenTarih.startOf("day"), "day") + 1 : 1;

  /** Başlangıç değişince aralığın uzunluğu korunur (3 günlük iş 3 gün kalır). */
  const baslangicDegisti = (yeni: Dayjs | null) => {
    if (yeni) form.setFieldValue("bitis_tarihi", yeni.add(Math.max(gunSayisi, 1) - 1, "day"));
  };
  /** Birim değişince girilmiş süre yeni birime çevrilir (90 dk → 1,5 saat). */
  const birimDegisti = (yeni: SureBirimi) => {
    const sure = form.getFieldValue("sure") as number | undefined;
    if (sure && yeni !== "GUN" && sureBirimi !== "GUN" && yeni !== sureBirimi) {
      form.setFieldValue("sure", yeni === "DK" ? Math.round(sure * 60) : Math.max(sure / 60, SURE_SINIRI.SAAT.min));
    } else if (yeni !== "GUN" && sureBirimi === "GUN") {
      form.setFieldValue("sure", yeni === "DK" ? 60 : 1);
    }
  };
  const gecmisTarih = !!secilenTarih && secilenTarih.isBefore(dayjs(), "day");
  const nedenGerekli = mod === "yeniden" || (mod === "tekli" && !!mevcut);
  const lokasyonOnerisi = (oneri.data?.alanlar ?? []).filter((a) => a.alan in ALAN_ADLARI);

  const pencereBasligi =
    baslik ??
    (mod === "toplu"
      ? `Toplu Plan ve ${TAYIN.tayin} (${isIdler.length} iş)`
      : mod === "yeniden"
        ? `Seçilenleri Taşı (${isIdler.length} iş)`
        : mevcut
          ? `Planı ve ${TAYIN.tayin}i Düzenle`
          : TAYIN.planlaVeTayinEt);

  return (
    <>
      <Modal
        open={acik}
        title={pencereBasligi}
        onCancel={onKapat}
        onOk={() => void gonder()}
        okText="Kaydet"
        cancelText="Vazgeç"
        confirmLoading={kaydet.isPending}
        footer={(_, { OkBtn, CancelBtn }) => (
          <>
            {tekIs != null && (
              <Button
                style={{ float: "left" }}
                onClick={() => {
                  const v = form.getFieldsValue();
                  const sefler = v.sef_sahada ? (v.sef_idler ?? []) : [];
                  setGorev({
                    personel: [...new Set([...sefler, ...(v.teknisyen_idler ?? [])])],
                    gidis: v.plan_tarihi ? v.plan_tarihi.format("YYYY-MM-DD") : null,
                  });
                }}
              >
                Görevlendirme ve harcırah
              </Button>
            )}
            <CancelBtn />
            <OkBtn />
          </>
        )}
        width={720}
        style={{ maxWidth: "calc(100vw - 16px)" }}
        destroyOnHidden
      >
        {lokasyonOnerisi.length > 0 && (
          <Descriptions
            size="small"
            column={{ xs: 1, sm: 2 }}
            style={{ marginBottom: 12 }}
            items={lokasyonOnerisi.map((a) => ({
              key: a.alan,
              label: ALAN_ADLARI[a.alan],
              children:
                a.alan === "irtibat_telefon" ? (
                  <a href={`tel:${a.deger}`}>{a.deger}</a>
                ) : (
                  String(a.deger)
                ),
            }))}
          />
        )}
        <Form form={form} layout="vertical" requiredMark="optional">
          <Form.Item name="sure_birimi" label="Planlama birimi" required>
            <Segmented options={BIRIM_SECENEKLERI} onChange={(v) => birimDegisti(v as SureBirimi)} />
          </Form.Item>
          <Row gutter={12}>
            <Col xs={24} sm={8}>
              <Form.Item
                name="plan_tarihi"
                label={sureBirimi === "GUN" ? "Başlangıç tarihi" : "Plan tarihi"}
                rules={[{ required: true, message: "Tarih seçin" }]}
                extra={gecmisTarih ? "Geçmiş tarih: kayıtta kısa gerekçe sorulur." : undefined}
              >
                <DatePicker format="DD.MM.YYYY" style={{ width: "100%" }} onChange={baslangicDegisti} />
              </Form.Item>
            </Col>
            {sureBirimi === "GUN" ? (
              <>
                <Col xs={14} sm={8}>
                  <Form.Item
                    name="bitis_tarihi"
                    label="Bitiş tarihi"
                    dependencies={["plan_tarihi"]}
                    rules={[
                      { required: true, message: "Tarih seçin" },
                      ({ getFieldValue }) => ({
                        validator: (_, v: Dayjs | null) => {
                          const ilk = getFieldValue("plan_tarihi") as Dayjs | null;
                          if (!v || !ilk) return Promise.resolve();
                          const gun = v.startOf("day").diff(ilk.startOf("day"), "day") + 1;
                          if (gun < 1) return Promise.reject(new Error("Bitiş, başlangıçtan önce olamaz"));
                          return gun > GUN_UST
                            ? Promise.reject(new Error(`En çok ${GUN_UST} gün`))
                            : Promise.resolve();
                        },
                      }),
                    ]}
                  >
                    <DatePicker
                      format="DD.MM.YYYY"
                      style={{ width: "100%" }}
                      disabledDate={(d) => !!secilenTarih && d.isBefore(secilenTarih, "day")}
                    />
                  </Form.Item>
                </Col>
                <Col xs={10} sm={8}>
                  {/* Bitiş tarihiyle aynı bilgi; hangisi kolaysa ondan girilir. */}
                  <Form.Item label="Gün sayısı" required>
                    <InputNumber
                      aria-label="Gün sayısı"
                      min={1}
                      max={GUN_UST}
                      precision={0}
                      value={gunSayisi}
                      disabled={!secilenTarih}
                      onChange={(g) => {
                        if (g && secilenTarih) form.setFieldValue("bitis_tarihi", secilenTarih.add(g - 1, "day"));
                      }}
                      style={{ width: "100%" }}
                    />
                  </Form.Item>
                </Col>
              </>
            ) : (
              <>
                <Col xs={12} sm={8}>
                  <Form.Item name="baslangic_saati" label="Saat (boş = belirsiz)">
                    <TimePicker format="HH:mm" minuteStep={5} style={{ width: "100%" }} />
                  </Form.Item>
                </Col>
                <Col xs={12} sm={8}>
                  <Form.Item
                    name="sure"
                    label={SURE_SINIRI[sureBirimi].etiket}
                    rules={[
                      {
                        required: true,
                        type: "number",
                        min: SURE_SINIRI[sureBirimi].min,
                        max: SURE_SINIRI[sureBirimi].max,
                      },
                    ]}
                  >
                    <InputNumber
                      min={SURE_SINIRI[sureBirimi].min}
                      max={SURE_SINIRI[sureBirimi].max}
                      step={SURE_SINIRI[sureBirimi].step}
                      decimalSeparator=","
                      style={{ width: "100%" }}
                    />
                  </Form.Item>
                </Col>
              </>
            )}
          </Row>
          <Row gutter={12}>
            <Col xs={24} sm={12}>
              <Form.Item name="sef_idler" label="Tayin edilecek şef">
                <Select
                  mode="multiple"
                  allowClear
                  options={sefSecenekleri}
                  loading={kisiler.isLoading}
                  optionFilterProp="label"
                  maxCount={5}
                />
              </Form.Item>
              <Form.Item name="sef_sahada" valuePropName="checked" style={{ marginTop: -12 }}>
                <Checkbox>Şef sahaya gidiyor (çakışma kontrolüne girer)</Checkbox>
              </Form.Item>
            </Col>
            <Col xs={24} sm={12}>
              <Form.Item
                name="teknisyen_idler"
                label="Tayin edilecek teknisyenler"
                dependencies={["sef_idler", "sef_sahada"]}
                rules={
                  mod === "toplu"
                    ? [
                        ({ getFieldValue }) => ({
                          validator: (_, v: number[] | undefined) =>
                            (v?.length ?? 0) > 0 ||
                            ((getFieldValue("sef_idler")?.length ?? 0) > 0 && !!getFieldValue("sef_sahada"))
                              ? Promise.resolve()
                              : Promise.reject(new Error(SAHADA_KIMSE_YOK)),
                        }),
                      ]
                    : []
                }
              >
                <Select
                  mode="multiple"
                  allowClear
                  options={teknisyenSecenekleri}
                  loading={kisiler.isLoading}
                  optionFilterProp="label"
                  maxCount={30}
                />
              </Form.Item>
              {sorumluAdaylari.length > 1 && (
                <Form.Item name="sorumlu_id" label="Sorumlu (teknisyen ya da şef)">
                  <Select
                    allowClear
                    placeholder="İlk teknisyen (yoksa sahaya giden şef)"
                    options={sorumluAdaylari.map((id) => ({
                      value: id,
                      label: secilenSefler.includes(id) ? `${kisiAdi(id)} (şef)` : kisiAdi(id),
                    }))}
                  />
                </Form.Item>
              )}
            </Col>
          </Row>
          <Row gutter={12}>
            <Col xs={24} sm={12}>
              <Form.Item name="arac_id" label="Servis aracı">
                <Select allowClear options={aracSecenekleri} loading={araclar.isLoading} />
              </Form.Item>
            </Col>
            <Col xs={24} sm={12}>
              <Form.Item name="saha_bolgesi" label="Saha bölgesi (bina/kat)">
                <Input maxLength={200} />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item name="saha_notu" label="Saha notu (ulaşım/otopark)">
            <Input maxLength={500} />
          </Form.Item>
          <Form.Item name="plan_notu" label="Plan notu">
            <Input.TextArea maxLength={1000} autoSize={{ minRows: 1, maxRows: 4 }} />
          </Form.Item>
          {nedenGerekli && (
            <Row gutter={12}>
              <Col xs={24} sm={10}>
                <Form.Item
                  name="degisim_nedeni"
                  label="Değişiklik nedeni"
                  tooltip="Tarih veya saat değişiyorsa zorunlu"
                >
                  <Select allowClear options={nedenSecenekleri} />
                </Form.Item>
              </Col>
              <Col xs={24} sm={14}>
                <Form.Item
                  name="degisim_notu"
                  label="Açıklama"
                  dependencies={["degisim_nedeni"]}
                  rules={[
                    ({ getFieldValue }) => ({
                      validator: (_, v: string | undefined) =>
                        getFieldValue("degisim_nedeni") === "DIGER" && !v?.trim()
                          ? Promise.reject(new Error("'Diğer' nedeninde açıklama zorunlu"))
                          : Promise.resolve(),
                    }),
                  ]}
                >
                  <Input maxLength={500} />
                </Form.Item>
              </Col>
            </Row>
          )}
        </Form>
      </Modal>

      <Modal
        open={cakismalar !== null}
        title="Plan çakışıyor"
        onCancel={() => setCakismalar(null)}
        okText="Gerekçeyle Kaydet"
        cancelText="Vazgeç"
        okButtonProps={{ disabled: gerekce.trim().length < GEREKCE_ALT, loading: kaydet.isPending }}
        onOk={() => bekleyen && kaydet.mutate({ ...bekleyen, cakisma_gerekcesi: gerekce.trim() })}
        style={{ maxWidth: "calc(100vw - 16px)" }}
      >
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message="Seçilen kişi veya araç bu zamanda başka bir işte (ya da müsait değil)."
        />
        <List
          size="small"
          dataSource={cakismalar ?? []}
          renderItem={(c) => (
            <List.Item>
              <span>
                <Tag>{CAKISMA_TURLERI[c.tur] ?? c.tur}</Tag>
                {c.user_id ? kisiAdi(c.user_id) : null} {c.saat_araligi}{" "}
                {c.maskeli ? (
                  <Typography.Text type="secondary">({c.birim} birimi işi)</Typography.Text>
                ) : (
                  c.so_no
                )}
              </span>
            </List.Item>
          )}
        />
        <Input.TextArea
          value={gerekce}
          onChange={(e) => setGerekce(e.target.value)}
          placeholder="Çakışmaya rağmen kaydetme gerekçesi (en az 10 karakter)"
          maxLength={500}
          autoSize={{ minRows: 2, maxRows: 4 }}
        />
      </Modal>

      <Modal
        open={gecmisMesaji !== null}
        title="Geçmiş tarihe plan"
        onCancel={() => setGecmisMesaji(null)}
        okText="Gerekçeyle Kaydet"
        cancelText="Vazgeç"
        okButtonProps={{ disabled: gecmisGerekce.trim().length < GEREKCE_ALT, loading: kaydet.isPending }}
        onOk={() =>
          bekleyen && kaydet.mutate({ ...bekleyen, gecmis_tarih_gerekcesi: gecmisGerekce.trim() })
        }
        style={{ maxWidth: "calc(100vw - 16px)" }}
      >
        <Alert type="warning" showIcon style={{ marginBottom: 12 }} message={gecmisMesaji} />
        <Input.TextArea
          value={gecmisGerekce}
          onChange={(e) => setGecmisGerekce(e.target.value)}
          placeholder={`Neden geçmiş tarihe planlanıyor? (en az ${GEREKCE_ALT} karakter; denetim izine yazılır)`}
          maxLength={500}
          autoSize={{ minRows: 2, maxRows: 4 }}
        />
      </Modal>
      {tekIs != null && (
        <GorevlendirmePenceresi
          acik={gorev !== null}
          isId={tekIs}
          birim={birim}
          varsayilanPersonel={gorev?.personel}
          varsayilanGidis={gorev?.gidis}
          onKapat={() => setGorev(null)}
        />
      )}
    </>
  );
}
