/**
 * Cihazın Servis Bakım Formu (Güvenlik; Denge PR.07-FR.08, 2026-12-03).
 *
 * Maddeler kâğıt formdakiyle aynı (sunucu `servis_bakim_formu`). "Tümünü uygun
 * işaretle" bütün maddeleri tek tıkla doldurur; "aynı modeldeki diğer
 * cihazlara da uygula" 20 cihazı tek seferde doldurur (seri her cihazda ayrı).
 */
import { App, Button, Checkbox, Input, Modal, Radio, Select, Space, Typography } from "antd";
import { useMemo, useState } from "react";

import { type BakimFormuSozlugu, type IsSerisi, teknikServisApi } from "../api/teknikServis";

type Cevaplar = Record<string, { sonuc?: string; deger?: string }>;

export default function BakimFormuPenceresi({
  isId,
  cihaz,
  sozluk,
  ayniModelSayisi,
  onKapat,
  onBitti,
}: {
  isId: number;
  cihaz: IsSerisi;
  sozluk: BakimFormuSozlugu;
  /** Aynı marka/modeldeki DİĞER cihaz sayısı. */
  ayniModelSayisi: number;
  onKapat: () => void;
  onBitti: () => void;
}) {
  const { message } = App.useApp();
  const [sablon, setSablon] = useState(cihaz.bakim_formu?.sablon ?? "KAPI_DEDEKTORU");
  const [cevaplar, setCevaplar] = useState<Cevaplar>(() => ({ ...cihaz.bakim_formu?.maddeler }));
  const [not, setNot] = useState(cihaz.bakim_formu?.not ?? "");
  const [seri, setSeri] = useState(cihaz.seri_no ?? "");
  const [ayniModele, setAyniModele] = useState(false);
  const [bekliyor, setBekliyor] = useState(false);
  const maddeler = useMemo(() => sozluk.sablonlar.find((s) => s.kod === sablon)?.maddeler ?? [], [sozluk, sablon]);
  const eksik = maddeler.filter(
    (m) => !cevaplar[m.kod]?.sonuc || (m.olcum && cevaplar[m.kod]?.sonuc === "UYGUN" && !cevaplar[m.kod]?.deger?.trim()),
  ).length;

  const yaz = (kod: string, p: { sonuc?: string; deger?: string }) =>
    setCevaplar((c) => ({ ...c, [kod]: { ...c[kod], ...p } }));
  const tumunuUygun = () =>
    setCevaplar((c) => Object.fromEntries(maddeler.map((m) => [m.kod, { ...c[m.kod], sonuc: "UYGUN" }])));

  const kaydet = async () => {
    setBekliyor(true);
    try {
      const temiz = Object.fromEntries(
        Object.entries(cevaplar)
          .filter(([k, v]) => v?.sonuc && maddeler.some((m) => m.kod === k))
          .map(([k, v]) => [k, { sonuc: v.sonuc!, ...(v.deger?.trim() ? { deger: v.deger.trim() } : {}) }]),
      );
      const r = await teknikServisApi.bakimFormuKaydet(isId, cihaz.id, {
        sablon,
        maddeler: temiz,
        not: not.trim() || undefined,
        seri_no: seri.trim() && seri.trim() !== (cihaz.seri_no ?? "") ? seri.trim() : undefined,
        ayni_modele: ayniModele,
      });
      message.success(
        `${r.yazilan.length} cihazın bakım formu kaydedildi${r.tamam ? "" : " (eksik madde var)"}`,
      );
      onBitti();
    } catch (e) {
      message.error((e as Error).message);
    } finally {
      setBekliyor(false);
    }
  };

  return (
    <Modal
      open
      title={`Servis Bakım Formu — ${[cihaz.marka, cihaz.model].filter(Boolean).join(" ") || "cihaz"}`}
      onCancel={onKapat}
      onOk={() => void kaydet()}
      okText="Kaydet"
      cancelText="Vazgeç"
      confirmLoading={bekliyor}
      destroyOnHidden
      width={760}
    >
      <Space orientation="vertical" style={{ width: "100%" }} size={10}>
        <Space wrap>
          <Select
            style={{ width: 240 }}
            value={sablon}
            onChange={setSablon}
            options={sozluk.sablonlar.map((s) => ({ value: s.kod, label: s.ad }))}
          />
          <Input
            style={{ width: 260 }}
            maxLength={200}
            placeholder="Seri numarası (barkod okutulabilir)"
            value={seri}
            onChange={(e) => setSeri(e.target.value)}
          />
          <Button type="primary" ghost onClick={tumunuUygun}>
            Tümünü uygun işaretle
          </Button>
          <Typography.Text type={eksik ? "warning" : "success"}>
            {eksik ? `${eksik} madde boş` : "Bütün maddeler dolu"}
          </Typography.Text>
        </Space>
        <div style={{ maxHeight: 420, overflowY: "auto", border: "1px solid var(--ant-color-border-secondary, #eee)", borderRadius: 6 }}>
          {maddeler.map((m) => (
            <div
              key={m.kod}
              style={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "center",
                gap: 8,
                padding: "6px 10px",
                paddingLeft: m.baslik ? 10 : 28,
                borderBottom: "1px solid var(--ant-color-border-secondary, #f0f0f0)",
              }}
            >
              <Typography.Text strong={m.baslik} style={{ flex: "1 1 260px" }}>
                {m.etiket}
              </Typography.Text>
              {m.olcum && (
                <Input
                  size="small"
                  style={{ width: 150 }}
                  maxLength={60}
                  placeholder="Değer"
                  value={cevaplar[m.kod]?.deger}
                  onChange={(e) => yaz(m.kod, { deger: e.target.value })}
                />
              )}
              <Radio.Group
                size="small"
                optionType="button"
                value={cevaplar[m.kod]?.sonuc}
                onChange={(e) => yaz(m.kod, { sonuc: e.target.value })}
                options={sozluk.sonuclar.map((s) => ({ value: s.kod, label: s.ad }))}
              />
            </div>
          ))}
        </div>
        <Input.TextArea rows={2} maxLength={1000} placeholder="Not (formun NOT bölümü)" value={not} onChange={(e) => setNot(e.target.value)} />
        {ayniModelSayisi > 0 && (
          <Checkbox checked={ayniModele} onChange={(e) => setAyniModele(e.target.checked)}>
            Aynı marka/modeldeki diğer {ayniModelSayisi} cihaza da aynı cevapları uygula (seri her cihazda ayrı girilir)
          </Checkbox>
        )}
      </Space>
    </Modal>
  );
}
