/**
 * Cihaz marka/model ve cihaz tipi seçimi (2026-11-30 / 2026-12-04 sahip isteği).
 *
 * Kutuya yazmaya başlayınca listedekiler (ekipman kütüğü + atölye model listesi)
 * önerilir; listede olmayan marka/model/tip DOĞRUDAN yazılır ("başka marka model
 * cihazlara da bakıyoruz"). Forma her zaman gerçek metin yazılır.
 */
import { useQuery } from "@tanstack/react-query";
import { AutoComplete, Col, Form, Row } from "antd";

import { teknikServisApi } from "../api/teknikServis";

const ara = (girilen: string, o?: { value?: string }) =>
  (o?.value ?? "").toLocaleUpperCase("tr").includes(girilen.toLocaleUpperCase("tr"));

/** Listeden seç ya da elle yaz; `value` her zaman düz metin. */
export function SecVeyaYaz({
  value,
  onChange,
  secenekler,
  placeholder,
  maxLength,
  disabled,
}: {
  value?: string | null;
  onChange?: (v: string | undefined) => void;
  secenekler: string[];
  placeholder: string;
  maxLength: number;
  disabled?: boolean;
}) {
  return (
    <AutoComplete
      allowClear
      disabled={disabled}
      style={{ width: "100%" }}
      placeholder={placeholder}
      maxLength={maxLength}
      value={value ?? undefined}
      onChange={(v?: string) => onChange?.(v || undefined)}
      filterOption={ara}
      options={secenekler.map((s) => ({ value: s }))}
    />
  );
}

/** Cihaz tipi (2026-12-04): birimin öneri listesi + elle yazma. */
export function CihazTipiAlani({
  onek,
  birim,
  zorunlu = false,
}: {
  onek: (string | number)[];
  birim?: string;
  zorunlu?: boolean;
}) {
  const liste = useQuery({
    queryKey: ["servis-cihaz-tipleri", birim ?? ""],
    queryFn: () => teknikServisApi.cihazTipleri(birim),
    staleTime: 5 * 60_000,
  });
  return (
    <Form.Item
      name={[...onek, "cihaz_tipi"]}
      label="Cihaz tipi"
      rules={[{ required: zorunlu, whitespace: true, message: "Cihaz tipini seçin ya da yazın" }]}
    >
      <SecVeyaYaz
        secenekler={liste.data ?? []}
        placeholder={liste.isLoading ? "Yükleniyor…" : "Seçin ya da yazın"}
        maxLength={60}
      />
    </Form.Item>
  );
}

/** Bir cihazın marka + model alanları; `onek` form içindeki yol. */
/** 2026-12-02 sahip kararı: cihaz kartında marka ve model zorunlu (listeden ya da
 * "Diğer" ile elle). */
export function MarkaModelAlanlari({
  onek,
  birim,
  zorunlu = true,
}: {
  onek: (string | number)[];
  birim?: string;
  /** false: boş bırakılabilir (açılış formundaki hazır, doldurulmamış cihaz grubu). */
  zorunlu?: boolean;
}) {
  const form = Form.useFormInstance();
  const marka: string | undefined = Form.useWatch([...onek, "marka"], form);
  const liste = useQuery({
    queryKey: ["servis-marka-modelleri", birim ?? ""],
    queryFn: () => teknikServisApi.markaModelleri(birim),
    staleTime: 5 * 60_000,
  });
  const markalar = liste.data ?? [];
  const secili = marka
    ? markalar.find((m) => m.marka.toLocaleUpperCase("tr") === marka.toLocaleUpperCase("tr"))
    : undefined;
  return (
    <Row gutter={12}>
      <Col xs={24} sm={12}>
        <Form.Item
          name={[...onek, "marka"]}
          label="Marka"
          rules={[{ required: zorunlu, whitespace: true, message: "Marka seçin ya da yazın" }]}
        >
          <SecVeyaYaz
            secenekler={markalar.map((m) => m.marka)}
            placeholder={liste.isLoading ? "Yükleniyor…" : "Seçin ya da yazın"}
            maxLength={60}
            onChange={() => form.setFieldValue([...onek, "model"], undefined)}
          />
        </Form.Item>
      </Col>
      <Col xs={24} sm={12}>
        <Form.Item
          name={[...onek, "model"]}
          label="Model"
          rules={[{ required: zorunlu, whitespace: true, message: "Model seçin ya da yazın" }]}
        >
          <SecVeyaYaz
            secenekler={secili?.modeller ?? []}
            placeholder="Seçin ya da yazın"
            maxLength={80}
          />
        </Form.Item>
      </Col>
    </Row>
  );
}
