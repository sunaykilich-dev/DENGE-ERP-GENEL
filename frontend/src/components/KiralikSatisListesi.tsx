/**
 * Kiralamada müşteriye satılan ürünler — Fatura Devri'nin üçüncü sekmesi (2026-12-09).
 *
 * İade al'da "Müşteriye satıldı (fatura edilecek)" seçilen ürünler burada
 * listelenir. Muhasebe faturayı kesince "Faturaya iletildi" olarak işaretler
 * (servis işlerinin fatura devriyle aynı anlam, Logo entegrasyonu değil).
 * Görme `tahsilat.gor`, işaret/geri alma `tahsilat.yaz`. İşaretli satışın
 * kiralamadaki aşaması geri alınamaz; önce burada işaret kaldırılır.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Input, Modal, Segmented, Space, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import dayjs from "dayjs";
import { useState } from "react";
import { Link } from "react-router-dom";

import { type KiralikSatis, kiralamaApi } from "../api/kiralama";
import { BIRIM_ETIKETLERI } from "../api/personel";
import { useAuth } from "../auth/AuthContext";

const zaman = (v: string | null | undefined) => (v ? dayjs(v).format("DD.MM.YYYY HH:mm") : "—");

export default function KiralikSatisListesi() {
  const { yetkili } = useAuth();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [durum, setDurum] = useState<"BEKLEYEN" | "ILETILEN">("BEKLEYEN");
  const [secili, setSecili] = useState<number[]>([]);
  const [geriAl, setGeriAl] = useState<KiralikSatis | null>(null);
  const [gerekce, setGerekce] = useState("");
  const [hata, setHata] = useState<string | null>(null);
  const yazabilir = yetkili("tahsilat.yaz");
  const kiralamaGorur = yetkili("kiralama.gor");

  const liste = useQuery({
    queryKey: ["kiralik-satislar", durum],
    queryFn: () => kiralamaApi.satislar(durum),
  });
  const yenile = () => qc.invalidateQueries({ queryKey: ["kiralik-satislar"] });

  const isaretle = useMutation({
    mutationFn: () => kiralamaApi.satisIsaretle(secili),
    onSuccess: (r) => {
      message.success(`${r.isaretlenen} satış faturaya iletildi olarak işaretlendi`);
      setSecili([]);
      setHata(null);
      yenile();
    },
    onError: (e) => setHata((e as Error).message),
  });
  const geriAlMut = useMutation({
    mutationFn: () => kiralamaApi.satisGeriAl(geriAl!.hareket_id, gerekce),
    onSuccess: () => {
      message.success("İşaret kaldırıldı");
      setGeriAl(null);
      setGerekce("");
      yenile();
    },
    onError: (e) => void message.error((e as Error).message),
  });

  const kolonlar: ColumnsType<KiralikSatis> = [
    { title: "Tarih", dataIndex: "tarih", render: zaman, width: 140 },
    {
      title: "Kiralama",
      dataIndex: "kiralama_no",
      className: "mono",
      width: 170,
      render: (v: string, r) =>
        kiralamaGorur ? <Link to={`/kiralamalar/${r.kiralama_id}`}>{v}</Link> : v,
    },
    { title: "Birim", dataIndex: "birim", render: (v: string) => BIRIM_ETIKETLERI[v] ?? v },
    { title: "Müşteri", dataIndex: "musteri" },
    {
      title: "Ürün",
      render: (_, r) => (
        <Space orientation="vertical" size={0}>
          <span className="mono">{r.urun_kodu}</span>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {r.urun_adi}
          </Typography.Text>
        </Space>
      ),
    },
    { title: "Seri", dataIndex: "seri", render: (v: string | null) => (v ? <span className="mono">{v}</span> : "—") },
    { title: "Adet", dataIndex: "adet", align: "right", width: 70 },
    { title: "Not", dataIndex: "note", render: (v: string | null) => v ?? "—" },
    ...(durum === "ILETILEN"
      ? ([
          { title: "İletildi", dataIndex: "iletildi_at", render: zaman, width: 140 },
          { title: "İleten", dataIndex: "iletildi_by", render: (v: string | null) => v ?? "—" },
          ...(yazabilir
            ? [
                {
                  title: "",
                  key: "eylem",
                  render: (_: unknown, r: KiralikSatis) => (
                    <Button size="small" onClick={() => setGeriAl(r)}>
                      Geri al
                    </Button>
                  ),
                },
              ]
            : []),
        ] as ColumnsType<KiralikSatis>)
      : []),
  ];

  return (
    <Space orientation="vertical" size={12} style={{ width: "100%" }}>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
        Kiralamadan dönmeyip müşteriye satılan ürünler (İade al → "Müşteriye satıldı").
        Faturayı kestikten sonra "Faturaya iletildi" olarak işaretleyin.
      </Typography.Paragraph>
      <Space wrap>
        <Segmented
          value={durum}
          onChange={(v) => {
            setDurum(v as "BEKLEYEN" | "ILETILEN");
            setSecili([]);
          }}
          options={[
            { value: "BEKLEYEN", label: "Bekleyenler" },
            { value: "ILETILEN", label: "İletilenler" },
          ]}
        />
        {durum === "BEKLEYEN" && yazabilir && (
          <Button
            type="primary"
            disabled={!secili.length}
            loading={isaretle.isPending}
            onClick={() => isaretle.mutate()}
          >
            Faturaya iletildi olarak işaretle ({secili.length})
          </Button>
        )}
      </Space>
      {hata && <Alert type="error" showIcon closable message={hata} onClose={() => setHata(null)} />}
      {liste.isError && <Alert type="error" message={(liste.error as Error).message} />}
      <Table<KiralikSatis>
        rowKey="hareket_id"
        size="small"
        loading={liste.isLoading}
        dataSource={liste.data}
        scroll={{ x: 1000 }}
        locale={{
          emptyText:
            durum === "BEKLEYEN" ? "Faturalanacak kiralık ürün satışı yok" : "İletilmiş satış yok",
        }}
        rowSelection={
          durum === "BEKLEYEN" && yazabilir
            ? { selectedRowKeys: secili, onChange: (k) => setSecili(k as number[]) }
            : undefined
        }
        pagination={{ pageSize: 50, showTotal: (t) => `${t} satış` }}
        columns={kolonlar}
      />
      <Modal
        open={geriAl !== null}
        title={`İşareti kaldır: ${geriAl?.kiralama_no ?? ""} · ${geriAl?.urun_kodu ?? ""}`}
        okText="İşareti kaldır"
        cancelText="Vazgeç"
        okButtonProps={{ disabled: gerekce.trim().length < 5, danger: true }}
        confirmLoading={geriAlMut.isPending}
        onOk={() => geriAlMut.mutate()}
        onCancel={() => setGeriAl(null)}
      >
        <Input.TextArea
          rows={3}
          maxLength={300}
          placeholder="Gerekçe (en az 5 karakter)"
          value={gerekce}
          onChange={(e) => setGerekce(e.target.value)}
        />
      </Modal>
    </Space>
  );
}
