import { Link } from "react-router-dom";
import { clock, sceneNo, STATUS } from "../format";
import type { Scene } from "../types";

/** Linha do tempo como película: cada quadro tem a largura proporcional à duração da cena. */
export function Filmstrip({ scenes, base, current }: { scenes: Scene[]; base: string; current: number | null }) {
  if (!scenes.length) return null;
  const known = scenes.flatMap((s) => (s.duration_ms ? [s.duration_ms] : []));
  const average = known.length ? known.reduce((a, b) => a + b, 0) / known.length : 1;
  let start: number | null = 0;

  return (
    <nav className="filmstrip" aria-label="Linha do tempo das cenas">
      <ol>
        {scenes.map((s) => {
          const at: number | null = start;
          start = start == null || s.duration_ms == null ? null : start + s.duration_ms;
          const [label, tone] = STATUS[s.status];
          const title = `Cena ${sceneNo(s.position)} · ${label} · ${clock(s.duration_ms)}`;
          return (
            <li key={s.position} style={{ flexGrow: s.duration_ms ?? average }}>
              <Link
                to={{ pathname: `${base}/cenas`, hash: `#cena-${sceneNo(s.position)}` }}
                className={`frame tone-${s.in_progress ? "busy" : tone}`}
                aria-current={current === s.position ? "true" : undefined}
                aria-label={title}
                title={title}
              >
                {s.thumb_url && <span className="frame-art" style={{ backgroundImage: `url("${s.thumb_url}")` }} />}
                {!s.thumb_url && s.output_url && (
                  <video className="frame-art" src={`${s.output_url}#t=0.5`} preload="metadata" muted playsInline tabIndex={-1} />
                )}
                <span className="frame-no">{sceneNo(s.position)}</span>
              </Link>
              <span className="timecode" aria-hidden="true">{clock(at)}</span>
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
