import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Card, InputNumber, Space, Typography } from "antd";
import { useEffect, useState } from "react";

import { api, type ApiError } from "../api/client";
import { TIP_ETIKETLERI } from "../api/servisEkipman";

/**
 * Atölye işçilik ücretleri (2026-12-11 K8).
 *
 * Toplu atölye teklifinde her cihazın işçilik kalemi bu tablodan dolar (TL,
 * KDV hariç). "Diğer" tabloda olmayan tiplerin ücretidir. Boş bırakılan tipte
 * kalem 0 gelir ve teklif fiyatı girilmeden onaya gönderilemez. Tablo genel
 * ayar ucuna (`atolye_iscilik_ucretleri`) TAM olarak yazılır.
 */
export default function AtolyeIscilikUcretleri() {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const ayarlar = useQuery({
    queryKey: ["ayarlar"],
    queryFn: () => api.get<Record<string, unknown>>("/api/ayarlar"),
  });
  const [tablo, setTablo] = useState<Record<string, number>>({});

  useEffect(() => {
    const deger = ayarlar.data?.atolye_iscilik_ucretleri;
    if (deger && typeof deger === "object") setTablo(deger as Record<string, number>);
  }, [ayarlar.data]);

  const kaydet = useMutation({
    mutationFn: () => api.patch("/api/ayarlar", { values: { atolye_iscilik_ucretleri: tablo } }),
    onSuccess: () => {
      message.success("İşçilik ücretleri kaydedildi");
      void qc.invalidateQueries({ queryKey: ["ayarlar"] });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });

  const tipler = Object.entries(TIP_ETIKETLERI).filter(([kod]) => kod !== "AKSESUAR");

  return (
    <Card title="Atölye işçilik ücretleri (TL, KDV hariç)" loading={ayarlar.isLoading}>
      <Typography.Paragraph type="secondary">
        Toplu atölye teklifinde her cihazın işçilik kalemi buradan dolar; parça fiyatı ürün kartındaki
        liste fiyatından gelir. Boş tipte işçilik 0 gelir, teklif fiyat girilmeden onaya gönderilemez.
      </Typography.Paragraph>
      <Space wrap align="end">
        {tipler.map(([kod, ad]) => (
          <Space key={kod} orientation="vertical" size={2}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {kod === "DIGER" ? "Diğer (listede olmayan)" : ad}
            </Typography.Text>
            <InputNumber
              min={0}
              max={10_000_000}
              step={100}
              style={{ width: 150 }}
              value={tablo[kod]}
              onChange={(x) =>
                setTablo((t) => {
                  const yeni = { ...t };
                  if (x == null) delete yeni[kod];
                  else yeni[kod] = Number(x);
                  return yeni;
                })
              }
            />
          </Space>
        ))}
        <Button type="primary" loading={kaydet.isPending} onClick={() => kaydet.mutate()}>
          Kaydet
        </Button>
      </Space>
    </Card>
  );
}
