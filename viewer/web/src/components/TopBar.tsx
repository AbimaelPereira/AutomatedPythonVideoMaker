import type { CSSProperties } from "react";
import { Link, NavLink } from "react-router-dom";
import { useLiveSignal } from "../hooks";
import type { Brand } from "../types";
import { BrandMark } from "./BrandMark";
import { ThemeToggle } from "./ThemeToggle";

export function TopBar({ brand }: { brand?: Brand }) {
  const { busy, offline } = useLiveSignal();
  return (
    <header className="topbar" style={brand && ({ "--accent": brand.colors.accent } as CSSProperties)}>
      <div className="topbar-in">
        {brand ? (
          <>
            <Link to="/" className="brand-switch" title="Trocar de marca">
              <BrandMark brand={brand} />
              <span className="brand-name">{brand.name}</span>
              {brand.is_test && <span className="tag">teste</span>}
            </Link>
            <nav className="mainnav" aria-label="Seções da marca">
              <NavLink to={`/m/${brand.slug}`} end>Conteúdos</NavLink>
              <NavLink to={`/m/${brand.slug}/publicacoes`}>Publicações</NavLink>
            </nav>
          </>
        ) : (
          <Link to="/" className="brand-switch is-home">
            <span className="brand-name">Estúdio</span>
          </Link>
        )}
        <span className={`signal${offline ? " is-offline" : busy ? " is-live" : ""}`} role="status">
          {offline ? "offline" : busy ? "produzindo" : ""}
        </span>
        <ThemeToggle />
      </div>
    </header>
  );
}
