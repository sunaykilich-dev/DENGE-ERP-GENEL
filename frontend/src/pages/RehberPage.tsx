/**
 * İnsan Kaynakları › Şirket Rehberi (İK ekleri 2026-12-16, karar R1).
 *
 * Herkes görür: çalışan personelin dahili numarası, iş cep ve e-postası;
 * üç şirket aynı listede. Kişisel cep rehberde yok. Telefonda numaraya
 * dokununca arar, e-postaya dokununca e-posta açılır.
 *
 * İK (`personel.yaz`): santral listesini Excel'den toplu yükler (önce
 * önizleme, sonra uygula). Tek kişinin numarası Personel kartından düzenlenir.
 */
import { MailOutlined, PhoneOutlined, UploadOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Card, Input, Modal, Select, Space, Table, Tag, Typography, Upload } from "antd";
import { useMemo, useState } from "react";

import type { ApiError } from "../api/client";
import { BIRIM_ETIKETLERI } from "../api/personel";
import { cepBicimi, rehberApi, type RehberAktarimSonucu, type RehberKisisi } from "../api/rehber";
import { useAuth } from "../auth/AuthContext";

const { Text } = Typography;

const sade = (s: string) => s.toLocaleLowerCase("tr").normalize("NFD").replace(/[̀-ͯ]/g, "");

function SantralYukleme({ acik, kapat }: { acik: boolean; kapat: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [dosya, setDosya] = useState<File | null>(null);
  const [onizleme, setOnizleme] = useState<RehberAktarimSonucu | null>(null);

  const sifirla = () => {
    setDosya(null);
    setOnizleme(null);
  };
  const onizle = useMutation({
    mutationFn: (f: File) => rehberApi.iceAktar(f, false),
    onSuccess: setOnizleme,
    onError: (e: ApiError) => void message.error(e.message),
  });
  const uygula = useMutation({
    mutationFn: () => rehberApi.iceAktar(dosya!, true),
    onSuccess: (s) => {
      message.success(`${s.guncellenecek.length} kişinin numarası güncellendi`);
      void qc.invalidateQueries({ queryKey: ["rehber"] });
      sifirla();
      kapat();
    },
    onError: (e: ApiError) => void message.error(e.message),
  });

  return (
    <Modal
      open={acik}
      title="Santral listesi yükle"
      width={720}
      onCancel={() => {
        sifirla();
        kapat();
      }}
      okText={onizleme ? `Uygula (${onizleme.guncellenecek.length} kişi)` : "Önizle"}
      okButtonProps={{
        disabled: !dosya || (onizleme !== null && onizleme.guncellenecek.length === 0),
        loading: onizle.isPending || uygula.isPending,
      }}
      onOk={() => (onizleme ? uygula.mutate() : dosya && onizle.mutate(dosya))}
    >
      <Space orientation="vertical" style={{ width: "100%" }}>
        <Text type="secondary">
          Excel'in ilk satırı başlık olmalı: <b>Sicil No</b> ya da <b>Ad Soyad</b>, ve <b>Dahili</b> ve/veya{" "}
          <b>İş Cep</b>. Boş hücre mevcut numarayı silmez.
        </Text>
        <Upload
          accept=".xlsx"
          maxCount={1}
          beforeUpload={(f) => {
            setDosya(f);
            setOnizleme(null);
            return false;
          }}
          onRemove={sifirla}
          fileList={dosya ? [{ uid: "1", name: dosya.name, status: "done" }] : []}
        >
          <Button icon={<UploadOutlined />}>Excel seç</Button>
        </Upload>
        {onizleme && (
          <>
            <Text>
              {onizleme.satir} satır okundu · <b>{onizleme.guncellenecek.length}</b> kişi güncellenecek ·{" "}
              {onizleme.degismeyen} değişmeyen
            </Text>
            {onizleme.eslesmeyen.length > 0 && (
              <Alert
                type="warning"
                showIcon
                message={`${onizleme.eslesmeyen.length} satır hiçbir çalışanla eşleşmedi`}
                description={onizleme.eslesmeyen.map((e) => `Satır ${e.excel_satiri}: ${e.kisi}`).join(" · ")}
              />
            )}
            {onizleme.hatali.length > 0 && (
              <Alert
                type="error"
                showIcon
                message={`${onizleme.hatali.length} satır atlanacak`}
                description={onizleme.hatali.map((e) => `Satır ${e.excel_satiri} (${e.kisi}): ${e.hata}`).join(" · ")}
              />
            )}
            {onizleme.mukerrer_dahili.length > 0 && (
              <Alert
                type="info"
                showIcon
                message="Aynı dahili birden fazla kişide (ortak hat değilse kontrol edin)"
                description={onizleme.mukerrer_dahili.map((m) => `${m.dahili_no}: ${m.kisiler.join(", ")}`).join(" · ")}
              />
            )}
            <Table
              size="small"
              rowKey="id"
              pagination={{ pageSize: 8, hideOnSinglePage: true }}
              dataSource={onizleme.guncellenecek}
              columns={[
                { title: "Kişi", dataIndex: "ad" },
                {
                  title: "Dahili",
                  render: (_, r) =>
                    "dahili_no" in r.yeni ? `${r.eski.dahili_no ?? "—"} → ${r.yeni.dahili_no}` : "",
                },
                {
                  title: "İş cep",
                  render: (_, r) =>
                    "is_cep" in r.yeni ? `${cepBicimi(r.eski.is_cep) || "—"} → ${cepBicimi(r.yeni.is_cep)}` : "",
                },
              ]}
            />
          </>
        )}
      </Space>
    </Modal>
  );
}

export default function RehberPage() {
  const { yetkili } = useAuth();
  const [arama, setArama] = useState("");
  const [sirket, setSirket] = useState<string | undefined>();
  const [birim, setBirim] = useState<string | undefined>();
  const [yukleme, setYukleme] = useState(false);
  const liste = useQuery({ queryKey: ["rehber"], queryFn: rehberApi.liste });

  const sirketler = useMemo(() => {
    const m = new Map<string, string>();
    for (const k of liste.data ?? []) for (const s of k.sirketler) m.set(s.kod, s.ad);
    return [...m].map(([value, label]) => ({ value, label }));
  }, [liste.data]);

  const suzulmus = useMemo(() => {
    const q = sade(arama.trim());
    const rakam = arama.replace(/\D/g, "");
    return (liste.data ?? []).filter((k) => {
      if (sirket && !k.sirketler.some((s) => s.kod === sirket)) return false;
      if (birim && !k.birimler.includes(birim)) return false;
      if (!q) return true;
      return (
        sade(k.ad).includes(q) ||
        sade(k.unvan ?? "").includes(q) ||
        sade(k.email ?? "").includes(q) ||
        (rakam.length >= 2 && ((k.dahili_no ?? "").includes(rakam) || (k.is_cep ?? "").includes(rakam)))
      );
    });
  }, [liste.data, arama, sirket, birim]);

  return (
    <Card
      title="Şirket Rehberi"
      extra={
        yetkili("personel.yaz") && (
          <Button icon={<UploadOutlined />} onClick={() => setYukleme(true)}>
            Santral listesi yükle
          </Button>
        )
      }
    >
      <Space wrap style={{ marginBottom: 12 }}>
        <Input.Search
          allowClear
          placeholder="Ad, unvan, numara ya da e-posta"
          style={{ width: 280 }}
          value={arama}
          onChange={(e) => setArama(e.target.value)}
        />
        <Select allowClear placeholder="Şirket" style={{ width: 200 }} options={sirketler} value={sirket} onChange={setSirket} />
        <Select
          allowClear
          placeholder="Birim"
          style={{ width: 180 }}
          options={Object.entries(BIRIM_ETIKETLERI).map(([value, label]) => ({ value, label }))}
          value={birim}
          onChange={setBirim}
        />
        <Text type="secondary">{suzulmus.length} kişi</Text>
      </Space>
      <Table<RehberKisisi>
        size="small"
        rowKey="id"
        loading={liste.isLoading}
        dataSource={suzulmus}
        pagination={{ pageSize: 50, hideOnSinglePage: true, showSizeChanger: false }}
        columns={[
          {
            title: "Ad soyad",
            dataIndex: "ad",
            render: (_, k) => (
              <Space orientation="vertical" size={0}>
                <Text strong>{k.ad}</Text>
                {k.unvan && <Text type="secondary">{k.unvan}</Text>}
              </Space>
            ),
          },
          {
            title: "Birim",
            responsive: ["md"],
            render: (_, k) => k.birimler.map((b) => <Tag key={b}>{BIRIM_ETIKETLERI[b] ?? b}</Tag>),
          },
          {
            title: "Şirket",
            responsive: ["lg"],
            render: (_, k) => k.sirketler.map((s) => s.ad).join(", "),
          },
          {
            title: "Dahili",
            dataIndex: "dahili_no",
            width: 90,
            render: (v: string | null) => (v ? <Text className="mono">{v}</Text> : <Text type="secondary">—</Text>),
          },
          {
            title: "İş cep",
            dataIndex: "is_cep",
            render: (v: string | null) =>
              v ? (
                <a href={`tel:${v}`} className="mono">
                  <PhoneOutlined /> {cepBicimi(v)}
                </a>
              ) : (
                <Text type="secondary">—</Text>
              ),
          },
          {
            title: "E-posta",
            dataIndex: "email",
            responsive: ["sm"],
            render: (v: string | null) =>
              v ? (
                <a href={`mailto:${v}`}>
                  <MailOutlined /> {v}
                </a>
              ) : (
                <Text type="secondary">—</Text>
              ),
          },
        ]}
      />
      <SantralYukleme acik={yukleme} kapat={() => setYukleme(false)} />
    </Card>
  );
}
