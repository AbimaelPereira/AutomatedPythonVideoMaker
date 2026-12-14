import { Link } from "react-router-dom";
import { Audio, Picture, Video } from "../../components/media";
import { Empty, ErrorText, Facts, Status } from "../../components/ui";
import { clock, JOB_TYPE, kindOf, PREVIEW_MODE, when } from "../../format";
import type { TabProps } from "./ContentPage";

export function VideoTab({ slug, content: c }: TabProps) {
  const url = c.output_url ?? c.video_url;
  const isImage = c.type === "image" || (url != null && kindOf(url) === "image");
  const ratio = c.output ? c.output.width / c.output.height : 9 / 16;

  return (
    <div className={url ? "video-layout" : "video-layout no-media"}>
      <div className="player" style={{ "--ratio": ratio } as React.CSSProperties}>
        {url ? (
          isImage ? <Picture url={url} alt={c.title || "Imagem final"} link /> : <Video url={url} label="Vídeo final" />
        ) : (
          <Empty title={c.in_progress ? "Ainda em produção" : "Arquivo indisponível"}>
            {c.in_progress ? "O player aparece aqui quando o arquivo ficar pronto." : "Não há saída no storage. Arquivos são limpos 24 h depois."}
          </Empty>
        )}
      </div>

      <div className="side">
        {c.error && (
          <section className="panel panel-bad">
            <h2>Erro</h2>
            <ErrorText>{c.error}</ErrorText>
          </section>
        )}
        {c.steps.length > 0 && (
          <section className="panel">
            <h2>Produção</h2>
            <ol className="steps">
              {c.steps.map((s) => (
                <li key={s.step} className={`step-${s.status}`}>
                  <span>{JOB_TYPE[s.step]}</span>
                  <span className="mono">{s.done}/{s.total}</span>
                  <Status status={s.status} />
                </li>
              ))}
            </ol>
          </section>
        )}
        <section className="panel">
          <h2>Saída</h2>
          <Facts
            items={[
              ["Proporção", c.output?.ratio ?? "—"],
              ["Dimensões", c.output ? `${c.output.width} × ${c.output.height}` : "—"],
              ["Qualidade", c.output?.quality ?? "—"],
              ["Duração", c.type === "video" ? clock(c.duration_ms) : "—"],
              ["Prévia", PREVIEW_MODE[c.preview_mode]],
              ["Criado", when(c.created_at)],
              ["Atualizado", when(c.updated_at)],
            ]}
          />
        </section>
        {c.audio_url && (
          <section className="panel">
            <h2>Áudio</h2>
            <Audio url={c.audio_url} label="Áudio do conteúdo" />
          </section>
        )}
        {(c.parent || c.children.length > 0) && (
          <section className="panel">
            <h2>{c.parent ? "Thumbnail de" : "Thumbnails"}</h2>
            {c.parent ? (
              <Link to={`/m/${slug}/c/${c.parent.uid}/video`}>{c.parent.title || c.parent.uid}</Link>
            ) : (
              <ul className="children">
                {c.children.map((ch) => (
                  <li key={ch.uid}>
                    <Link to={`/m/${slug}/c/${ch.uid}/video`}>
                      {ch.thumb_url ? <Picture url={ch.thumb_url} alt={ch.title || "Thumbnail"} /> : <span className="cover-none">sem imagem</span>}
                      <Status status={ch.status} />
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
