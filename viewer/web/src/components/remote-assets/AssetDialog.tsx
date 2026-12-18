import { useEffect, useId, useState, type FormEvent } from "react";
import { paths, send } from "../../api";
import type { RemoteAssetDetail, RemoteAssetItem } from "../../types";
import { errorText, slugify } from "./helpers";

interface Props {
  /** null = criar; com asset = editar (slug travado). */
  asset: RemoteAssetItem | null;
  onClose: () => void;
  onSaved: (slug: string) => void;
}

export function AssetDialog({ asset, onClose, onSaved }: Props) {
  const editing = asset !== null;
  const titleId = useId();
  const [name, setName] = useState(asset?.name ?? "");
  const [slug, setSlug] = useState(asset?.slug ?? "");
  const [slugTouched, setSlugTouched] = useState(editing);
  const [description, setDescription] = useState(asset?.description ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && !busy && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [busy, onClose]);

  function changeName(value: string) {
    setName(value);
    if (!slugTouched) setSlug(slugify(value));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError("Informe o nome.");
    setBusy(true);
    setError(null);
    try {
      const body = { name: name.trim(), description: description.trim() || null };
      const saved = editing
        ? await send<RemoteAssetDetail>("PATCH", paths.remoteAsset(asset.slug), body)
        : await send<RemoteAssetDetail>("POST", paths.remoteAssets(""), { slug, ...body });
      onSaved(saved.slug);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4" role="dialog" aria-modal="true" aria-labelledby={titleId}>
      <div className="absolute inset-0 bg-black/50" onClick={busy ? undefined : onClose} />
      <form onSubmit={submit} className="panel relative flex w-full max-w-md flex-col gap-4 shadow-xl">
        <h2 id={titleId} className="font-display text-lg font-semibold">
          {editing ? "Editar asset" : "Novo asset"}
        </h2>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          Nome
          <input className="control font-normal" value={name} onChange={(e) => changeName(e.target.value)} autoFocus required />
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          Slug
          <input
            className="control font-mono font-normal"
            value={slug}
            disabled={editing}
            onChange={(e) => {
              setSlugTouched(true);
              setSlug(e.target.value);
            }}
            placeholder="qa_teste"
          />
          <span className="meta font-normal">
            {editing ? "O slug não muda depois de criado." : "Só minúsculas, números e _ (ex.: qa_teste)."}
          </span>
        </label>
        <label className="flex flex-col gap-1.5 text-sm font-semibold">
          Descrição
          <textarea className="control min-h-20 font-normal" value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        {error && <p className="rounded-md bg-bad-bg px-3 py-2 text-sm text-bad" role="alert">{error}</p>}
        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="min-h-10 rounded-lg border border-line px-4 text-sm font-semibold text-muted hover:bg-soft hover:text-fg disabled:opacity-50"
          >
            Cancelar
          </button>
          <button type="submit" disabled={busy} className="min-h-10 rounded-lg bg-ink px-4 text-sm font-semibold text-on-accent disabled:opacity-50">
            {busy ? "Salvando…" : "Salvar"}
          </button>
        </div>
      </form>
    </div>
  );
}
