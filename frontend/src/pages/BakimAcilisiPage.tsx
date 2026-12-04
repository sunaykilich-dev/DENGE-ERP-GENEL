/**
 * Bakım Açılışı — Güvenlik Sistemleri (2026-12-03 sahip kararı).
 *
 * Ayrı ekran: cari seçilir, sonra cihaz türü + marka/model + adet girilir;
 * o cari altında HER CİHAZ İÇİN AYRI Bakım iş emri açılır (her birinin kendi
 * formunda iş emri numarası yazar). X-Ray ve kapı dedektörü Servis Bakım Formu alır, diğer
 * türler formsuzdur (cihaz notu). Seri kapanışta: X-Ray'de zorunlu, diğerlerinde
 * değil. Açarken takım liderine ya da personele tayin edilebilir.
 */
import { DeleteOutlined, PlusOutlined, ToolOutlined } from "@ant-design/icons";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Alert, App, AutoComplete, Button, Card, Col, Form, Input, InputNumber, Row, Select, Space, Typography } from "antd";
import dayjs from "dayjs";
import { useNavigate } from "react-router-dom";

import { teknikServisApi } from "../api/teknikServis";
import MusteriLokasyonSecici, { type MusteriLokasyonSecimi } from "../components/MusteriLokasyonSecici";

const AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
const AZAMI = 200;

interface Grup {
  cihaz_turu?: string;
  marka?: string;
  model?: string;
  adet?: number;
  notlar?: (string | undefined)[];
}

interface Degerler {
  musteri: MusteriLokasyonSecimi;
  konu: string;
  aciklama?: string;
  gruplar: Grup[];
  tayin?: number[];
}

export default function BakimAcilisiPage() {
  const { message } = App.useApp();
  const navigate = useNavigate();
  const [form] = Form.useForm<Degerler>();
  const gruplar: Grup[] | undefined = Form.useWatch("gruplar", form);
  const katalog = useQuery({ queryKey: ["toplu-bakim-katalog"], queryFn: teknikServisApi.topluBakimKatalogu });
  const adaylar = useQuery({
    queryKey: ["toplu-bakim-adaylari", "GUVENLIK"],
    queryFn: () => teknikServisApi.topluBakimAdaylari("GUVENLIK"),
  });
  const turler = katalog.data?.turler ?? [];
  const toplam = (gruplar ?? []).reduce((t, g) => t + Math.min(g?.adet ?? 0, AZAMI), 0);

  const ac = useMutation({
    mutationFn: (v: Degerler) => {
      const secilen = v.tayin ?? [];
      const kisiler = adaylar.data ?? [];
      const ilkTeknisyen = secilen.find((id) => kisiler.find((k) => k.id === id)?.saha_rolu !== "SEF");
      return teknikServisApi.topluBakim({
        birim: "GUVENLIK",
        tur: "PLANSIZ_BAKIM",
        talep_kanali: "DIGER",
        customer_id: v.musteri.musteriId as number,
        address_id: v.musteri.lokasyonId ?? null,
        konu: v.konu.trim(),
        aciklama: v.aciklama?.trim() || null,
        gruplar: v.gruplar.map((g) => {
          const adet = Math.min(g.adet ?? 0, AZAMI);
          return {
            cihaz_turu: g.cihaz_turu,
            marka: (g.marka ?? "").trim(),
            model: (g.model ?? "").trim(),
            adet,
            notlar: Array.from({ length: adet }, (_, i) => g.notlar?.[i]?.trim() || null),
          };
        }),
        atamalar: secilen.map((id) => ({
          user_id: id,
          rol: kisiler.find((k) => k.id === id)?.saha_rolu === "SEF" ? "SEF" : "TEKNISYEN",
          is_lead: id === ilkTeknisyen,
        })),
      });
    },
    onSuccess: (r, v) => {
      message.success(`${r.adet} bakım iş emri açıldı${(v.tayin ?? []).length ? " ve tayin edildi" : ""}`);
      navigate(`/servis-isleri?birim=GUVENLIK&tur=PLANSIZ_BAKIM&siralama=yeni&q=${encodeURIComponent(v.konu.trim())}`);
    },
    onError: (e: Error) => void message.error(e.message),
  });

  const bugun = dayjs();
  return (
    <Card
      title={
        <Space>
          <ToolOutlined />
          Bakım Açılışı — Güvenlik Sistemleri
        </Space>
      }
      style={{ maxWidth: 980, margin: "0 auto" }}
    >
      <Form<Degerler>
        form={form}
        layout="vertical"
        initialValues={{
          konu: `${AYLAR[bugun.month()]} ${bugun.year()} periyodik bakım`,
          gruplar: [{ adet: 1 }],
        }}
        onFinish={(v) => ac.mutate(v)}
      >
        <Form.Item
          name="musteri"
          label="Cari"
          rules={[{ validator: (_, v?: MusteriLokasyonSecimi) => (v?.musteriId ? Promise.resolve() : Promise.reject(new Error("Cari seçin"))) }]}
        >
          <MusteriLokasyonSecici />
        </Form.Item>
        <Row gutter={12}>
          <Col xs={24} md={12}>
            <Form.Item name="konu" label="Konu" rules={[{ required: true, whitespace: true, max: 160 }]}>
              <Input maxLength={160} />
            </Form.Item>
          </Col>
          <Col xs={24} md={12}>
            <Form.Item name="aciklama" label="Açıklama">
              <Input maxLength={4000} placeholder="İsteğe bağlı (ör. ilk 10 gün içinde, cezai şart var)" />
            </Form.Item>
          </Col>
        </Row>

        <Typography.Title level={5} style={{ marginTop: 0 }}>
          Cihazlar
        </Typography.Title>
        <Form.List name="gruplar">
          {(alanlar, { add, remove }) => (
            <Space orientation="vertical" style={{ width: "100%" }} size={8}>
              {alanlar.map((a) => {
                const g = gruplar?.[a.name];
                const modeller = (katalog.data?.modeller ?? []).filter((m) => !g?.cihaz_turu || m.tur === g.cihaz_turu);
                const markalar = [...new Set(modeller.map((m) => m.marka))];
                const adet = Math.min(g?.adet ?? 0, AZAMI);
                const tur = turler.find((t) => t.kod === g?.cihaz_turu);
                return (
                  <Card
                    key={a.key}
                    size="small"
                    title={[tur?.ad, g?.marka, g?.model].filter(Boolean).join(" · ") || "Cihaz grubu"}
                    extra={
                      alanlar.length > 1 && <Button size="small" type="text" danger icon={<DeleteOutlined />} onClick={() => remove(a.name)} />
                    }
                  >
                    <Row gutter={12}>
                      <Col xs={24} sm={6}>
                        <Form.Item name={[a.name, "cihaz_turu"]} label="Cihaz türü" rules={[{ required: true, message: "Tür seçin" }]}>
                          <Select
                            placeholder="Seçin"
                            options={turler.map((t) => ({ value: t.kod, label: t.ad }))}
                            onChange={() => {
                              form.setFieldValue(["gruplar", a.name, "marka"], undefined);
                              form.setFieldValue(["gruplar", a.name, "model"], undefined);
                            }}
                          />
                        </Form.Item>
                      </Col>
                      <Col xs={24} sm={6}>
                        <Form.Item name={[a.name, "marka"]} label="Marka" rules={[{ required: true, whitespace: true, message: "Marka girin" }]}>
                          <AutoComplete
                            options={markalar.map((m) => ({ value: m }))}
                            filterOption={(i, o) => (o?.value ?? "").toLocaleUpperCase("tr").includes(i.toLocaleUpperCase("tr"))}
                            placeholder="Seçin ya da yazın"
                          />
                        </Form.Item>
                      </Col>
                      <Col xs={24} sm={8}>
                        <Form.Item name={[a.name, "model"]} label="Model" rules={[{ required: true, whitespace: true, message: "Model girin" }]}>
                          <AutoComplete
                            options={modeller
                              .filter((m) => !g?.marka || m.marka === g.marka)
                              .map((m) => ({ value: m.model }))}
                            filterOption={(i, o) => (o?.value ?? "").toLocaleUpperCase("tr").includes(i.toLocaleUpperCase("tr"))}
                            placeholder="Seçin ya da yazın"
                          />
                        </Form.Item>
                      </Col>
                      <Col xs={24} sm={4}>
                        <Form.Item name={[a.name, "adet"]} label="Adet" rules={[{ required: true, message: "Adet" }]}>
                          <InputNumber min={1} max={AZAMI} precision={0} style={{ width: "100%" }} />
                        </Form.Item>
                      </Col>
                    </Row>
                    {tur && (
                      <Typography.Text type="secondary" style={{ display: "block", marginBottom: 6 }}>
                        {tur.formlu
                          ? `Her cihazda ${tur.kod === "XRAY" ? "X-Ray" : "kapı dedektörü"} Servis Bakım Formu doldurulur${tur.kod === "XRAY" ? "; seri numarası kapanışta zorunlu" : "; seri numarası zorunlu değil"}.`
                          : "Bu türde madde formu yok; cihaz başına not yazılır, seri zorunlu değil."}
                      </Typography.Text>
                    )}
                    {adet > 0 &&
                      Array.from({ length: adet }, (_, i) => (
                        <Row key={i} gutter={8} align="middle" style={{ marginBottom: 4 }}>
                          <Col xs={24} sm={6}>
                            <Typography.Text>Cihaz {i + 1} · ayrı iş emri</Typography.Text>
                          </Col>
                          <Col xs={24} sm={18}>
                            <Form.Item name={[a.name, "notlar", i]} style={{ marginBottom: 0 }}>
                              <Input maxLength={4000} placeholder="Cihaz notu (yer, kat, kapı vb. — isteğe bağlı)" />
                            </Form.Item>
                          </Col>
                        </Row>
                      ))}
                  </Card>
                );
              })}
              <Button type="dashed" icon={<PlusOutlined />} onClick={() => add({ adet: 1 })}>
                Cihaz grubu ekle
              </Button>
            </Space>
          )}
        </Form.List>

        <Form.Item
          name="tayin"
          label="Tayin"
          style={{ marginTop: 16 }}
          extra="Saha ve Operasyon Takım Liderine ya da doğrudan personele tayin edin; açılan bütün işlere uygulanır. Boş bırakılırsa işler tayin bekler."
        >
          <Select
            mode="multiple"
            allowClear
            showSearch
            optionFilterProp="label"
            loading={adaylar.isLoading}
            placeholder="Takım lideri ya da personel seçin"
            options={(adaylar.data ?? []).map((k) => ({
              value: k.id,
              label: `${k.ad}${k.takim_lideri ? " (Saha ve Operasyon Takım Lideri)" : ""}`,
            }))}
          />
        </Form.Item>

        {toplam > 0 && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            message={`${toplam} ayrı bakım iş emri açılacak. Ay sonuna 10 gün kala "Tarihi yaklaşan bakım" uyarısı çıkar.`}
          />
        )}
        <Space>
          <Button type="primary" htmlType="submit" loading={ac.isPending} disabled={!toplam}>
            {toplam ? `${toplam} bakım iş emri aç` : "Bakım iş emri aç"}
          </Button>
          <Button onClick={() => navigate("/servis-isleri?birim=GUVENLIK&tur=PLANSIZ_BAKIM")}>Vazgeç</Button>
        </Space>
      </Form>
    </Card>
  );
}
