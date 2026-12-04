/**
 * Cihaz marka/model seçimi (2026-11-30 sahip isteği).
 *
 * Marka ve model açılır listeden seçilir (kaynak: ekipman kütüğü + atölye
 * model listesi). Listede olmayan için "Diğer (elle yaz)" seçilir ve değer
 * yanındaki kutuya yazılır. Forma her zaman gerçek metin yazılır.
 */
import { useQuery } from "@tanstack/react-query";
import { Col, Form, Input, Row, Select } from "antd";
import { useState } from "react";

import { teknikServisApi } from "../api/teknikServis";

const DIGER = "__DIGER__";

/** Listeden seç ya da "Diğer" ile elle yaz; `value` her zaman düz metin. */
function SecVeyaYaz({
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
  const listede = !!value && secenekler.some((s) => s.toLocaleUpperCase("tr") === value.toLocaleUpperCase("tr"));
  const [elle, setElle] = useState(false);
  const digerModu = elle || (!!value && !listede);
  return (
    <div style={{ display: "flex", gap: 8 }}>
      <Select
        allowClear
        showSearch
        disabled={disabled}
        style={{ flex: digerModu ? "0 0 45%" : 1, minWidth: 0 }}
        placeholder={placeholder}
        optionFilterProp="label"
        value={digerModu ? DIGER : (value ?? undefined)}
        onChange={(v?: string) => {
          if (v === DIGER) {
            setElle(true);
            onChange?.(undefined);
          } else {
            setElle(false);
            onChange?.(v);
          }
        }}
        options={[
          ...secenekler.map((s) => ({ value: s, label: s })),
          { value: DIGER, label: "Diğer (elle yaz)" },
        ]}
      />
      {digerModu && (
        <Input
          autoFocus={elle}
          disabled={disabled}
          maxLength={maxLength}
          placeholder="Elle yazın"
          value={value ?? ""}
          onChange={(e) => onChange?.(e.target.value || undefined)}
        />
      )}
    </div>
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
            placeholder={liste.isLoading ? "Yükleniyor…" : "Marka seçin"}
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
            placeholder={marka ? "Model seçin" : "Önce marka seçin"}
            maxLength={80}
          />
        </Form.Item>
      </Col>
    </Row>
  );
}
