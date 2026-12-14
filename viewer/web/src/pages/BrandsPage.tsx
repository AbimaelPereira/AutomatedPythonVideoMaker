import { useEffect, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { paths } from "../api";
import { BrandMark } from "../components/BrandMark";
import { TopBar } from "../components/TopBar";
import { Empty, Waiting } from "../components/ui";
import { usePoll } from "../hooks";
import type { Brand } from "../types";

export const LAST_BRAND = "viewer:ultima-marca";

export function BrandsPage() {
  const { data, error, offline } = usePoll<Brand[]>(paths.brands());
  const last = localStorage.getItem(LAST_BRAND);
  useEffect(() => {
    document.title = "Estúdio";
  }, []);

  return (
    <>
      <TopBar />
      <main className="page">
        <h1>Marcas</h1>
        {!data ? (
          <Waiting offline={offline} error={error} />
        ) : !data.length ? (
          <Empty title="Nenhuma marca ativa">Ative uma marca no banco para vê-la aqui.</Empty>
        ) : (
          <ul className="brand-grid">
            {data.map((b) => (
              <li key={b.slug}>
                <Link
                  to={`/m/${b.slug}`}
                  className="brand-card"
                  style={{ "--accent": b.colors.accent, "--brand-bg": b.colors.bg, "--brand-surface": b.colors.surface, "--brand-fg": b.colors.fg } as CSSProperties}
                >
                  <span className="brand-stage">
                    <BrandMark brand={b} large />
                  </span>
                  <span className="brand-body">
                    <span className="brand-title">
                      <strong>{b.name}</strong>
                      {b.is_test && <span className="tag">teste</span>}
                      {last === b.slug && <span className="tag tag-quiet">última usada</span>}
                    </span>
                    {b.description && <span className="brand-desc">{b.description}</span>}
                  </span>
                  <span className="brand-swatches" aria-hidden="true">
                    <i style={{ background: b.colors.bg }} />
                    <i style={{ background: b.colors.surface }} />
                    <i style={{ background: b.colors.fg }} />
                    <i style={{ background: b.colors.accent }} />
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </main>
    </>
  );
}
