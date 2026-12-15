import { useCallback, useEffect } from "react";
import { Link, useOutletContext } from "react-router-dom";
import { paths } from "../api";
import { Choice, Pager, SearchBox, useFilters } from "../components/filters";
import { Empty, ErrorText, Missing, PageTitle, ProgressBar, Status, Waiting } from "../components/ui";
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
      <PageTitle title="Conteúdos" total={data?.total} />
      <div className="mb-5 flex flex-wrap gap-2.5">
        <SearchBox value={q} onChange={search} label="Buscar por título ou UID" />
        <select className="control" value={status} aria-label="Status" onChange={(e) => set("status", e.target.value)}>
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
        <ul
          className={`grid grid-cols-2 gap-2.5 sm:grid-cols-[repeat(auto-fill,minmax(215px,1fr))] sm:gap-4 ${stale ? "opacity-55 transition-opacity delay-200" : ""}`}
        >
          {data.items.map((c) => (
            <ContentCard key={c.uid} item={c} slug={c.brand_slug ?? brand.slug} />
          ))}
        </ul>
      )}
      {data && <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(v) => set("offset", v)} />}
    </main>
  );
}

function ContentCard({ item: c, slug }: { item: ContentListItem; slug: string }) {
  return (
    <li className="min-w-0">
      <Link
        to={`/m/${slug}/c/${c.uid}/video`}
        className="flex h-full flex-col overflow-hidden rounded-xl border border-line bg-surface no-underline transition hover:-translate-y-0.5 hover:border-edge hover:shadow-lg"
      >
        <span className="relative grid aspect-[4/5] place-items-center bg-stage">
          {!c.cover_url ? (
            <Missing>sem capa</Missing>
          ) : kindOf(c.cover_url) === "video" ? (
            <video src={`${c.cover_url}#t=0.5`} preload="metadata" muted playsInline className="absolute inset-0 size-full object-contain" />
          ) : (
            <img src={c.cover_url} alt="" loading="lazy" className="absolute inset-0 size-full object-contain" />
          )}
          {c.type === "video" && c.duration_ms != null && (
            <span className="num absolute right-2 bottom-2 rounded bg-black/80 px-1.5 py-px text-white">{clock(c.duration_ms)}</span>
          )}
        </span>
        <span className="flex min-w-0 flex-col gap-1 p-2.5 sm:p-3">
          <strong className="line-clamp-2 leading-snug font-semibold wrap-anywhere">{c.title || "Sem título"}</strong>
          <span className="meta">
            {TYPE[c.type]} · {c.scene_count} {c.scene_count === 1 ? "cena" : "cenas"}
            {c.children_count > 0 && ` · ${c.children_count} thumb${c.children_count > 1 ? "s" : ""}`}
          </span>
          <span className="num text-muted">{when(c.created_at)}</span>
          <span className="mt-1 flex flex-wrap gap-x-3 gap-y-1">
            <Status status={c.status} />
            {c.publications.map((p, i) => (
              <Status key={`${p.network}-${i}`} status={p.status} prefix={NETWORK[p.network]} />
            ))}
          </span>
          {c.in_progress && <ProgressBar progress={c.progress} busy />}
          {c.status === "failed" && (
            <ErrorText className="max-h-16 overflow-hidden">{c.error && c.error.length > 120 ? `${c.error.slice(0, 120)}…` : c.error}</ErrorText>
          )}
        </span>
      </Link>
    </li>
  );
}
