/**
 * Cihazın Servis Bakım Formu (Güvenlik; Denge PR.07-FR.08, 2026-12-03).
 *
 * Maddeler kâğıt formdakiyle aynı (sunucu `servis_bakim_formu`); her madde
 * kâğıttaki gibi tik kutusu (işaretli = uygun), "Uygun değil" ayrı kutu.
 * "Tümünü işaretle" bütün maddeleri, başlık tiki alt maddelerini işaretler; "aynı modeldeki diğer
 * cihazlara da uygula" 20 cihazı tek seferde doldurur (seri her cihazda ayrı).
 */
import { App, Checkbox, Input, Modal, Select, Space, Typography } from "antd";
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
    (m) =>
      !cevaplar[m.kod]?.sonuc ||
      (m.olcum && cevaplar[m.kod]?.sonuc !== "YAPILMADI" && !cevaplar[m.kod]?.deger?.trim()),
  ).length;
  const isaretli = maddeler.filter((m) => cevaplar[m.kod]?.sonuc === "UYGUN").length;
  const bosMadde = maddeler.filter((m) => !cevaplar[m.kod]?.sonuc).length;
  const eksikDeger = eksik - bosMadde;

  const yaz = (kod: string, p: { sonuc?: string; deger?: string }) =>
    setCevaplar((c) => ({ ...c, [kod]: { ...c[kod], ...p } }));
  // Kâğıt formdaki gibi tik: işaretli = uygun. Başlığın tiki alt maddelerini de
  // işaretler/kaldırır; üstteki kutu bütün maddeleri (2026-12-03 sahip isteği).
  const altlari = (kod: string): string[] => {
    const i = maddeler.findIndex((m) => m.kod === kod);
    if (i < 0 || !maddeler[i].baslik) return [kod];
    const sonuc = [kod];
    for (const m of maddeler.slice(i + 1)) {
      if (m.baslik) break;
      sonuc.push(m.kod);
    }
    return sonuc;
  };
  const tikle = (kodlar: string[], isaret: boolean) =>
    setCevaplar((c) => {
      const yeni = { ...c };
      for (const k of kodlar) yeni[k] = { ...c[k], sonuc: isaret ? "UYGUN" : undefined };
      return yeni;
    });
  const tumu = maddeler.length > 0 && isaretli === maddeler.length;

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
          <Checkbox
            checked={tumu}
            indeterminate={isaretli > 0 && !tumu}
            onChange={(e) => tikle(maddeler.map((m) => m.kod), e.target.checked)}
          >
            <strong>Tümünü işaretle</strong>
          </Checkbox>
          <Typography.Text type={eksik ? "warning" : "success"}>
            {eksik
              ? [bosMadde && `${bosMadde} madde işaretlenmedi`, eksikDeger && `${eksikDeger} ölçüm değeri eksik`]
                  .filter(Boolean)
                  .join(" · ")
              : "Bütün maddeler dolu"}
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
              <Checkbox
                style={{ flex: "1 1 260px" }}
                checked={cevaplar[m.kod]?.sonuc === "UYGUN"}
                onChange={(e) => tikle(m.baslik ? altlari(m.kod) : [m.kod], e.target.checked)}
              >
                <Typography.Text strong={m.baslik} type={cevaplar[m.kod]?.sonuc === "UYGUNSUZ" ? "danger" : undefined}>
                  {m.etiket}
                </Typography.Text>
              </Checkbox>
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
              <Checkbox
                checked={cevaplar[m.kod]?.sonuc === "UYGUNSUZ"}
                onChange={(e) => yaz(m.kod, { sonuc: e.target.checked ? "UYGUNSUZ" : undefined })}
              >
                <Typography.Text type="danger" style={{ fontSize: 12 }}>
                  Uygun değil
                </Typography.Text>
              </Checkbox>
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
