/**
 * Yeni kayıt penceresi içerik alanını kaplar (2026-12-15 kullanıcı kararı):
 * sol menü ve üst çubuk sabit ve kullanılabilir kalır, pencere menünün sağ
 * kenarından ekranın sağına kadar açılır. Menü daraltılınca/genişletilince
 * pencere de kayar. Mobilde menü yoktur; pencere tam ekrandır.
 */
import { Drawer, type DrawerProps } from "antd";
import { useLayoutEffect, useState } from "react";

interface Kutu {
  sol: number;
  ust: number;
}

function olc(): Kutu {
  const yan = document.querySelector(".dk-yan");
  const ust = document.querySelector(".dk-ust");
  return {
    sol: yan ? Math.max(0, yan.getBoundingClientRect().right) : 0,
    ust: ust ? Math.max(0, ust.getBoundingClientRect().bottom) : 0,
  };
}

export function useIcerikCekmecesi(acik: boolean): Pick<DrawerProps, "width" | "rootStyle" | "className"> {
  const [kutu, setKutu] = useState<Kutu>({ sol: 0, ust: 0 });
  useLayoutEffect(() => {
    if (!acik) return;
    const guncelle = () => setKutu(olc());
    guncelle();
    const yan = document.querySelector(".dk-yan");
    const izleyici = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(guncelle);
    if (yan && izleyici) izleyici.observe(yan);
    window.addEventListener("resize", guncelle);
    return () => {
      izleyici?.disconnect();
      window.removeEventListener("resize", guncelle);
    };
  }, [acik]);
  return { width: "100%", rootStyle: { left: kutu.sol, top: kutu.ust }, className: "fl-icerik-cekmecesi" };
}

/** Sol menüden sağ kenara kadar açılan pencere (yeni kayıt / düzenleme). */
export function IcerikCekmecesi({ open, ...rest }: Omit<DrawerProps, "width" | "size" | "rootStyle">) {
  const yer = useIcerikCekmecesi(!!open);
  return <Drawer open={open} {...rest} {...yer} />;
}
