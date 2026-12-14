import { useEffect } from "react";
import { Link, Route, Routes, Navigate, useLocation } from "react-router-dom";
import { BrandLayout, HomeRedirect } from "./pages/BrandLayout";
import { ContentListPage } from "./pages/ContentListPage";
import { PublicationsPage } from "./pages/PublicationsPage";
import { ContentPage } from "./pages/content/ContentPage";
import { Empty } from "./components/ui";

/** Volta ao topo só ao trocar de tela; trocar de aba dentro do conteúdo não conta. */
function ScrollOnPageChange() {
  const { pathname, hash } = useLocation();
  const page = pathname.replace(/(\/c\/[^/]+)\/.*$/, "$1");
  useEffect(() => {
    if (!hash) window.scrollTo(0, 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page]);
  return null;
}

export function App() {
  return (
    <>
      <ScrollOnPageChange />
      <Routes>
        <Route path="/" element={<HomeRedirect />} />
        <Route path="/m/:slug" element={<BrandLayout />}>
          <Route index element={<ContentListPage />} />
          <Route path="publicacoes" element={<PublicationsPage />} />
          <Route path="c/:uid" element={<Navigate to="video" replace />} />
          <Route path="c/:uid/:tab" element={<ContentPage />} />
        </Route>
        <Route
          path="*"
          element={
            <main className="page">
              <Empty title="Página não encontrada">
                <Link to="/" className="link">Ir para os conteúdos</Link>
              </Empty>
            </main>
          }
        />
      </Routes>
    </>
  );
}
