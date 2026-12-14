import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";

/** Filtros e página vivem na query string. */
export function useFilters() {
  const [params, setParams] = useSearchParams();
  const set = (key: string, value: string) => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        if (value) next.set(key, value);
        else next.delete(key);
        if (key !== "offset") next.delete("offset");
        return next;
      },
      { replace: key === "q" },
    );
  };
  const offset = Math.max(0, Number(params.get("offset")) || 0);
  return { get: (k: string) => params.get(k) ?? "", set, offset };
}

export function SearchBox({ value, onChange, label }: { value: string; onChange: (v: string) => void; label: string }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  useEffect(() => {
    if (text === value) return;
    const t = window.setTimeout(() => onChange(text), 300);
    return () => window.clearTimeout(t);
  }, [text, value, onChange]);
  return <input type="search" className="control min-w-0 flex-[1_1_240px]" value={text} placeholder={label} aria-label={label} onChange={(e) => setText(e.target.value)} />;
}

export function Choice({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <div className="flex gap-0.5 rounded-lg border border-line bg-surface p-[3px]" role="group" aria-label={label}>
      {[["", "Todos"] as [string, string], ...options].map(([v, text]) => (
        <button
          key={v}
          type="button"
          className="rounded-md px-2.5 py-[3px] hover:bg-soft aria-pressed:bg-fg aria-pressed:text-surface sm:px-3"
          aria-pressed={value === v} onClick={() => onChange(v)}>
          {text}
        </button>
      ))}
    </div>
  );
}

export function Pager({ total, limit, offset, onChange }: { total: number; limit: number; offset: number; onChange: (v: string) => void }) {
  if (total <= limit && offset === 0) return null;
  return (
    <nav className="mt-7 flex flex-wrap items-center justify-center gap-3.5" aria-label="Paginação">
      <button type="button" className="control disabled:opacity-45" disabled={offset === 0} onClick={() => onChange(offset - limit > 0 ? String(offset - limit) : "")}>
        Anteriores
      </button>
      <span className="num">
        {total ? offset + 1 : 0}–{Math.min(offset + limit, total)} de {total}
      </span>
      <button type="button" className="control disabled:opacity-45" disabled={offset + limit >= total} onClick={() => onChange(String(offset + limit))}>
        Próximos
      </button>
    </nav>
  );
}
