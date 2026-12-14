import { useState, type CSSProperties } from "react";
import { mediaSrc } from "../api";
import type { Brand } from "../types";

/** Símbolo da marca; sem logo (ou arquivo ausente), a inicial sobre a cor de destaque. */
export function BrandMark({ brand, large = false }: { brand: Brand; large?: boolean }) {
  const url = brand.logo?.symbol_url ?? null;
  const [broken, setBroken] = useState<string | null>(null);
  const cls = `mark${large ? " mark-large" : ""}`;
  if (url && broken !== url) {
    return <img className={cls} src={mediaSrc(url)} alt="" onError={() => setBroken(url)} />;
  }
  return (
    <span className={`${cls} mark-initial`} style={{ background: brand.colors.accent, color: brand.colors.on_accent } as CSSProperties} aria-hidden="true">
      {brand.name.trim().charAt(0).toUpperCase()}
    </span>
  );
}
