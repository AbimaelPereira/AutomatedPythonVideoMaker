import { useCallback, useEffect } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { paths } from "../api";
import { Choice, Pager, SearchBox, useFilters } from "../components/filters";
import { Empty, ErrorText, ProgressBar, Status, Waiting } from "../components/ui";
import { clock, CONTENT_STATUSES, NETWORK, STATUS, TYPE, when, kindOf } from "../format";
import { usePoll } from "../hooks";
import type { Brand, ContentList, ContentListItem } from "../types";

const LIMIT = 50;

export function ContentListPage() {
  const brand = useOutletContext<Brand>();
  const { get, set, offset } = useFilters();
  const q = get("q");
  const status = get("status");
  const type = get("type");

  const query = new URLSearchParams({ limit: String(LIMIT), offset: String(offset) });
  if (q) query.set("q", q);
  if (status) query.set("status", status);
  if (type) query.set("type", type);
  const { data, error, offline, stale } = usePoll<ContentList>(paths.contents(brand.slug, query.toString()), (d) => d.any_in_progress);
  const search = useCallback((v: string) => set("q", v), [set]);

  useEffect(() => {
    document.title = `Conteúdos · ${brand.name}`;
  }, [brand.name]);

  return (
    <main className="page">
      <div className="page-head">
        <h1>Conteúdos</h1>
        {data && <span className="count mono">{data.total}</span>}
      </div>
      <div className="toolbar">
        <SearchBox value={q} onChange={search} label="Buscar por título ou UID" />
        <select className="field" value={status} aria-label="Status" onChange={(e) => set("status", e.target.value)}>
          <option value="">Todos os status</option>
          {CONTENT_STATUSES.map((s) => (
            <option key={s} value={s}>{STATUS[s][0]}</option>
          ))}
        </select>
        <Choice label="Tipo" value={type} onChange={(v) => set("type", v)} options={[["video", "Vídeos"], ["image", "Imagens"]]} />
      </div>

      {!data ? (
        <Waiting offline={offline} error={error} />
      ) : !data.items.length ? (
        <Empty title="Nenhum conteúdo aqui">{q || status || type ? "Ajuste a busca ou os filtros." : "Quando um conteúdo for criado, ele aparece sozinho."}</Empty>
      ) : (
        <ul className={`card-grid${stale ? " is-stale" : ""}`}>
          {data.items.map((c) => (
            <ContentCard key={c.uid} item={c} slug={brand.slug} />
          ))}
        </ul>
      )}
      {data && <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(v) => set("offset", v)} />}
    </main>
  );
}

function ContentCard({ item: c, slug }: { item: ContentListItem; slug: string }) {
  return (
    <li>
      <Link to={`/m/${slug}/c/${c.uid}/video`} className="card">
        <span className="cover">
          {!c.cover_url ? (
            <span className="cover-none">sem capa</span>
          ) : kindOf(c.cover_url) === "video" ? (
            <video src={`${c.cover_url}#t=0.5`} preload="metadata" muted playsInline />
          ) : (
            <img src={c.cover_url} alt="" loading="lazy" />
          )}
          {c.type === "video" && c.duration_ms != null && <span className="cover-chip mono">{clock(c.duration_ms)}</span>}
        </span>
        <span className="card-body">
          <strong className="card-title">{c.title || "Sem título"}</strong>
          <span className="meta">
            {TYPE[c.type]} · {c.scene_count} {c.scene_count === 1 ? "cena" : "cenas"}
            {c.children_count > 0 && ` · ${c.children_count} thumb${c.children_count > 1 ? "s" : ""}`}
          </span>
          <span className="meta mono">{when(c.created_at)}</span>
          <span className="chips">
            <Status status={c.status} />
            {c.publications.map((p, i) => (
              <Status key={`${p.network}-${i}`} status={p.status} prefix={NETWORK[p.network]} />
            ))}
          </span>
          {c.in_progress && <ProgressBar progress={c.progress} busy />}
          {c.status === "failed" && <ErrorText>{c.error && c.error.length > 120 ? `${c.error.slice(0, 120)}…` : c.error}</ErrorText>}
        </span>
      </Link>
    </li>
  );
}
