import { useEffect, type CSSProperties } from "react";
import { Link, Outlet, useParams } from "react-router-dom";
import { paths } from "../api";
import { TopBar } from "../components/TopBar";
import { Empty, Waiting } from "../components/ui";
import { usePoll } from "../hooks";
import type { Brand } from "../types";
import { LAST_BRAND } from "./BrandsPage";

export function BrandLayout() {
  const { slug = "" } = useParams();
  const { data, error, offline } = usePoll<Brand[]>(paths.brands());
  const brand = data?.find((b) => b.slug === slug);

  useEffect(() => {
    if (brand) localStorage.setItem(LAST_BRAND, brand.slug);
  }, [brand?.slug]);

  if (!brand) {
    return (
      <>
        <TopBar />
        <main className="page">
          {data ? (
            <Empty title="Marca não encontrada">
              <Link to="/">Voltar às marcas</Link>
            </Empty>
          ) : (
            <Waiting offline={offline} error={error} />
          )}
        </main>
      </>
    );
  }
  return (
    <div className="brand-scope" style={{ "--accent": brand.colors.accent, "--on-accent": brand.colors.on_accent } as CSSProperties}>
      <TopBar brand={brand} />
      <Outlet key={slug} context={brand} />
    </div>
  );
}
