import { useEffect } from "react";
import { useOutletContext } from "react-router-dom";
import { paths } from "../api";
import { Choice, Pager, useFilters } from "../components/filters";
import { PublicationRow } from "../components/PublicationRow";
import { Empty, Waiting } from "../components/ui";
import { PUB_STATUSES, STATUS } from "../format";
import { usePoll } from "../hooks";
import type { Brand, PublicationList } from "../types";

const LIMIT = 100;

export function PublicationsPage() {
  const brand = useOutletContext<Brand>();
  const { get, set, offset } = useFilters();
  const network = get("network");
  const status = get("status");
  const query = new URLSearchParams({ limit: String(LIMIT), offset: String(offset) });
  if (network) query.set("network", network);
  if (status) query.set("status", status);
  const { data, error, offline, stale } = usePoll<PublicationList>(paths.publications(brand.slug, query.toString()), (d) => d.any_in_progress);

  useEffect(() => {
    document.title = `Publicações · ${brand.name}`;
  }, [brand.name]);

  return (
    <main className="page">
      <div className="page-head">
        <h1>Publicações</h1>
        {data && <span className="count mono">{data.total}</span>}
      </div>
      <div className="toolbar">
        <Choice label="Rede" value={network} onChange={(v) => set("network", v)} options={[["youtube", "YouTube"], ["instagram", "Instagram"]]} />
        <select className="field" value={status} aria-label="Status" onChange={(e) => set("status", e.target.value)}>
          <option value="">Todos os status</option>
          {PUB_STATUSES.map((s) => (
            <option key={s} value={s}>{STATUS[s][0]}</option>
          ))}
        </select>
      </div>

      {!data ? (
        <Waiting offline={offline} error={error} />
      ) : !data.items.length ? (
        <Empty title="Nenhuma publicação aqui">{network || status ? "Ajuste os filtros." : "Publicações agendadas ou enviadas aparecem nesta fila."}</Empty>
      ) : (
        <div className={`queue${stale ? " is-stale" : ""}`}>
          <div className="queue-head" aria-hidden="true">
            <span />
            <span>Título</span>
            <span>Destino</span>
            <span>Agendamento</span>
            <span>Publicado</span>
            <span>Status</span>
          </div>
          <ul>
            {data.items.map((p) => (
              <PublicationRow key={`${p.network}-${p.uid}`} pub={p} slug={brand.slug} />
            ))}
          </ul>
        </div>
      )}
      {data && <Pager total={data.total} limit={LIMIT} offset={offset} onChange={(v) => set("offset", v)} />}
    </main>
  );
}
