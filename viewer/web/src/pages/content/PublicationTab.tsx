import { Link } from "react-router-dom";
import { publicationTitle } from "../../components/PublicationRow";
import { Picture } from "../../components/media";
import { CopyButton, Empty, ErrorText, Facts, Status } from "../../components/ui";
import { MEDIA_TYPE, NETWORK, PRIVACY, when } from "../../format";
import type { Publication } from "../../types";
import type { TabProps } from "./ContentPage";

export function PublicationTab({ slug, content: c }: TabProps) {
  return (
    <>
      {!c.publications.length ? (
        <Empty title="Sem publicações">Este conteúdo ainda não foi agendado nem enviado.</Empty>
      ) : (
        <ul className="pubs">
          {c.publications.map((p) => (
            <PublicationCard key={`${p.network}-${p.uid}`} pub={p} />
          ))}
        </ul>
      )}
      {c.children.length > 0 && (
        <section className="group">
          <h2>Thumbnails</h2>
          <ul className="children children-wide">
            {c.children.map((ch) => (
              <li key={ch.uid}>
                <Link to={`/m/${slug}/c/${ch.uid}/video`}>
                  {ch.thumb_url ? <Picture url={ch.thumb_url} alt={ch.title || "Thumbnail"} /> : <span className="cover-none">sem imagem</span>}
                  <span>{ch.title || "Sem título"}</span>
                  <Status status={ch.status} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}

function PublicationCard({ pub: p }: { pub: Publication }) {
  const youtube = p.network === "youtube";
  return (
    <li className="panel pub">
      <header>
        <h2>
          {NETWORK[p.network]} <span className="meta">{p.account ?? "sem conta"}</span>
        </h2>
        <Status status={p.status} />
      </header>
      <div className="pub-body">
        {p.thumb_url && (
          <span className="pub-thumb">
            <Picture url={p.thumb_url} alt="Thumbnail da publicação" link />
          </span>
        )}
        <div className="pub-text">
          {youtube && <strong>{publicationTitle(p)}</strong>}
          {p.text ? <p>{p.text}</p> : <p className="meta">{youtube ? "Sem descrição." : "Sem legenda."}</p>}
          {p.tags && p.tags.length > 0 && (
            <span className="chips">
              {p.tags.map((t, i) => (
                <span key={`${t}-${i}`} className="tag tag-quiet">{t}</span>
              ))}
            </span>
          )}
          <span className="links">
            {p.external_url && <a href={p.external_url} target="_blank" rel="noreferrer">Abrir no {NETWORK[p.network]}</a>}
            {p.text && <CopyButton value={p.text} label={youtube ? "Descrição" : "Legenda"} />}
          </span>
        </div>
      </div>
      <Facts
        items={[
          ["Agendamento", when(p.scheduled_at)],
          ["Publicado", when(p.published_at)],
          ["Criado", when(p.created_at)],
          ["Aprovação", p.approval === "auto" ? "Automática" : "Manual"],
          youtube ? ["Visibilidade", p.privacy ? PRIVACY[p.privacy] : "—"] : ["Formato", p.media_type ? MEDIA_TYPE[p.media_type] : "—"],
          ...(youtube ? [["Para crianças", p.made_for_kids == null ? "—" : p.made_for_kids ? "Sim" : "Não"] as [string, string]] : []),
          ["Tentativas", p.attempts],
          ...(p.next_attempt_at ? [["Próxima tentativa", when(p.next_attempt_at)] as [string, string]] : []),
        ]}
      />
      <ErrorText>{p.error}</ErrorText>
    </li>
  );
}
