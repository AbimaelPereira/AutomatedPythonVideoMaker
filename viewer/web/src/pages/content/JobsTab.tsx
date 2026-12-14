import { Empty, ErrorText, Status } from "../../components/ui";
import { elapsed, JOB_TYPE, sceneNo, when } from "../../format";
import type { TabProps } from "./ContentPage";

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
        <ul className="jobs">
          <li className="job job-head" aria-hidden="true">
            <span>Tipo</span>
            <span>Cena</span>
            <span>Status</span>
            <span>Tentativas</span>
            <span>Início</span>
            <span>Fim</span>
            <span>Duração</span>
          </li>
          {c.jobs.map((j) => (
            <li key={j.id} className="job">
              <strong>{JOB_TYPE[j.type]}</strong>
              <span data-label="Cena" className="mono">{j.scene_position == null ? "—" : sceneNo(j.scene_position)}</span>
              <span><Status status={j.status} /></span>
              <span data-label="Tentativas" className="mono">{j.attempts}</span>
              <span data-label="Início" className="mono">{when(j.started_at)}</span>
              <span data-label="Fim" className="mono">{when(j.finished_at)}</span>
              <span data-label="Duração" className="mono">{elapsed(j.duration_ms)}</span>
              {j.error && (
                <span className="job-error">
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
