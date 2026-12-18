import { useEffect, useState } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { ChevronDown, ChevronRight, FolderOpen, Film, Send } from "lucide-react";
import { LAST_BRAND_KEY } from "../lastBrand";

const item = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-2.5 rounded-lg border-l-[3px] px-2.5 py-2 text-sm font-semibold no-underline ${
    isActive ? "border-ink bg-soft text-fg" : "border-transparent text-muted hover:bg-soft hover:text-fg"
  }`;

const sub = ({ isActive }: { isActive: boolean }) =>
  `flex items-center gap-2.5 rounded-lg px-2.5 py-1.5 text-sm no-underline ${
    isActive ? "bg-soft font-semibold text-fg" : "text-muted hover:bg-soft hover:text-fg"
  }`;

/** Marca da URL; fora de /m/:slug, a última usada. Sem nenhuma, o grupo some. */
function brandSlug(pathname: string): string | null {
  const m = pathname.match(/^\/m\/([^/]+)/);
  return m ? decodeURIComponent(m[1]) : localStorage.getItem(LAST_BRAND_KEY);
}

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  const { pathname } = useLocation();
  const slug = brandSlug(pathname);
  const inBrand = pathname.startsWith("/m/");
  const [open, setOpen] = useState(inBrand);
  useEffect(() => {
    if (inBrand) setOpen(true);
  }, [inBrand]);

  return (
    <nav aria-label="Menu principal" className="flex h-full flex-col gap-1 px-3 py-4">
      {slug && (
        <div>
          <button
            type="button"
            onClick={() => setOpen((o) => !o)}
            aria-expanded={open}
            className="flex w-full items-center justify-between rounded-lg px-2.5 py-2 text-left text-sm font-semibold text-muted hover:bg-soft hover:text-fg"
          >
            Marca
            {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
          </button>
          {open && (
            <div className="mt-0.5 ml-3 flex flex-col gap-0.5 border-l border-line pl-2">
              <NavLink to={`/m/${slug}`} end className={sub} onClick={onNavigate}>
                <Film className="size-4" /> Conteúdos
              </NavLink>
              <NavLink to={`/m/${slug}/publicacoes`} className={sub} onClick={onNavigate}>
                <Send className="size-4" /> Publicações
              </NavLink>
            </div>
          )}
        </div>
      )}
      <NavLink to="/remote-assets" className={item} onClick={onNavigate}>
        <FolderOpen className="size-4" /> Remote assets
      </NavLink>
    </nav>
  );
}
