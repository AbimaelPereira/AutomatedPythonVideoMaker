import { useEffect, useRef, useState } from "react";
import { paths } from "../../api";
import { Audio } from "../../components/media";
import { Empty, Facts, Waiting } from "../../components/ui";
import { clock, sceneNo } from "../../format";
import { useVersioned } from "../../hooks";
import type { Narration, NarrationScene } from "../../types";
import type { TabProps } from "./ContentPage";

export function NarrationTab({ slug, uid, content }: TabProps) {
  const { data, error, offline } = useVersioned<Narration>(paths.contentPart(slug, uid, "narration"), content.updated_at);
  if (!data) return <Waiting offline={offline} error={error} />;
  const sub = data.subtitle;

  return (
    <>
      <section className="panel">
        <h2 className="mb-2.5">Legenda</h2>
        {sub ? (
          <Facts
            items={[
              ["Exibição", sub.enabled ? "Queimada no vídeo" : "Desligada"],
              ["Estilo", sub.style === "karaoke" ? "Karaokê" : "Clássica"],
              ["Palavras por bloco", sub.max_words],
            ]}
          />
        ) : (
          <p className="meta">Sem configuração de legenda.</p>
        )}
      </section>
      {!data.scenes.length ? (
        <Empty title="Sem cenas ainda" />
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
          {data.scenes.map((s) => (
            <NarrationRow key={s.position} scene={s} />
          ))}
        </ul>
      )}
    </>
  );
}

/** Índice da palavra em curso; entre duas palavras, mantém a anterior. */
function wordAt(words: NarrationScene["words"], ms: number) {
  let found = -1;
  for (let i = 0; i < words.length && words[i].start_ms <= ms; i++) found = i;
  return found;
}

function NarrationRow({ scene: s }: { scene: NarrationScene }) {
  const audio = useRef<HTMLAudioElement>(null);
  const [active, setActive] = useState(-1);
  const words = useRef(s.words);
  words.current = s.words;

  // Eventos de mídia não borbulham: escuta na fase de captura, sobrevivendo à troca do <audio>.
  const box = useRef<HTMLLIElement>(null);
  useEffect(() => {
    const node = box.current!;
    let frame = 0;
    const update = () => {
      const el = audio.current;
      if (el) setActive(el.ended || (el.paused && el.currentTime === 0) ? -1 : wordAt(words.current, el.currentTime * 1000));
    };
    const loop = () => {
      update();
      frame = requestAnimationFrame(loop);
    };
    const play = () => {
      cancelAnimationFrame(frame);
      loop();
    };
    const stop = () => {
      cancelAnimationFrame(frame);
      update();
    };
    node.addEventListener("play", play, true);
    node.addEventListener("pause", stop, true);
    node.addEventListener("seeked", update, true);
    return () => {
      cancelAnimationFrame(frame);
      node.removeEventListener("play", play, true);
      node.removeEventListener("pause", stop, true);
      node.removeEventListener("seeked", update, true);
    };
  }, []);

  const seek = (ms: number) => {
    const el = audio.current;
    if (!el) return;
    el.currentTime = ms / 1000 + 0.001;
    void el.play().catch(() => {});
  };

  return (
    <li ref={box} className="grid grid-cols-1 gap-x-7 gap-y-3.5 p-4 min-[900px]:grid-cols-[300px_minmax(0,1fr)]">
      <div className="flex min-w-0 flex-col gap-2">
        <h2>Cena {sceneNo(s.position)}</h2>
        <span className="meta">
          {clock(s.duration_ms)}
          {s.timestamps_source && ` · tempos ${s.timestamps_source === "native" ? "da voz" : "do Whisper"}`}
        </span>
        {s.audio_url ? <Audio url={s.audio_url} label={`Narração da cena ${s.position}`} audioRef={audio} /> : <span className="meta">Sem áudio</span>}
      </div>
      <p className="max-w-[62ch] text-lg/[1.85] wrap-anywhere">
        {s.words.length ? (
          s.words.map((w, i) => (
            <span key={`${i}-${w.start_ms}`}>
              <button
                type="button"
                className={`rounded px-0.5 ${i === active ? "bg-accent text-on-accent" : "enabled:hover:bg-soft"}`} disabled={!s.audio_url} onClick={() => seek(w.start_ms)}>
                {w.word.trim()}
              </button>{" "}
            </span>
          ))
        ) : (
          s.text ?? <span className="meta">Cena sem narração.</span>
        )}
      </p>
    </li>
  );
}
