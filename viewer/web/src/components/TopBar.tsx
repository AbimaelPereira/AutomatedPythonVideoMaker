import { NavLink } from "react-router-dom";
import { useLiveSignal } from "../hooks";
import type { Brand } from "../types";
import { BrandSwitcher } from "./BrandSwitcher";
import { ThemeToggle } from "./ThemeToggle";

const navLink = ({ isActive }: { isActive: boolean }) =>
  `flex items-center border-y-[3px] border-transparent px-1.5 text-sm font-semibold whitespace-nowrap no-underline sm:px-2.5 sm:text-[15px] ${
    isActive ? "border-b-ink text-fg" : "text-muted hover:text-fg"
  }`;

interface Props {
  brand: Brand;
  brands: Brand[];
  sticky: boolean;
}

export function TopBar({ brand, brands, sticky }: Props) {
  const { busy, offline } = useLiveSignal();
  return (
    <header className={`${sticky ? "sticky top-0" : "relative"} z-20 border-b border-line bg-surface`}>
      <div className="mx-auto flex h-13 max-w-7xl items-center gap-2 px-3 sm:gap-5 sm:px-5">
        <BrandSwitcher brand={brand} brands={brands} />
        <nav className="flex h-full gap-1" aria-label="Seções da marca">
          <NavLink to={`/m/${brand.slug}`} end className={navLink}>Conteúdos</NavLink>
          <NavLink to={`/m/${brand.slug}/publicacoes`} className={navLink}>Publicações</NavLink>
        </nav>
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
