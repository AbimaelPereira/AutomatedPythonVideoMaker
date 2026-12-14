import { useState } from "react";
import type { Brand } from "../types";

/** Símbolo da marca; sem logo (ou arquivo ausente), a inicial sobre a cor de destaque. */
export function BrandMark({ brand }: { brand: Brand }) {
  const url = brand.logo?.symbol_url ?? null;
  const [broken, setBroken] = useState<string | null>(null);
  if (url && broken !== url) {
    return <img className="size-7 flex-none rounded-md object-contain" src={url} alt="" onError={() => setBroken(url)} />;
  }
  return (
    <span
      className="grid size-7 flex-none place-items-center rounded-md font-display text-base font-extrabold"
      style={{ background: brand.colors.accent, color: brand.colors.on_accent }}
      aria-hidden="true"
    >
      {brand.name.trim().charAt(0).toUpperCase()}
    </span>
  );
}
