import { Link } from "react-router-dom";
import { publicationTitle } from "../../components/PublicationRow";
import { Picture } from "../../components/media";
import { CopyButton, Empty, ErrorText, Facts, Missing, Status } from "../../components/ui";
import { MEDIA_TYPE, NETWORK, PRIVACY, when } from "../../format";
import type { Publication } from "../../types";
import type { TabProps } from "./ContentPage";

export function PublicationTab({ slug, content: c }: TabProps) {
  return (
    <>
      {!c.publications.length ? (
        <Empty title="Sem publicações">Este conteúdo ainda não foi agendado nem enviado.</Empty>
      ) : (
        <ul className="space-y-4">
          {c.publications.map((p) => (
            <PublicationCard key={`${p.network}-${p.uid}`} pub={p} />
          ))}
        </ul>
      )}
      {c.children.length > 0 && (
        <section>
          <h2 className="mb-2.5">Thumbnails</h2>
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,220px),1fr))] gap-3">
            {c.children.map((ch) => (
              <li key={ch.uid}>
                <Link to={`/m/${slug}/c/${ch.uid}/video`} className="flex flex-col gap-1.5 no-underline [&_img]:aspect-video [&_img]:w-full [&_img]:rounded-md [&_img]:bg-stage [&_img]:object-contain">
                  {ch.thumb_url ? <Picture url={ch.thumb_url} alt={ch.title || "Thumbnail"} /> : <Missing>sem imagem</Missing>}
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
    <li className="panel flex flex-col gap-3.5">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h2>
          {NETWORK[p.network]} <span className="meta">{p.account ?? "sem conta"}</span>
        </h2>
        <Status status={p.status} />
      </header>
      <div className="flex flex-col items-start gap-4 sm:flex-row">
        {p.thumb_url && (
          <span className="w-full max-w-70 flex-none sm:w-50 [&_img]:w-full [&_img]:rounded-md">
            <Picture url={p.thumb_url} alt="Thumbnail da publicação" link />
          </span>
        )}
        <div className="flex min-w-0 flex-col gap-2 wrap-anywhere">
          {youtube && <strong>{publicationTitle(p)}</strong>}
          {p.text ? <p className="max-w-[70ch] whitespace-pre-wrap">{p.text}</p> : <p className="meta">{youtube ? "Sem descrição." : "Sem legenda."}</p>}
          {p.tags && p.tags.length > 0 && (
            <span className="flex flex-wrap gap-1.5">
              {p.tags.map((t, i) => (
                <span key={`${t}-${i}`} className="rounded border border-line bg-soft px-1.5 py-1 font-mono text-[11px] leading-none font-semibold">{t}</span>
              ))}
            </span>
          )}
          <span className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-[13px]">
            {p.external_url && <a href={p.external_url} target="_blank" rel="noreferrer" className="link">Abrir no {NETWORK[p.network]}</a>}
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
