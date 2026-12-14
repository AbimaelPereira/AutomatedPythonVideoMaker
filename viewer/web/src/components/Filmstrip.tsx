import { Link } from "react-router-dom";
import { clock, sceneNo, STATUS, type Tone } from "../format";
import type { Scene } from "../types";

const EDGE: Record<Tone, string> = {
  // a película é escura nos dois temas: cores fixas
  idle: "border-b-[#778094]", off: "border-b-[#778094]", ok: "border-b-[#3fbf7f]", wait: "border-b-[#e8b04a]", busy: "border-b-[#6aa5ff]", bad: "border-b-[#ff6b60]",
};

/** Linha do tempo como película: cada quadro tem a largura proporcional à duração da cena. */
export function Filmstrip({ scenes, base, current }: { scenes: Scene[]; base: string; current: number | null }) {
  if (!scenes.length) return null;
  const known = scenes.flatMap((s) => (s.duration_ms ? [s.duration_ms] : []));
  const average = known.length ? known.reduce((a, b) => a + b, 0) / known.length : 1;
  let start: number | null = 0;

  return (
    <nav className="overflow-x-auto rounded-md bg-stage px-1 [scrollbar-color:#4a5266_transparent] [scrollbar-width:thin] max-sm:[scrollbar-width:none]" aria-label="Linha do tempo das cenas">
      <ol className="sprockets relative flex w-max min-w-full gap-0.5 pt-[5px] pb-0.5">
        {scenes.map((s) => {
          const at: number | null = start;
          start = start == null || s.duration_ms == null ? null : start + s.duration_ms;
          const [label, tone] = STATUS[s.status];
          const title = `Cena ${sceneNo(s.position)} · ${label} · ${clock(s.duration_ms)} · começa em ${clock(at)}`;
          const busy = s.in_progress;
          return (
            <li key={s.position} className="w-0 min-w-9 shrink-0 basis-0" style={{ flexGrow: s.duration_ms ?? average }}>
              <Link
                to={{ pathname: `${base}/cenas`, hash: `#cena-${sceneNo(s.position)}` }}
                className={`relative block h-6 overflow-hidden rounded-[3px] border-b-[3px] -outline-offset-2 outline-white focus-visible:outline-white hover:brightness-110 ${
                  EDGE[busy ? "busy" : tone]
                } ${busy ? "rolling" : ""} ${tone === "bad" ? "bg-[#5a2a2c]" : "bg-[#343b4c]"} ${current === s.position ? "outline-2 outline-solid" : ""}`}
                aria-current={current === s.position ? "true" : undefined}
                aria-label={title}
                title={title}
              >
                {s.thumb_url && <span className="absolute inset-0 bg-[length:auto_100%] bg-center bg-repeat-x" style={{ backgroundImage: `url("${s.thumb_url}")` }} />}
                {!s.thumb_url && s.output_url && (
                  <video className="absolute inset-0 size-full object-cover" src={`${s.output_url}#t=0.5`} preload="metadata" muted playsInline tabIndex={-1} />
                )}
                <span className="absolute top-0.5 left-0.5 rounded-sm bg-black/75 px-[3px] py-0.5 font-mono text-[10px] leading-none font-semibold text-white">
                  {sceneNo(s.position)}
                </span>
              </Link>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
