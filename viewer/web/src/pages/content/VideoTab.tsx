import { Link } from "react-router-dom";
import { Audio, Picture, Video } from "../../components/media";
import { Empty, ErrorText, Facts, Missing, Status } from "../../components/ui";
import { clock, JOB_TYPE, kindOf, PREVIEW_MODE, when } from "../../format";
import type { TabProps } from "./ContentPage";

const STEP_EDGE = { pending: "border-l-line", running: "border-l-busy", done: "border-l-ok", failed: "border-l-bad" };

export function VideoTab({ slug, content: c }: TabProps) {
  const url = c.output_url ?? c.video_url;
  const isImage = c.type === "image" || (url != null && kindOf(url) === "image");
  const ratio = c.output ? c.output.width / c.output.height : 9 / 16;

  return (
    <div className="grid grid-cols-1 items-start gap-5 min-[900px]:grid-cols-[auto_minmax(0,1fr)]">
      <div
        className="mx-auto w-[min(100%,calc(var(--h)*var(--ratio)))] [--h:min(68vh,720px)] min-[900px]:w-[min(calc(var(--h)*var(--ratio)),640px)] min-[900px]:min-w-60 [&_img]:aspect-(--ratio) [&_img]:w-full [&_img]:rounded-xl [&_img]:bg-stage [&_img]:object-contain [&_video]:aspect-(--ratio) [&_video]:w-full [&_video]:rounded-xl [&_video]:bg-stage [&_video]:object-contain"
        style={{ "--ratio": ratio } as React.CSSProperties}
      >
        {url ? (
          isImage ? <Picture url={url} alt={c.title || "Imagem final"} link /> : <Video url={url} label="Vídeo final" />
        ) : (
          <Empty title={c.in_progress ? "Ainda em produção" : "Arquivo indisponível"} className="flex aspect-(--ratio) flex-col justify-center">
            {c.in_progress ? "O player aparece aqui quando o arquivo ficar pronto." : "Não há saída no storage. Arquivos são limpos 24 h depois."}
          </Empty>
        )}
      </div>

      <div className={`flex min-w-0 flex-col gap-4 ${url ? "" : "max-[900px]:order-first"}`}>
        {c.error && (
          <section className="panel border-bad-line">
            <h2 className="mb-2.5">Erro</h2>
            <ErrorText>{c.error}</ErrorText>
          </section>
        )}
        {c.steps.length > 0 && (
          <section className="panel">
            <h2 className="mb-2.5">Produção</h2>
            <ol className="divide-y divide-line">
              {c.steps.map((s) => (
                <li
                  key={s.step}
                  className={`grid grid-cols-[minmax(0,1fr)_auto_auto] items-center gap-3 border-l-[3px] py-1.5 pl-3 sm:grid-cols-[minmax(0,1fr)_auto_110px] ${STEP_EDGE[s.status]}`}
                >
                  <span>{JOB_TYPE[s.step]}</span>
                  <span className="num">{s.done}/{s.total}</span>
                  <Status status={s.status} />
                </li>
              ))}
            </ol>
          </section>
        )}
        <section className="panel">
          <h2 className="mb-2.5">Saída</h2>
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
            <h2 className="mb-2.5">Áudio</h2>
            <Audio url={c.audio_url} label="Áudio do conteúdo" />
          </section>
        )}
        {(c.parent || c.children.length > 0) && (
          <section className="panel">
            <h2 className="mb-2.5">{c.parent ? "Thumbnail de" : "Thumbnails"}</h2>
            {c.parent ? (
              <Link to={`/m/${slug}/c/${c.parent.uid}/video`} className="link">{c.parent.title || c.parent.uid}</Link>
            ) : (
              <ul className="grid grid-cols-[repeat(auto-fill,minmax(140px,1fr))] gap-3">
                {c.children.map((ch) => (
                  <li key={ch.uid}>
                    <Link to={`/m/${slug}/c/${ch.uid}/video`} className="flex flex-col gap-1.5 no-underline [&_img]:aspect-video [&_img]:w-full [&_img]:rounded-md [&_img]:bg-stage [&_img]:object-contain">
                      {ch.thumb_url ? <Picture url={ch.thumb_url} alt={ch.title || "Thumbnail"} /> : <Missing>sem imagem</Missing>}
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
