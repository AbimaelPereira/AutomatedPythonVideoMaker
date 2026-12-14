import { Link } from "react-router-dom";
import { NETWORK, when } from "../format";
import type { Publication } from "../types";
import { ErrorText, Status } from "./ui";

export const QUEUE_GRID =
  "grid grid-cols-[56px_minmax(0,2.4fr)_minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1.1fr)] gap-x-3.5 gap-y-1 max-[900px]:grid-cols-[56px_minmax(0,1fr)_minmax(0,1fr)]";
const CELL =
  "min-w-0 wrap-anywhere max-[900px]:before:block max-[900px]:before:font-sans max-[900px]:before:text-xs max-[900px]:before:text-muted max-[900px]:before:content-[attr(data-label)]";

export function publicationTitle(p: Publication) {
  return p.title || p.text?.split("\n")[0] || p.content_title || "Sem título";
}

export function PublicationRow({ pub: p, slug }: { pub: Publication; slug: string }) {
  return (
    <li className={`${QUEUE_GRID} items-center px-4 py-3 max-[900px]:items-start`}>
      <span className="block size-14 overflow-hidden rounded-md bg-stage max-[900px]:row-span-4">
        {p.thumb_url && <img src={p.thumb_url} alt="" loading="lazy" className="size-full object-cover" />}
      </span>
      <span className="min-w-0 wrap-anywhere max-[900px]:col-span-2">
        <strong className="block leading-snug font-semibold">{publicationTitle(p)}</strong>
        <span className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-[13px]">
          {p.content_uid ? (
            <Link to={`/m/${slug}/c/${p.content_uid}/publicacao`} className="link">Ver conteúdo</Link>
          ) : (
            p.imported && <span className="meta">Importado do canal</span>
          )}
          {p.external_url && (
            <a href={p.external_url} target="_blank" rel="noreferrer" className="link">Abrir no {NETWORK[p.network]}</a>
          )}
        </span>
      </span>
      <span className={CELL} data-label="Destino">
        <span>{NETWORK[p.network]}<span className="meta block">{p.account ?? "sem conta"}</span></span>
      </span>
      <span className={`${CELL} num`} data-label="Agendamento">{when(p.scheduled_at)}</span>
      <span className={`${CELL} num`} data-label="Publicado">{when(p.published_at)}</span>
      <span className="max-[900px]:col-span-2">
        <Status status={p.status} />
      </span>
      {(p.error || p.next_attempt_at) && (
        <span className="col-start-2 col-end-[-1] flex flex-col gap-1">
          {p.next_attempt_at && <span className="meta">Tentativa {p.attempts}. Próxima em {when(p.next_attempt_at)}.</span>}
          <ErrorText>{p.error}</ErrorText>
        </span>
      )}
    </li>
  );
}
