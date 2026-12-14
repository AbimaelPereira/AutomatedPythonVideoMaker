import { useState, type ReactNode } from "react";
import { STATUS, type AnyStatus, type Tone } from "../format";
import type { Progress } from "../types";

const DOT: Record<Tone, string> = {
  idle: "bg-muted", ok: "bg-ok", wait: "bg-wait", busy: "bg-busy", bad: "bg-bad", off: "border-[1.5px] border-muted",
};

/** `compact`: no celular sobra só o ponto (o texto continua para leitor de tela). */
export function Status({ status, prefix, compact = false }: { status: AnyStatus; prefix?: string; compact?: boolean }) {
  const [label, tone] = STATUS[status] ?? [status, "idle" as Tone];
  return (
    <span className={`inline-flex items-center gap-1.5 text-[12.5px] font-semibold whitespace-nowrap ${tone === "bad" ? "text-bad" : ""}`} title={label}>
      <span className={`size-[7px] flex-none rounded-full ${DOT[tone]}`} />
      {prefix && <span className="text-muted">{prefix}:</span>}
      <span className={compact ? "max-sm:sr-only" : undefined}>{label}</span>
    </span>
  );
}

export function ProgressBar({ progress, busy }: { progress: Progress; busy: boolean }) {
  const { done, total } = progress;
  const pct = total ? Math.round((done / total) * 100) : 0;
  return (
    <span className="inline-flex min-w-28 items-center gap-2">
      <span className="h-1.5 min-w-14 flex-1 overflow-hidden rounded-full bg-line" role="progressbar" aria-valuemin={0} aria-valuemax={total} aria-valuenow={done} aria-label="Progresso">
        <span className={`block h-full bg-ink transition-[width] duration-500 ${busy ? "min-w-1.5 animate-pulse" : ""}`} style={{ width: `${pct}%` }} />
      </span>
      <span className="num">{done}/{total}</span>
    </span>
  );
}

export function CopyButton({ value, label, className = "" }: { value: string; label: ReactNode; className?: string }) {
  const [copied, setCopied] = useState<"ok" | "fail" | null>(null);
  return (
    <button
      type="button"
      className={`inline-flex max-w-full items-center gap-2 rounded-md border border-line px-2 py-0.5 text-[13px] hover:border-edge hover:bg-soft ${className}`}
      title={`Copiar ${value.length > 60 ? "" : value}`}
      onClick={() => {
        const show = (r: "ok" | "fail") => {
          setCopied(r);
          window.setTimeout(() => setCopied(null), 1400);
        };
        if (!navigator.clipboard) return show("fail");
        navigator.clipboard.writeText(value).then(() => show("ok"), () => show("fail"));
      }}
    >
      <span className="min-w-0 truncate">{label}</span>
      <span className="flex-none text-[11px] text-muted" aria-live="polite">
        {copied === "ok" ? "Copiado" : copied === "fail" ? "Não copiou" : "Copiar"}
      </span>
    </button>
  );
}

export function ErrorText({ children, className = "max-h-56 overflow-auto" }: { children: string | null; className?: string }) {
  return children ? (
    <pre className={`rounded-md bg-bad-bg px-2.5 py-2 font-mono text-xs/normal whitespace-pre-wrap text-bad wrap-anywhere ${className}`}>{children}</pre>
  ) : null;
}

export function Empty({ title, children, className = "" }: { title: string; children?: ReactNode; className?: string }) {
  return (
    <div className={`rounded-xl border border-dashed border-edge px-5 py-12 text-center ${className}`}>
      <strong className="font-display text-lg font-semibold">{title}</strong>
      {children && <p className="mt-1 text-muted">{children}</p>}
    </div>
  );
}

/** Só aparece antes da primeira resposta; depois o conteúdo nunca é trocado por isto. */
export function Waiting({ offline, error }: { offline: boolean; error: { message: string } | null }) {
  if (error) return <Empty title={error.message}>Confira o endereço ou volte à lista.</Empty>;
  if (offline) return <Empty title="Sem resposta do servidor">Confira se o viewer está rodando. Nova tentativa em 10 s.</Empty>;
  return <p className="py-12 text-center text-muted" role="status">Carregando…</p>;
}

export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[repeat(auto-fill,minmax(120px,1fr))] gap-x-3.5 gap-y-2.5">
      {items.map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs text-muted">{k}</dt>
          <dd className="font-semibold wrap-anywhere">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

export function PageTitle({ title, total }: { title: string; total?: number }) {
  return (
    <div className="mb-4 flex items-baseline gap-3">
      <h1 className="text-2xl font-bold sm:text-[32px]">{title}</h1>
      {total != null && <span className="num text-muted">{total}</span>}
    </div>
  );
}

export function Missing({ children }: { children: ReactNode }) {
  return <span className="font-mono text-xs text-[#8b93a3]">{children}</span>;
}
