/** "SS:DD" metnini saat seçiciyle düzenleyen form alanı (değer metin kalır). */
import { Form, TimePicker } from "antd";
import dayjs, { type Dayjs } from "dayjs";

export default function SaatAlani({ ad, etiket }: { ad: string; etiket: string }) {
  return (
    <Form.Item
      name={ad}
      label={etiket}
      rules={[{ required: true, message: "Saat seçin" }]}
      getValueProps={(v?: string) => ({ value: v ? dayjs(`2000-01-01T${v}`) : null })}
      normalize={(v: Dayjs | null) => v?.format("HH:mm")}
    >
      <TimePicker format="HH:mm" minuteStep={5} allowClear={false} needConfirm={false} />
    </Form.Item>
  );
}
