import { Menu } from "lucide-react";
import { useLiveSignal } from "../hooks";
import type { Brand } from "../types";
import { BrandSwitcher } from "./BrandSwitcher";
import { ThemeToggle } from "./ThemeToggle";
import { useShell } from "./shell";

interface Props {
  /** Só nas rotas de marca: sem ela, a barra não mostra o seletor. */
  brand?: Brand;
  brands?: Brand[];
  sticky: boolean;
}

export function TopBar({ brand, brands, sticky }: Props) {
  const { busy, offline } = useLiveSignal();
  const { openMenu } = useShell();
  return (
    <header className={`${sticky ? "sticky top-0" : "relative"} z-20 border-b border-line bg-surface`}>
      <div className="mx-auto flex h-13 max-w-7xl items-center gap-2 px-3 sm:gap-5 sm:px-5">
        <button
          type="button"
          onClick={openMenu}
          aria-label="Abrir menu"
          className="grid size-9 flex-none place-items-center rounded-lg border border-line text-muted hover:bg-soft hover:text-fg lg:hidden"
        >
          <Menu className="size-4" />
        </button>
        {brand && brands && <BrandSwitcher brand={brand} brands={brands} />}
        <span
          role="status"
          className={`ml-auto flex items-center gap-1.5 font-mono text-xs whitespace-nowrap ${offline ? "text-bad" : "text-muted"}`}
        >
          {(offline || busy) && <span className={`size-2 rounded-full ${offline ? "bg-bad" : "animate-pulse bg-busy"}`} />}
          <span className="max-sm:sr-only">{offline ? "offline" : busy ? "produzindo" : ""}</span>
        </span>
        <ThemeToggle />
      </div>
    </header>
  );
}
