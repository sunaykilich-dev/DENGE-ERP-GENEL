/**
 * Üst çubukta "Mesai" düğmesi (PDKS aşama 1, K2): her sayfadan giriş/çıkış.
 * Ofiste kapıdaki QR telefon kamerasıyla okutulur; sahada düğmeye basılır.
 * İlk kayıttan önce aydınlatma metni bir kez okunur.
 */
import { ClockCircleOutlined, LoginOutlined, LogoutOutlined, QrcodeOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, App, Badge, Button, Drawer, List, Modal, Space, Tag, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";

import type { ApiError } from "../api/client";
import { DURUM_RENGI, aydinlatmaGerekli, pdksApi, type Yon } from "../api/pdks";
import KameraOkuyucu from "./barkod/KameraOkuyucu";

const { Text, Paragraph } = Typography;

export function Aydinlatma({ acik, kapat, okundu }: { acik: boolean; kapat: () => void; okundu: () => void }) {
  const metin = useQuery({ queryKey: ["pdks-aydinlatma"], queryFn: pdksApi.aydinlatma, enabled: acik });
  const oku = useMutation({ mutationFn: pdksApi.aydinlatmaOkudum, onSuccess: okundu });
  return (
    <Modal
      open={acik}
      title="Giriş-çıkış kaydı hakkında"
      okText="Okudum"
      cancelText="Vazgeç"
      onCancel={kapat}
      confirmLoading={oku.isPending}
      onOk={() => oku.mutate()}
    >
      <Paragraph>{metin.data?.metin ?? "…"}</Paragraph>
    </Modal>
  );
}

export default function MesaiDugmesi() {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [acik, setAcik] = useState(false);
  const [kamera, setKamera] = useState(false);
  const [aydinlatma, setAydinlatma] = useState(false);
  const [bekleyen, setBekleyen] = useState<{ yon: Yon; qr?: string } | null>(null);

  const bugun = useQuery({ queryKey: ["pdks-bugun"], queryFn: pdksApi.bugun, refetchInterval: 5 * 60_000 });
  const bas = useMutation({
    mutationFn: (v: { yon: Yon; qr?: string }) => pdksApi.basis(v.yon, v.qr),
    onSuccess: (k) => {
      message.success(`${k.yon_adi} kaydedildi · ${k.saat}${k.kapi ? ` · ${k.kapi}` : ""}`);
      void qc.invalidateQueries({ queryKey: ["pdks-bugun"] });
      void qc.invalidateQueries({ queryKey: ["pdks-ay"] });
    },
    onError: (e: ApiError, v) => {
      if (aydinlatmaGerekli(e)) {
        setBekleyen(v);
        setAydinlatma(true);
      } else {
        void message.error(e.message);
      }
    },
  });

  const b = bugun.data;
  if (!b?.takip_edilir) return null;
  const yon = b.sonraki_yon;
  const icerde = yon === "CIKIS";

  return (
    <>
      <button
        type="button"
        className="dk-ust-dugme"
        aria-label={icerde ? "Mesai: içeridesiniz" : "Mesai"}
        title="Mesai giriş-çıkış"
        onClick={() => setAcik(true)}
      >
        <Badge dot={icerde} color="#52c41a" offset={[-2, 2]}>
          <ClockCircleOutlined style={{ color: "#e6edf5", fontSize: 18 }} />
        </Badge>
      </button>
      <Drawer
        open={acik}
        onClose={() => setAcik(false)}
        title="Mesai"
        placement="right"
        size={Math.min(380, window.innerWidth)}
      >
        <Space orientation="vertical" size="large" style={{ width: "100%" }}>
          <Space orientation="vertical" style={{ width: "100%" }}>
            <Button
              type="primary"
              size="large"
              block
              icon={<QrcodeOutlined />}
              loading={bas.isPending && !!bas.variables?.qr}
              onClick={() => setKamera(true)}
            >
              Kapı QR'ını okut ({icerde ? "çıkış" : "giriş"})
            </Button>
            <Button
              size="large"
              block
              icon={icerde ? <LogoutOutlined /> : <LoginOutlined />}
              loading={bas.isPending && !bas.variables?.qr}
              onClick={() => bas.mutate({ yon })}
            >
              {icerde ? "Mesaiyi bitirdim" : "Mesaiye başladım"}
            </Button>
            <Text type="secondary" style={{ fontSize: 12 }}>
              Ofisteyseniz kapıdaki QR'ı okutun (konumunuz açık olmalı); sahadaysanız düğmeye basın. Konum yalnız bu anda alınır.
            </Text>
          </Space>

          <div>
            <Space style={{ marginBottom: 8 }}>
              <Text strong>Bugün</Text>
              <Tag color={DURUM_RENGI[b.ozet.durum]}>{b.ozet.durum_adi}</Tag>
              {b.ozet.gec_dk > 0 && <Text type="warning">{b.ozet.gec_dk} dk geç</Text>}
            </Space>
            {b.kayitlar.length === 0 ? (
              <Alert type="info" showIcon title="Bugün henüz kayıt yok." />
            ) : (
              <List
                size="small"
                bordered
                dataSource={b.kayitlar}
                renderItem={(k) => (
                  <List.Item>
                    <Space>
                      <Text strong className="mono">
                        {k.saat}
                      </Text>
                      {k.yon_adi}
                      <Text type="secondary">{k.kapi ?? k.kaynak_adi}</Text>
                      {k.yer_etiketi === "DIS" && <Tag color="gold">Şirket dışı</Tag>}
                    </Space>
                  </List.Item>
                )}
              />
            )}
          </div>
          <Link to="/devam" onClick={() => setAcik(false)}>
            Devam takibim (aylık)
          </Link>
        </Space>
      </Drawer>
      <KameraOkuyucu
        acik={kamera}
        baslik="Kapıdaki PDKS QR'ını kameraya gösterin"
        onKapat={() => setKamera(false)}
        onOkundu={(metin) => {
          setKamera(false);
          bas.mutate({ yon, qr: metin });
        }}
      />
      <Aydinlatma
        acik={aydinlatma}
        kapat={() => {
          setAydinlatma(false);
          setBekleyen(null);
        }}
        okundu={() => {
          setAydinlatma(false);
          void qc.invalidateQueries({ queryKey: ["pdks-bugun"] });
          if (bekleyen) bas.mutate(bekleyen);
          setBekleyen(null);
        }}
      />
    </>
  );
}
