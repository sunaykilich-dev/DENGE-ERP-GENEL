/**
 * İnsan Kaynakları › Organizasyon Şeması (İK ekleri 2026-12-16, karar O1).
 *
 * Herkes görür: çalışan personelin yönetici ağacı (ad, unvan, birim). Veri
 * `users.yonetici_id`; izin onay zinciri (ve ileride PDKS düzeltme onayı)
 * aynı bağı kullanır. Kişiye tıklayınca rehber kartı açılır.
 *
 * İK (`personel.yaz`): yöneticiyi değiştirir (var olan
 * `PUT /api/personel/{id}/yonetici`: döngü ve ayrılmış yönetici kontrolü,
 * denetim izi) ve "Şema sorunları" sekmesinde eksik/bozuk bağları görür.
 */
import { ApartmentOutlined, MailOutlined, PhoneOutlined, WarningOutlined } from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Badge,
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Input,
  Select,
  Space,
  Table,
  Tabs,
  Tag,
  Tree,
  Typography,
} from "antd";
import type { DataNode } from "antd/es/tree";
import { type Key, useMemo, useState } from "react";

import type { ApiError } from "../api/client";
import { BIRIM_ETIKETLERI, personelApi } from "../api/personel";
import { cepBicimi, rehberApi, type RehberKisisi } from "../api/rehber";
import { useAuth } from "../auth/AuthContext";

const { Text } = Typography;

const sade = (s: string) => s.toLocaleLowerCase("tr").normalize("NFD").replace(/[̀-ͯ]/g, "");

interface Agac {
  kokler: number[];
  altlar: Map<number, number[]>;
  kisi: Map<number, RehberKisisi>;
}

function agacKur(kisiler: RehberKisisi[]): Agac {
  const kisi = new Map(kisiler.map((k) => [k.id, k]));
  const altlar = new Map<number, number[]>();
  const kokler: number[] = [];
  for (const k of kisiler) {
    // Yöneticisi listede yoksa (ayrılmış ya da girilmemiş) kök sayılır.
    if (k.yonetici_id !== null && kisi.has(k.yonetici_id)) {
      altlar.set(k.yonetici_id, [...(altlar.get(k.yonetici_id) ?? []), k.id]);
    } else kokler.push(k.id);
  }
  // Döngüdeki kişiler hiçbir kökten erişilmez: onları da kök yap ki kaybolmasın.
  const erisilen = new Set<number>();
  const gez = (id: number) => {
    if (erisilen.has(id)) return;
    erisilen.add(id);
    (altlar.get(id) ?? []).forEach(gez);
  };
  kokler.forEach(gez);
  for (const k of kisiler) if (!erisilen.has(k.id)) {
    kokler.push(k.id);
    gez(k.id);
  }
  const boyut = (id: number, gorulen = new Set<number>()): number => {
    if (gorulen.has(id)) return 0;
    gorulen.add(id);
    return 1 + (altlar.get(id) ?? []).reduce((t, a) => t + boyut(a, gorulen), 0);
  };
  const ada = (a: number, b: number) => kisi.get(a)!.ad.localeCompare(kisi.get(b)!.ad, "tr");
  kokler.sort((a, b) => boyut(b) - boyut(a) || ada(a, b));
  for (const l of altlar.values()) l.sort((a, b) => (altlar.get(b)?.length ?? 0) - (altlar.get(a)?.length ?? 0) || ada(a, b));
  return { kokler, altlar, kisi };
}

function Dugum({ k, astSayisi, eslesti }: { k: RehberKisisi; astSayisi: number; eslesti: boolean }) {
  return (
    <Space size={6} wrap style={{ padding: "2px 0" }}>
      <Text strong mark={eslesti}>
        {k.ad}
      </Text>
      {k.unvan && <Text type="secondary">{k.unvan}</Text>}
      {k.birincil_birim && <Tag style={{ marginInlineEnd: 0 }}>{BIRIM_ETIKETLERI[k.birincil_birim] ?? k.birincil_birim}</Tag>}
      {astSayisi > 0 && <Badge count={astSayisi} color="#8c8c8c" title={`${astSayisi} doğrudan bağlı`} />}
    </Space>
  );
}

function KisiCekmecesi({
  kisiId,
  agac,
  kapat,
  ac,
}: {
  kisiId: number | null;
  agac: Agac;
  kapat: () => void;
  ac: (id: number) => void;
}) {
  const { yetkili } = useAuth();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const duzenler = yetkili("personel.yaz");
  const k = kisiId !== null ? agac.kisi.get(kisiId) : undefined;
  const yonetici = k?.yonetici_id != null ? agac.kisi.get(k.yonetici_id) : undefined;
  const astlar = (kisiId !== null ? agac.altlar.get(kisiId) : undefined) ?? [];

  const degistir = useMutation({
    mutationFn: async (yeni: number | null) => {
      const kart = await personelApi.getir(kisiId!);
      return personelApi.yoneticiYaz(kisiId!, yeni, kart.version);
    },
    onSuccess: () => {
      message.success("Yönetici güncellendi");
      void qc.invalidateQueries({ queryKey: ["rehber"] });
      void qc.invalidateQueries({ queryKey: ["rehber-sorunlar"] });
    },
    onError: (e: ApiError) => void message.error(e.message),
  });

  const adaylar = useMemo(
    () =>
      [...agac.kisi.values()]
        .filter((x) => x.id !== kisiId)
        .map((x) => ({ value: x.id, label: x.unvan ? `${x.ad} · ${x.unvan}` : x.ad })),
    [agac, kisiId],
  );

  return (
    <Drawer open={!!k} onClose={kapat} title={k?.ad} size={Math.min(420, window.innerWidth)}>
      {k && (
        <Space orientation="vertical" style={{ width: "100%" }} size="middle">
          <Descriptions size="small" column={1} bordered>
            <Descriptions.Item label="Unvan">{k.unvan ?? "—"}</Descriptions.Item>
            <Descriptions.Item label="Birim">
              {k.birimler.length ? k.birimler.map((b) => <Tag key={b}>{BIRIM_ETIKETLERI[b] ?? b}</Tag>) : "—"}
            </Descriptions.Item>
            <Descriptions.Item label="Şirket">{k.sirketler.map((s) => s.ad).join(", ") || "—"}</Descriptions.Item>
            <Descriptions.Item label="Dahili">{k.dahili_no ?? "—"}</Descriptions.Item>
            <Descriptions.Item label="İş cep">
              {k.is_cep ? (
                <a href={`tel:${k.is_cep}`}>
                  <PhoneOutlined /> {cepBicimi(k.is_cep)}
                </a>
              ) : (
                "—"
              )}
            </Descriptions.Item>
            <Descriptions.Item label="E-posta">
              {k.email ? (
                <a href={`mailto:${k.email}`}>
                  <MailOutlined /> {k.email}
                </a>
              ) : (
                "—"
              )}
            </Descriptions.Item>
            <Descriptions.Item label="Yöneticisi">
              {yonetici ? <a onClick={() => ac(yonetici.id)}>{yonetici.ad}</a> : k.yonetici_id ? "Çalışmayan kişi" : "—"}
            </Descriptions.Item>
          </Descriptions>
          {duzenler && (
            <div>
              <Text type="secondary">Yöneticiyi değiştir</Text>
              <Select
                showSearch
                allowClear
                style={{ width: "100%", marginTop: 4 }}
                placeholder="Yönetici yok"
                optionFilterProp="label"
                options={adaylar}
                value={yonetici?.id}
                loading={degistir.isPending}
                onChange={(v) => degistir.mutate(v ?? null)}
              />
            </div>
          )}
          <div>
            <Text strong>Doğrudan bağlılar ({astlar.length})</Text>
            {astlar.length === 0 ? (
              <div>
                <Text type="secondary">Yok</Text>
              </div>
            ) : (
              <ul style={{ paddingInlineStart: 18, marginTop: 4 }}>
                {astlar.map((id) => {
                  const a = agac.kisi.get(id)!;
                  return (
                    <li key={id}>
                      <a onClick={() => ac(id)}>{a.ad}</a> {a.unvan && <Text type="secondary">· {a.unvan}</Text>}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </Space>
      )}
    </Drawer>
  );
}

function SemaSorunlari({ ac }: { ac: (id: number) => void }) {
  const sorunlar = useQuery({ queryKey: ["rehber-sorunlar"], queryFn: rehberApi.sorunlar });
  const renk = { YONETICISIZ: "orange", AYRILMIS_YONETICI: "red", DONGU: "red" } as const;
  return (
    <Space orientation="vertical" style={{ width: "100%" }}>
      <Alert
        type="info"
        showIcon
        message="İzin talebi onayı (ve PDKS düzeltme onayı) bu bağlara göre yürür."
        description="Genel müdür gibi bilerek yöneticisiz bırakılan kişiler de listede görünür."
      />
      <Table
        size="small"
        rowKey={(r) => `${r.id}-${r.kod}`}
        loading={sorunlar.isLoading}
        dataSource={sorunlar.data ?? []}
        pagination={{ pageSize: 50, hideOnSinglePage: true }}
        columns={[
          { title: "Kişi", dataIndex: "ad", render: (v: string, r) => <a onClick={() => ac(r.id)}>{v}</a> },
          { title: "Unvan", dataIndex: "unvan", responsive: ["md"] },
          {
            title: "Birim",
            dataIndex: "birincil_birim",
            responsive: ["md"],
            render: (b: string | null) => (b ? BIRIM_ETIKETLERI[b] ?? b : "—"),
          },
          { title: "Sorun", render: (_, r) => <Tag color={renk[r.kod]}>{r.aciklama}</Tag> },
        ]}
      />
    </Space>
  );
}

export default function OrganizasyonPage() {
  const { yetkili } = useAuth();
  const liste = useQuery({ queryKey: ["rehber"], queryFn: rehberApi.liste });
  const sorunSayisi = useQuery({
    queryKey: ["rehber-sorunlar"],
    queryFn: rehberApi.sorunlar,
    enabled: yetkili("personel.yaz"),
  });
  const [arama, setArama] = useState("");
  const [sirket, setSirket] = useState<string | undefined>();
  const [secili, setSecili] = useState<number | null>(null);
  const [acikDugumler, setAcikDugumler] = useState<Key[] | null>(null);

  const agac = useMemo(() => agacKur(liste.data ?? []), [liste.data]);

  const sirketler = useMemo(() => {
    const m = new Map<string, string>();
    for (const k of liste.data ?? []) for (const s of k.sirketler) m.set(s.kod, s.ad);
    return [...m].map(([value, label]) => ({ value, label }));
  }, [liste.data]);

  const { dugumler, eslesenAtalar } = useMemo(() => {
    const q = sade(arama.trim());
    const eslesir = (k: RehberKisisi) => !!q && (sade(k.ad).includes(q) || sade(k.unvan ?? "").includes(q));
    const sirkette = (k: RehberKisisi) => !sirket || k.sirketler.some((s) => s.kod === sirket);
    const atalar = new Set<number>();
    // Süzgeç: kişi ya da altından biri şirkette/aramada ise dal kalır (zincir kopmasın).
    const kur = (id: number, yol: number[], gorulen: Set<number>): DataNode | null => {
      if (gorulen.has(id)) return null;
      gorulen.add(id);
      const k = agac.kisi.get(id)!;
      const cocuklar = (agac.altlar.get(id) ?? [])
        .map((a) => kur(a, [...yol, id], gorulen))
        .filter((x): x is DataNode => x !== null);
      const kendisi = sirkette(k) && (!q || eslesir(k));
      if (!kendisi && cocuklar.length === 0) return null;
      if (q && eslesir(k)) yol.forEach((a) => atalar.add(a));
      return {
        key: id,
        title: <Dugum k={k} astSayisi={agac.altlar.get(id)?.length ?? 0} eslesti={eslesir(k)} />,
        children: cocuklar,
      };
    };
    const gorulen = new Set<number>();
    return {
      dugumler: agac.kokler.map((id) => kur(id, [], gorulen)).filter((x): x is DataNode => x !== null),
      eslesenAtalar: [...atalar],
    };
  }, [agac, arama, sirket]);

  const varsayilanAcik = useMemo(
    () => (arama.trim() ? eslesenAtalar : agac.kokler.filter((id) => (agac.altlar.get(id)?.length ?? 0) > 0)),
    [arama, eslesenAtalar, agac],
  );

  const semaSekmesi = (
    <Space orientation="vertical" style={{ width: "100%" }}>
      <Space wrap>
        <Input.Search
          allowClear
          placeholder="Ad ya da unvan ara"
          style={{ width: 260 }}
          value={arama}
          onChange={(e) => {
            setArama(e.target.value);
            setAcikDugumler(null);
          }}
        />
        <Select
          allowClear
          placeholder="Şirket"
          style={{ width: 200 }}
          options={sirketler}
          value={sirket}
          onChange={setSirket}
        />
        <Button onClick={() => setAcikDugumler([...agac.kisi.keys()])}>Tümünü aç</Button>
        <Button onClick={() => setAcikDugumler([])}>Kapat</Button>
      </Space>
      {dugumler.length === 0 && !liste.isLoading ? (
        <Empty description="Kimse bulunamadı" />
      ) : (
        <Tree
          showLine
          blockNode
          treeData={dugumler}
          expandedKeys={acikDugumler ?? varsayilanAcik}
          onExpand={(k) => setAcikDugumler(k)}
          onSelect={(k) => k[0] !== undefined && setSecili(Number(k[0]))}
          selectedKeys={secili !== null ? [secili] : []}
        />
      )}
    </Space>
  );

  const sorunAdedi = sorunSayisi.data?.length ?? 0;

  return (
    <Card
      title={
        <Space>
          <ApartmentOutlined /> Organizasyon Şeması
        </Space>
      }
      loading={liste.isLoading}
    >
      {yetkili("personel.yaz") ? (
        <Tabs
          items={[
            { key: "sema", label: "Şema", children: semaSekmesi },
            {
              key: "sorunlar",
              label: (
                <Space size={4}>
                  {sorunAdedi > 0 && <WarningOutlined style={{ color: "#fa8c16" }} />}
                  Şema sorunları {sorunAdedi > 0 && `(${sorunAdedi})`}
                </Space>
              ),
              children: <SemaSorunlari ac={setSecili} />,
            },
          ]}
        />
      ) : (
        semaSekmesi
      )}
      <KisiCekmecesi kisiId={secili} agac={agac} kapat={() => setSecili(null)} ac={setSecili} />
    </Card>
  );
}
