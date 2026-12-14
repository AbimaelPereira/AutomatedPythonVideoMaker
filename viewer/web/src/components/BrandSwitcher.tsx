import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import type { Brand } from "../types";
import { BrandMark } from "./BrandMark";

/** Menu de marcas: logo e a cor de destaque de cada uma. */
export function BrandSwitcher({ brand, brands }: { brand: Brand; brands: Brand[] }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);
  const navigate = useNavigate();

  const show = (index = brands.findIndex((b) => b.slug === brand.slug)) => {
    setOpen(true);
    requestAnimationFrame(() => items.current[index]?.focus());
  };
  const close = (refocus = true) => {
    setOpen(false);
    if (refocus) trigger.current?.focus();
  };

  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => !root.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const onKeyDown = (e: KeyboardEvent) => {
    if (!open) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        show();
      }
      return;
    }
    const at = items.current.indexOf(document.activeElement as HTMLButtonElement);
    const last = brands.length - 1;
    const next = { ArrowDown: at >= last ? 0 : at + 1, ArrowUp: at <= 0 ? last : at - 1, Home: 0, End: last }[e.key];
    if (next != null) {
      e.preventDefault();
      items.current[next]?.focus();
    } else if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <div ref={root} className="relative min-w-0" onKeyDown={onKeyDown}>
      <button
        ref={trigger}
        type="button"
        className="flex max-w-full items-center gap-2 rounded-lg border border-line py-1 pr-2 pl-1 hover:border-edge hover:bg-soft"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Marca: ${brand.name}. Trocar de marca`}
        onClick={() => (open ? close() : show())}
      >
        <BrandMark brand={brand} />
        <span className="truncate font-display text-base font-bold max-sm:hidden">{brand.name}</span>
        {brand.is_test && <TestTag />}
        <svg className={`size-3 flex-none text-muted transition-transform ${open ? "rotate-180" : ""}`} viewBox="0 0 12 12" aria-hidden="true">
          <path d="m2 4 4 4 4-4" fill="none" stroke="currentColor" strokeWidth="1.8" />
        </svg>
      </button>
      {open && (
        <ul
          role="menu"
          aria-label="Marcas"
          className="absolute top-full left-0 z-30 mt-2 flex max-h-[70vh] w-80 max-w-[calc(100vw-1.5rem)] origin-top-left flex-col gap-1 overflow-auto rounded-xl border border-line bg-surface p-1.5 shadow-xl transition duration-150 ease-out starting:scale-95 starting:opacity-0"
        >
          {brands.map((b, i) => (
            <li key={b.slug} role="none">
              <button
                ref={(el) => {
                  items.current[i] = el;
                }}
                type="button"
                role="menuitemradio"
                aria-checked={b.slug === brand.slug}
                tabIndex={-1}
                className="flex w-full items-center gap-3 rounded-lg border-l-4 px-2.5 py-2 text-left -outline-offset-2 hover:bg-soft aria-checked:bg-soft"
                style={{ borderLeftColor: b.colors.accent }}
                onClick={() => {
                  close();
                  if (b.slug !== brand.slug) navigate(`/m/${b.slug}`);
                }}
              >
                <BrandMark brand={b} />
                <span className="min-w-0 flex-1 truncate font-display font-bold">{b.name}</span>
                {b.is_test && <span className="font-mono text-[11px] text-muted">teste</span>}
                <span className="w-3 text-center" aria-hidden="true">{b.slug === brand.slug ? "✓" : ""}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function TestTag() {
  return <span className="rounded bg-soft px-1.5 py-1 font-mono text-[11px] leading-none font-semibold max-sm:hidden">teste</span>;
}
