import { useEffect, useId } from "react";

interface Props {
  open: boolean;
  title: string;
  message: string;
  confirmLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Confirmação de exclusão. Esc e clique fora cancelam (exceto enquanto apaga). */
export function ConfirmDialog({ open, title, message, confirmLabel = "Excluir", busy = false, onConfirm, onCancel }: Props) {
  const titleId = useId();
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && !busy && onCancel();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [open, busy, onCancel]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4" role="alertdialog" aria-modal="true" aria-labelledby={titleId}>
      <div className="absolute inset-0 bg-black/50" onClick={busy ? undefined : onCancel} />
      <div className="panel relative w-full max-w-sm shadow-xl">
        <h2 id={titleId} className="font-display text-lg font-semibold">{title}</h2>
        <p className="meta mt-1">{message}</p>
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            className="min-h-10 rounded-lg border border-line px-4 text-sm font-semibold text-muted hover:bg-soft hover:text-fg disabled:opacity-50"
          >
            Cancelar
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="min-h-10 rounded-lg bg-bad px-4 text-sm font-semibold text-surface disabled:opacity-50"
          >
            {busy ? "Apagando…" : confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}
