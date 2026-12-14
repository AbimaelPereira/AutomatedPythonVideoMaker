import { Link } from "react-router-dom";
import { mediaSrc } from "../api";
import { NETWORK, when } from "../format";
import type { Publication } from "../types";
import { ErrorText, Status } from "./ui";

export function publicationTitle(p: Publication) {
  return p.title || p.text?.split("\n")[0] || p.content_title || "Sem título";
}

export function PublicationRow({ pub: p, slug }: { pub: Publication; slug: string }) {
  return (
    <li className="queue-row">
      <span className="queue-thumb">{p.thumb_url && <img src={mediaSrc(p.thumb_url)} alt="" loading="lazy" />}</span>
      <span className="queue-title">
        <strong>{publicationTitle(p)}</strong>
        <span className="links">
          {p.content_uid ? (
            <Link to={`/m/${slug}/c/${p.content_uid}/publicacao`}>Ver conteúdo</Link>
          ) : (
            p.imported && <span className="meta">Importado do canal</span>
          )}
          {p.external_url && (
            <a href={p.external_url} target="_blank" rel="noreferrer">Abrir no {NETWORK[p.network]}</a>
          )}
        </span>
      </span>
      <span className="queue-cell" data-label="Destino">
        <span>{NETWORK[p.network]}<span className="meta block">{p.account ?? "sem conta"}</span></span>
      </span>
      <span className="queue-cell mono" data-label="Agendamento">{when(p.scheduled_at)}</span>
      <span className="queue-cell mono" data-label="Publicado">{when(p.published_at)}</span>
      <span className="queue-status">
        <Status status={p.status} />
      </span>
      {(p.error || p.next_attempt_at) && (
        <span className="queue-error">
          {p.next_attempt_at && <span className="meta">Tentativa {p.attempts}. Próxima em {when(p.next_attempt_at)}.</span>}
          <ErrorText>{p.error}</ErrorText>
        </span>
      )}
    </li>
  );
}
