import { useEffect } from "react";
import { Link, Navigate, Outlet, useMatch, useParams } from "react-router-dom";
import { paths } from "../api";
import { TopBar } from "../components/TopBar";
import { Empty, Waiting } from "../components/ui";
import { usePoll } from "../hooks";
import { accentVars } from "../accent";
import type { Brand } from "../types";
import { LAST_BRAND_KEY } from "../lastBrand";


/** Pseudo-marca: lista os conteúdos e publicações de todas as marcas. */
export const ALL_BRAND: Brand = {
  slug: "todos",
  name: "Todos",
  description: null,
  is_test: false,
  colors: { bg: "#ffffff", fg: "#1b1f29", muted: "#5b6472", accent: "#475569", surface: "#ffffff", on_accent: "#ffffff" },
  logo: null,
};

/** "/": a última marca usada; sem ela, a primeira que não seja de teste. */
export function HomeRedirect() {
  const { data, error, offline } = usePoll<Brand[]>(paths.brands());
  const last = localStorage.getItem(LAST_BRAND_KEY);
  if (last === ALL_BRAND.slug && data) return <Navigate to={`/m/${ALL_BRAND.slug}`} replace />;
  const brand = data?.find((b) => b.slug === last) ?? data?.find((b) => !b.is_test) ?? data?.[0];
  if (brand) return <Navigate to={`/m/${brand.slug}`} replace />;
  return (
    <>
      <TopBar sticky />
      <main className="page">
        {data ? <Empty title="Nenhuma marca ativa">Ative uma marca no banco para vê-la aqui.</Empty> : <Waiting offline={offline} error={error} />}
      </main>
    </>
  );
}

export function BrandLayout() {
  const { slug = "" } = useParams();
  const { data, error, offline } = usePoll<Brand[]>(paths.brands());
  const all = data && [ALL_BRAND, ...data];
  const brand = all?.find((b) => b.slug === slug);
  const inContent = useMatch("/m/:slug/c/*") != null;
  useEffect(() => {
    if (brand) localStorage.setItem(LAST_BRAND_KEY, brand.slug);
  }, [brand?.slug]);

  if (!brand) {
    return (
      <>
        <TopBar sticky />
        <main className="page">
          {data ? (
            <Empty title="Marca não encontrada">
              <Link to="/" className="link">Ir para os conteúdos</Link>
            </Empty>
          ) : (
            <Waiting offline={offline} error={error} />
          )}
        </main>
      </>
    );
  }

  return (
    <div className="brand-scope" style={accentVars(brand.colors)}>
      {/* no conteúdo a barra rola junto: só o cabeçalho do vídeo fica fixo */}
      <TopBar brand={brand} brands={all!} sticky={!inContent} />
      <Outlet key={slug} context={brand} />
    </div>
  );
}
