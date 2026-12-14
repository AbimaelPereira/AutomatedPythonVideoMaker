/** A marca só entra como cor de destaque (e logo); aqui ela é ajustada para aparecer nos dois temas. */
import type { CSSProperties } from "react";
import type { Brand } from "./types";

// fundos neutros de cada tema (ver styles.css)
const BACKS = { light: ["#ffffff", "#e8ebef"], dark: ["#1b1f29", "#12151c"] };

const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

/** `weight` de `a`, o resto de `b`. */
function mix(a: string, b: string, weight: number): string {
  const cb = rgb(b);
  return "#" + rgb(a).map((v, i) => Math.round(v * weight + cb[i] * (1 - weight)).toString(16).padStart(2, "0")).join("");
}

function luminance(hex: string): number {
  const [r, g, b] = rgb(hex).map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** Aproxima `color` de `target` só o necessário para ter `ratio` sobre todos os fundos. */
function readable(color: string, target: string, backs: string[], ratio: number): string {
  let out = color;
  for (let t = 0.04; backs.some((b) => contrast(out, b) < ratio) && t <= 1; t += 0.04) out = mix(target, color, t);
  return out;
}

export function accentVars({ accent, on_accent }: Brand["colors"]): CSSProperties {
  const onTarget = contrast(accent, "#000000") > contrast(accent, "#ffffff") ? "#000000" : "#ffffff";
  return {
    "--accent": accent,
    "--on-accent": readable(on_accent, onTarget, [accent], 4.5),
    // sublinhado das abas e barra de progresso (gráfico: 3:1)
    "--ink-light": readable(accent, "#000000", BACKS.light, 3),
    "--ink-dark": readable(accent, "#ffffff", BACKS.dark, 3),
  } as CSSProperties;
}
