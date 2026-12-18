import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { LayoutGrid, List, Pencil, Plus, Trash2 } from "lucide-react";
import { getJson, paths, send } from "../../api";
import { AssetDialog } from "../../components/remote-assets/AssetDialog";
import { errorText } from "../../components/remote-assets/helpers";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { Empty, PageTitle } from "../../components/ui";
import { TopBar } from "../../components/TopBar";
import type { RemoteAssetItem } from "../../types";

type Filtro = "all" | "no_valid" | "empty";
type View = "table" | "grid";

const FILTROS: { key: Filtro; label: string }[] = [
  { key: "all", label: "Todos" },
  { key: "no_valid", label: "Sem válidas" },
  { key: "empty", label: "Vazios" },
];

const chip = (active: boolean) =>
  `min-h-9 rounded-lg px-3 text-xs font-semibold whitespace-nowrap ${
    active ? "bg-ink text-on-accent" : "border border-line text-muted hover:bg-soft hover:text-fg"
  }`;

export function RemoteAssetsPage() {
  const [search, setSearch] = useState("");
  const [q, setQ] = useState("");
  const [filtro, setFiltro] = useState<Filtro>("all");
  const [view, setView] = useState<View>("table");
  const [items, setItems] = useState<RemoteAssetItem[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [dialog, setDialog] = useState<{ asset: RemoteAssetItem | null } | null>(null);
  const [removing, setRemoving] = useState<RemoteAssetItem | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  // busca no servidor, com pausa de 300 ms na digitação
  useEffect(() => {
    const t = window.setTimeout(() => setQ(search.trim()), 300);
    return () => window.clearTimeout(t);
  }, [search]);

  useEffect(() => {
    const ctrl = new AbortController();
    getJson<RemoteAssetItem[]>(paths.remoteAssets(q), ctrl.signal)
      .then((d) => {
        setItems(d);
        setLoadError(null);
      })
      .catch((e) => !ctrl.signal.aborted && setLoadError(errorText(e)));
    return () => ctrl.abort();
  }, [q, reload]);

  async function remove() {
    if (!removing) return;
    setBusy(true);
    setActionError(null);
    try {
      await send("DELETE", paths.remoteAsset(removing.slug));
      setRemoving(null);
      setReload((r) => r + 1);
    } catch (e) {
      setActionError(errorText(e));
      setRemoving(null);
    } finally {
      setBusy(false);
    }
  }

  const visible = (items ?? []).filter((a) => {
    if (filtro === "empty") return a.media_count === 0;
    if (filtro === "no_valid") return a.media_valid === 0;
    return true;
  });

  return (
    <>
      <TopBar sticky />
      <main className="page-full">
        <PageTitle title="Remote assets" total={items?.length} />

        <ConfirmDialog
          open={removing !== null}
          title="Excluir asset"
          message={`"${removing?.name ?? ""}" e todas as suas mídias serão removidos permanentemente.`}
          busy={busy}
          onConfirm={remove}
          onCancel={() => setRemoving(null)}
        />
        {dialog && (
          <AssetDialog
            asset={dialog.asset}
            onClose={() => setDialog(null)}
            onSaved={() => {
              setDialog(null);
              setReload((r) => r + 1);
            }}
          />
        )}

        <div className="mb-5 flex flex-col gap-3">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <input
              type="search"
              className="control w-full sm:w-80"
              placeholder="Buscar por nome ou slug…"
              aria-label="Buscar remote assets"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <div className="flex items-center gap-2">
              <div className="flex gap-1 rounded-lg border border-line p-0.5" role="group" aria-label="Visualização">
                <button type="button" className={`grid size-8 place-items-center rounded-md ${view === "table" ? "bg-soft text-fg" : "text-muted hover:text-fg"}`} onClick={() => setView("table")} aria-pressed={view === "table"} aria-label="Tabela" title="Tabela">
                  <List className="size-4" />
                </button>
                <button type="button" className={`grid size-8 place-items-center rounded-md ${view === "grid" ? "bg-soft text-fg" : "text-muted hover:text-fg"}`} onClick={() => setView("grid")} aria-pressed={view === "grid"} aria-label="Grade" title="Grade">
                  <LayoutGrid className="size-4" />
                </button>
              </div>
              <button type="button" onClick={() => setDialog({ asset: null })} className="flex min-h-10 items-center gap-1.5 rounded-lg bg-ink px-4 text-sm font-semibold text-on-accent">
                <Plus className="size-4" /> Novo asset
              </button>
            </div>
          </div>
          <div className="flex gap-2 overflow-x-auto">
            {FILTROS.map((f) => (
              <button key={f.key} type="button" className={chip(filtro === f.key)} onClick={() => setFiltro(f.key)} aria-pressed={filtro === f.key}>
                {f.label}
              </button>
            ))}
          </div>
        </div>

        {actionError && <p className="mb-4 rounded-md bg-bad-bg px-3 py-2 text-sm text-bad" role="alert">{actionError}</p>}

        {loadError ? (
          <Empty title="Não deu para carregar os assets">{loadError}</Empty>
        ) : items === null ? (
          <p className="py-12 text-center text-muted" role="status">Carregando…</p>
        ) : visible.length === 0 ? (
          <Empty title="Nenhum asset encontrado">
            {items.length === 0 && !q ? "Crie o primeiro com “Novo asset”." : "Ajuste a busca ou o filtro."}
          </Empty>
        ) : view === "grid" ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {visible.map((a) => (
              <div key={a.id} className="panel flex flex-col gap-3">
                <Link to={`/remote-assets/${encodeURIComponent(a.slug)}`} className="min-w-0 no-underline">
                  <strong className="block truncate font-display text-base font-semibold">{a.name}</strong>
                  <span className="block truncate font-mono text-xs text-muted">{a.slug}</span>
                </Link>
                <p className="meta">
                  <span className="num">{a.media_count}</span> mídias · <span className="num">{a.media_valid}</span> válidas
                </p>
                <div className="mt-auto flex justify-end gap-1.5">
                  <IconButton label="Editar" onClick={() => setDialog({ asset: a })}><Pencil className="size-3.5" /></IconButton>
                  <IconButton label="Excluir" danger onClick={() => setRemoving(a)}><Trash2 className="size-3.5" /></IconButton>
                </div>
              </div>
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-line bg-surface">
            <table className="w-full min-w-[520px] text-sm">
              <thead>
                <tr className="text-left text-xs text-muted">
                  <th className="px-3 py-2.5 font-semibold">Asset</th>
                  <th className="w-24 px-3 py-2.5 text-center font-semibold">Total</th>
                  <th className="w-24 px-3 py-2.5 text-center font-semibold">Válidas</th>
                  <th className="w-24 px-3 py-2.5 text-center font-semibold">Inválidas</th>
                  <th className="w-28 px-3 py-2.5 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((a) => (
                  <tr key={a.id} className="border-t border-line hover:bg-soft">
                    <td className="px-3 py-2.5">
                      <Link to={`/remote-assets/${encodeURIComponent(a.slug)}`} className="block min-w-0 no-underline">
                        <span className="block truncate font-semibold">{a.name}</span>
                        <span className="block truncate font-mono text-xs text-muted">{a.slug}</span>
                      </Link>
                    </td>
                    <td className="num px-3 py-2.5 text-center">{a.media_count}</td>
                    <td className={`num px-3 py-2.5 text-center ${a.media_valid ? "text-ok" : "text-muted"}`}>{a.media_valid}</td>
                    <td className={`num px-3 py-2.5 text-center ${a.media_count - a.media_valid ? "text-bad" : "text-muted"}`}>{a.media_count - a.media_valid}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex justify-end gap-1.5">
                        <IconButton label="Editar" onClick={() => setDialog({ asset: a })}><Pencil className="size-3.5" /></IconButton>
                        <IconButton label="Excluir" danger onClick={() => setRemoving(a)}><Trash2 className="size-3.5" /></IconButton>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </main>
    </>
  );
}

function IconButton({ label, danger = false, onClick, children }: { label: string; danger?: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      title={label}
      aria-label={label}
      onClick={onClick}
      className={`grid size-8 place-items-center rounded-lg border border-line hover:bg-soft ${danger ? "text-bad" : "text-muted hover:text-fg"}`}
    >
      {children}
    </button>
  );
}
