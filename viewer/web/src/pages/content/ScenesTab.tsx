import { useEffect } from "react";
import { useLocation } from "react-router-dom";
import { AnyMedia, Picture } from "../../components/media";
import { Empty, ErrorText, Facts, Status } from "../../components/ui";
import { clock, elapsed, kindOf, sceneNo, when } from "../../format";
import type { Scene } from "../../types";
import type { TabProps } from "./ContentPage";

export function ScenesTab({ content }: TabProps) {
  const { hash, key } = useLocation();

  // Rola até a âncora só quando ela é navegada, nunca a cada atualização.
  useEffect(() => {
    if (hash) document.getElementById(hash.slice(1))?.scrollIntoView({ block: "start" });
  }, [hash, key]);

  if (!content.scenes.length) return <Empty title="Sem cenas ainda" />;
  return (
    <ul className="scene-grid">
      {content.scenes.map((s) => (
        <SceneCard key={s.position} scene={s} />
      ))}
    </ul>
  );
}

function SceneCard({ scene: s }: { scene: Scene }) {
  const no = sceneNo(s.position);
  const previews = s.preview_urls.filter((u): u is string => u != null);
  const main = s.output_url ?? previews[Math.floor(previews.length / 2)] ?? null;
  // Sem render, a prévia principal já está em destaque: não repete se for a única.
  const strip = s.output_url || previews.length > 1 ? previews : [];

  return (
    <li id={`cena-${no}`} className="scene">
      <header>
        <h2>Cena {no}</h2>
        {s.chapter != null && <span className="meta">Capítulo {s.chapter}</span>}
        <Status status={s.status} />
      </header>
      <div className="scene-media">
        {main ? (
          <AnyMedia url={main} label={`Cena ${no}`} poster={s.thumb_url && kindOf(main) === "video" ? s.thumb_url : null} />
        ) : (
          <span className="cover-none">{s.in_progress ? "em produção" : "sem arquivo"}</span>
        )}
      </div>
      {strip.length > 0 && (
        <div className="previews" aria-label="Prévias">
          {strip.map((u, i) => (
            <Picture key={u} url={u} alt={`Prévia ${i + 1} da cena ${no}`} link />
          ))}
        </div>
      )}
      <Facts
        items={[
          ["Duração", clock(s.duration_ms)],
          ["Narração", s.has_narration ? `${s.word_count} palavras` : "sem"],
          ["Prévia em", elapsed(s.preview_ms)],
          ["Render em", elapsed(s.render_ms)],
          ...(s.approved_at ? [["Aprovada", when(s.approved_at)] as [string, string]] : []),
        ]}
      />
      <ErrorText>{s.error}</ErrorText>
    </li>
  );
}
