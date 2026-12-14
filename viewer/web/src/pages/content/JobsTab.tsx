import { Empty, ErrorText, Status } from "../../components/ui";
import { elapsed, JOB_TYPE, sceneNo, when } from "../../format";
import type { TabProps } from "./ContentPage";

const ROW = "grid grid-cols-[1.6fr_0.5fr_1.1fr_0.8fr_1.1fr_1.1fr_0.8fr] items-center gap-x-3 gap-y-1.5 px-4 py-2.5 max-[900px]:grid-cols-3 max-[900px]:items-start";
const LABELED =
  "max-[900px]:before:block max-[900px]:before:font-sans max-[900px]:before:text-xs max-[900px]:before:text-muted max-[900px]:before:content-[attr(data-label)]";

export function JobsTab({ content: c }: TabProps) {
  return (
    <>
      <p className="meta">
        {c.jobs.length} {c.jobs.length === 1 ? "job vigente" : "jobs vigentes"}
        {c.superseded_jobs > 0 && ` · ${c.superseded_jobs} substituído${c.superseded_jobs > 1 ? "s" : ""}`}
      </p>
      {!c.jobs.length ? (
        <Empty title="Sem jobs" />
      ) : (
        <ul className="mt-2 divide-y divide-line rounded-xl border border-line bg-surface">
          <li className={`${ROW} text-[12.5px] text-muted max-[900px]:hidden`} aria-hidden="true">
            <span>Tipo</span>
            <span>Cena</span>
            <span>Status</span>
            <span>Tentativas</span>
            <span>Início</span>
            <span>Fim</span>
            <span>Duração</span>
          </li>
          {c.jobs.map((j) => (
            <li key={j.id} className={ROW}>
              <strong className="font-semibold max-[900px]:col-span-2">{JOB_TYPE[j.type]}</strong>
              <span data-label="Cena" className={`num ${LABELED}`}>{j.scene_position == null ? "—" : sceneNo(j.scene_position)}</span>
              <span><Status status={j.status} /></span>
              <span data-label="Tentativas" className={`num ${LABELED}`}>{j.attempts}</span>
              <span data-label="Início" className={`num ${LABELED}`}>{when(j.started_at)}</span>
              <span data-label="Fim" className={`num ${LABELED}`}>{when(j.finished_at)}</span>
              <span data-label="Duração" className={`num ${LABELED}`}>{elapsed(j.duration_ms)}</span>
              {j.error && (
                <span className="col-span-full">
                  <ErrorText>{j.error}</ErrorText>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
