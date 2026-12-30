/**
 * Kapıdaki ERP QR'ı telefonun kendi kamerasıyla okutulunca açılan sayfa
 * (`/pdks/okut?k=<kapı kodu>`, 19 Ara 2026). Oturum yoksa giriş ekranı aynı
 * adreste çıkar, girişten sonra buraya dönülür. Kayıt tek dokunuşla yapılır
 * (sayfa açılınca kendiliğinden değil: geçmişten yeniden açılırsa yanlışlıkla
 * çıkış yazılmasın). Yön sunucunun "sonraki yön"ünden gelir: günün ilk
 * okutması giriş, sonraki çıkış.
 */
import { CheckCircleFilled, LoginOutlined, LogoutOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Alert, Button, Card, Result, Space, Spin, Typography } from "antd";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import type { ApiError } from "../api/client";
import { aydinlatmaGerekli, pdksApi, type PdksKaydi, type Yon } from "../api/pdks";
import { Aydinlatma } from "../components/MesaiDugmesi";

export default function PdksOkutPage() {
  const [params] = useSearchParams();
  const kod = (params.get("k") ?? "").trim();
  const qc = useQueryClient();
  const [aydinlatma, setAydinlatma] = useState(false);
  const [bekleyen, setBekleyen] = useState<Yon | null>(null);
  const [sonuc, setSonuc] = useState<PdksKaydi | null>(null);

  const bugun = useQuery({ queryKey: ["pdks-bugun"], queryFn: pdksApi.bugun });
  const bas = useMutation({
    mutationFn: (yon: Yon) => pdksApi.basis(yon, kod),
    onSuccess: (k) => {
      setSonuc(k);
      void qc.invalidateQueries({ queryKey: ["pdks-bugun"] });
      void qc.invalidateQueries({ queryKey: ["pdks-ay"] });
    },
    onError: (e: ApiError, yon) => {
      if (aydinlatmaGerekli(e)) {
        setBekleyen(yon);
        setAydinlatma(true);
      }
    },
  });

  if (!kod) {
    return <Result status="warning" title="QR okunamadı" subTitle="Kapıdaki QR'ı telefonunuzun kamerasıyla yeniden okutun." />;
  }
  if (bugun.isLoading) return <Spin style={{ display: "block", margin: "64px auto" }} />;
  const b = bugun.data;
  if (b && !b.takip_edilir) {
    return <Result status="info" title="Giriş-çıkış takibiniz yok" subTitle="Hesabınız personel devam takibinde değil. İK ile görüşün." />;
  }

  if (sonuc) {
    const giris = sonuc.yon === "GIRIS";
    return (
      <Result
        icon={<CheckCircleFilled style={{ color: "#52c41a" }} />}
        title={`${sonuc.yon_adi} kaydedildi · ${sonuc.saat}`}
        subTitle={
          <>
            {sonuc.kapi && <div>{sonuc.kapi}</div>}
            {sonuc.yer_etiketi === "DIS" && <div>Konumunuz şirket dışında göründü; kayıt böyle işaretlendi.</div>}
            <div>{giris ? "İyi çalışmalar." : "İyi akşamlar."}</div>
          </>
        }
        extra={
          <Link to="/devam">
            <Button>Devam kayıtlarım</Button>
          </Link>
        }
      />
    );
  }

  const yon: Yon = b?.sonraki_yon ?? "GIRIS";
  const giris = yon === "GIRIS";
  const hata = bas.error && !aydinlatmaGerekli(bas.error as ApiError) ? (bas.error as ApiError).message : null;

  return (
    <div style={{ maxWidth: 420, margin: "24px auto", padding: "0 12px" }}>
      <Card>
        <Space orientation="vertical" size="large" style={{ width: "100%", textAlign: "center" }}>
          <Typography.Title level={4} style={{ margin: 0 }}>
            {giris ? "Mesaiye başlıyorsunuz" : "Mesaiyi bitiriyorsunuz"}
          </Typography.Title>
          <Button
            type="primary"
            size="large"
            block
            danger={!giris}
            icon={giris ? <LoginOutlined /> : <LogoutOutlined />}
            loading={bas.isPending}
            onClick={() => bas.mutate(yon)}
            style={{ height: 64, fontSize: 20 }}
          >
            {giris ? "Mesaiye başladım" : "Mesaiyi bitirdim"}
          </Button>
          {hata && <Alert type="error" showIcon title={hata} />}
          <Typography.Text type="secondary">
            Şirkette olduğunuz konumunuzdan anlaşılır; telefonunuzun konumu açık olmalı. Konum yalnız bu dokunuşta bir kez alınır.
          </Typography.Text>
        </Space>
      </Card>
      <Aydinlatma
        acik={aydinlatma}
        kapat={() => setAydinlatma(false)}
        okundu={() => {
          setAydinlatma(false);
          if (bekleyen) bas.mutate(bekleyen);
          setBekleyen(null);
        }}
      />
    </div>
  );
}
