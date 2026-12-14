import { useState, type ReactNode } from "react";
import { STATUS, type AnyStatus } from "../format";
import type { Progress } from "../types";

export function Status({ status, prefix }: { status: AnyStatus; prefix?: string }) {
  const [label, tone] = STATUS[status] ?? [status, "idle"];
  return (
    <span className={`status tone-${tone}`}>
      {prefix && <b>{prefix}</b>}
      {label}
    </span>
  );
}

export function ProgressBar({ progress, busy }: { progress: Progress; busy: boolean }) {
  const { done, total } = progress;
  const pct = total ? Math.round((done / total) * 100) : 0;
  return (
    <span className={`progress${busy ? " is-busy" : ""}`}>
      <span className="progress-track" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-label="Progresso">
        <span style={{ width: `${pct}%` }} />
      </span>
      <span className="mono">{done}/{total}</span>
    </span>
  );
}

export function CopyButton({ value, label, className = "" }: { value: string; label: ReactNode; className?: string }) {
  const [copied, setCopied] = useState<"ok" | "fail" | null>(null);
  return (
    <button
      type="button"
      className={`copy ${className}`}
      title="Copiar"
      onClick={() => {
        const show = (r: "ok" | "fail") => {
          setCopied(r);
          window.setTimeout(() => setCopied(null), 1400);
        };
        if (!navigator.clipboard) return show("fail");
        navigator.clipboard.writeText(value).then(() => show("ok"), () => show("fail"));
      }}
    >
      <span>{label}</span>
      <span className="copy-state" aria-live="polite">{copied === "ok" ? "Copiado" : copied === "fail" ? "Não copiou" : "Copiar"}</span>
    </button>
  );
}

export function ErrorText({ children }: { children: string | null }) {
  return children ? <pre className="error-text">{children}</pre> : null;
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <strong>{title}</strong>
      {children && <p>{children}</p>}
    </div>
  );
}

/** Só aparece antes da primeira resposta; depois o conteúdo nunca é trocado por isto. */
export function Waiting({ offline, error }: { offline: boolean; error: { message: string } | null }) {
  if (error) return <Empty title={error.message}>Confira o endereço ou volte à lista.</Empty>;
  if (offline) return <Empty title="Sem resposta do servidor">Confira se o viewer está rodando. Nova tentativa em 10 s.</Empty>;
  return <p className="waiting" role="status">Carregando…</p>;
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="facts">
      {items.map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  );
}
