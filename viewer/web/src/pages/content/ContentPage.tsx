import { useEffect, useLayoutEffect, useRef } from "react";
import { Link, NavLink, Navigate, useLocation, useOutletContext, useParams } from "react-router-dom";
import { paths } from "../../api";
import { Filmstrip } from "../../components/Filmstrip";
import { CopyButton, ProgressBar, Status, Waiting } from "../../components/ui";
import { clock, TYPE } from "../../format";
import { usePoll } from "../../hooks";
import type { Brand, ContentDetail } from "../../types";
import { AssetsTab } from "./AssetsTab";
import { JobsTab } from "./JobsTab";
import { JsonTab } from "./JsonTab";
import { NarrationTab } from "./NarrationTab";
import { PublicationTab } from "./PublicationTab";
import { ScenesTab } from "./ScenesTab";
import { VideoTab } from "./VideoTab";

const TABS = [
  ["video", "Vídeo"],
  ["cenas", "Cenas"],
  ["narracao", "Narração"],
  ["assets", "Assets"],
  ["json", "JSON"],
  ["publicacao", "Publicação"],
  ["jobs", "Jobs"],
] as const;

export interface TabProps {
  slug: string;
  uid: string;
  content: ContentDetail;
}

const busy = (d: ContentDetail) => d.in_progress || d.children.some((c) => c.in_progress) || d.publications.some((p) => p.in_progress);

export function ContentPage() {
  const { uid = "" } = useParams();
  return <Content key={uid} uid={uid} />;
}

function Content({ uid }: { uid: string }) {
  const brand = useOutletContext<Brand>();
  const { tab = "video" } = useParams();
  const { hash } = useLocation();
  const { data: c, error, offline } = usePoll<ContentDetail>(paths.content(brand.slug, uid), busy);
  const headRef = useRef<HTMLDivElement>(null);
  const tabsRef = useRef<HTMLElement>(null);
  const base = `/m/${brand.slug}/c/${uid}`;

  useEffect(() => {
    if (c) document.title = `${c.title || "Sem título"} · ${brand.name}`;
  }, [c?.title, brand.name]);

  // Altura do cabeçalho fixo, para âncoras não ficarem escondidas atrás dele.
  useLayoutEffect(() => {
    const el = headRef.current;
    if (!el) return;
    const observer = new ResizeObserver(() => document.documentElement.style.setProperty("--head-h", `${el.offsetHeight}px`));
    observer.observe(el);
    return () => observer.disconnect();
  }, [c != null]);

  // No celular as abas rolam de lado: mantém a atual visível sem mexer na rolagem da página.
  useEffect(() => {
    const nav = tabsRef.current;
    const active = nav?.querySelector<HTMLElement>('[aria-current="page"]');
    if (nav && active) nav.scrollLeft = active.offsetLeft - (nav.clientWidth - active.offsetWidth) / 2;
  }, [tab, c != null]);

  if (!TABS.some(([id]) => id === tab)) return <Navigate to={`${base}/video`} replace />;
  if (!c) {
    return (
      <main className="page">
        <Waiting offline={offline} error={error} />
        <p><Link to={`/m/${brand.slug}`}>Voltar aos conteúdos</Link></p>
      </main>
    );
  }

  const current = tab === "cenas" ? Number(/^#cena-(\d+)$/.exec(hash)?.[1]) || null : null;
  const props: TabProps = { slug: brand.slug, uid, content: c };

  return (
    <>
      <div className="content-head" ref={headRef}>
        <div className="content-head-in">
          <div className="title-row">
            <Link to={`/m/${brand.slug}`} className="back" aria-label="Voltar aos conteúdos" title="Voltar aos conteúdos">←</Link>
            <h1>{c.title || "Sem título"}</h1>
          </div>
          <div className="head-meta">
            <Status status={c.status} />
            <span className="meta">
              {TYPE[c.type]}
              {c.duration_ms != null && c.type === "video" && ` · ${clock(c.duration_ms)}`}
            </span>
            <ProgressBar progress={c.progress} busy={c.in_progress} />
            <CopyButton value={c.uid} label={<span className="mono">{c.uid}</span>} className="uid" />
          </div>
          <Filmstrip scenes={c.scenes} base={base} current={current} />
          <nav className="tabs" aria-label="Partes do conteúdo" ref={tabsRef}>
            {TABS.map(([id, label]) => (
              <NavLink key={id} to={`${base}/${id}`}>
                {label}
              </NavLink>
            ))}
          </nav>
        </div>
      </div>
      <main className="page content-body">
        {tab === "video" && <VideoTab {...props} />}
        {tab === "cenas" && <ScenesTab {...props} />}
        {tab === "narracao" && <NarrationTab {...props} />}
        {tab === "assets" && <AssetsTab {...props} />}
        {tab === "json" && <JsonTab {...props} />}
        {tab === "publicacao" && <PublicationTab {...props} />}
        {tab === "jobs" && <JobsTab {...props} />}
      </main>
    </>
  );
}
