/** Parametreler › WhatsApp: Meta'ya açılacak şablonlar ve bağlantı denemesi. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { App, Button, Card, Collapse, Typography } from "antd";

import type { ApiError } from "../api/client";
import { mesaiBildirimApi } from "../api/mesaiBildirim";

export default function WhatsappBaglantisi() {
  const { message } = App.useApp();
  const sablonlar = useQuery({ queryKey: ["whatsapp-sablonlar"], queryFn: mesaiBildirimApi.sablonlar });
  const deneme = useMutation({
    mutationFn: mesaiBildirimApi.deneme,
    onSuccess: (c) => void message.success(c.mesaj),
    onError: (e: ApiError) => void message.error(e.message),
  });
  return (
    <Card
      title="WhatsApp şablonları"
      extra={
        <Button onClick={() => deneme.mutate()} loading={deneme.isPending}>
          Kendime deneme mesajı gönder
        </Button>
      }
    >
      <Typography.Paragraph type="secondary">
        Bu şablonları Meta WhatsApp Yöneticisi'nde aynı adla, Türkçe dilinde ve aynı metinle açıp onaylatın. Onaylanmayan şablonun mesajı gitmez.
      </Typography.Paragraph>
      <Collapse
        size="small"
        items={(sablonlar.data ?? []).map((s) => ({
          key: s.ad,
          label: s.baslik,
          children: (
            <>
              <Typography.Paragraph copyable className="mono">
                {s.ad}
              </Typography.Paragraph>
              <Typography.Paragraph copyable style={{ marginBottom: 0 }}>
                {s.metin}
              </Typography.Paragraph>
            </>
          ),
        }))}
      />
    </Card>
  );
}
