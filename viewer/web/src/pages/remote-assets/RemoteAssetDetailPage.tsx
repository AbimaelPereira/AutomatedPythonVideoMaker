import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, CheckCircle, LayoutGrid, List, Pencil, Plus, Trash2, Video } from "lucide-react";
import { getJson, paths, send } from "../../api";
import { AssetDialog } from "../../components/remote-assets/AssetDialog";
import { errorText, extractUrls, mediaFields } from "../../components/remote-assets/helpers";
import { ConfirmDialog } from "../../components/ConfirmDialog";
import { MediaPreviewModal } from "../../components/MediaPreviewModal";
import { CopyButton, Empty } from "../../components/ui";
import { TopBar } from "../../components/TopBar";
import type { RemoteAssetDetail, RemoteMedia } from "../../types";

type Filtro = "all" | "valid" | "invalid";
type View = "table" | "grid";

const chip = (active: boolean) =>
  `min-h-9 rounded-lg px-3 text-xs font-semibold whitespace-nowrap ${
    active ? "bg-ink text-on-accent" : "border border-line text-muted hover:bg-soft hover:text-fg"
  }`;

export function RemoteAssetDetailPage() {
  const { slug = "" } = useParams();
  const navigate = useNavigate();
  const [asset, setAsset] = useState<RemoteAssetDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [filtro, setFiltro] = useState<Filtro>("all");
  const [view, setView] = useState<View>("table");
  const [preview, setPreview] = useState<RemoteMedia | null>(null);
  const [removing, setRemoving] = useState<RemoteMedia | null>(null);
  const [confirmAsset, setConfirmAsset] = useState(false);
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [urlsText, setUrlsText] = useState("");
  const [addError, setAddError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    getJson<RemoteAssetDetail>(paths.remoteAsset(slug), ctrl.signal)
      .then((d) => {
        setAsset(d);
        setLoadError(null);
      })
      .catch((e) => !ctrl.signal.aborted && setLoadError(errorText(e)));
    return () => ctrl.abort();
  }, [slug, reload]);

  async function addUrls() {
    const urls = extractUrls(urlsText);
    if (!urls.length) return;
    setBusy(true);
    setAddError(null);
    let failed = 0;
    let firstError = "";
    for (const url of urls) {
      try {
        await send("POST", paths.remoteMedia(slug), { url, ...mediaFields(url) });
      } catch (e) {
        failed += 1;
        firstError ||= errorText(e);
      }
    }
    setBusy(false);
    if (failed === 0) {
      setUrlsText("");
      setAdding(false);
    } else {
      setAddError(`${failed} de ${urls.length} não foram adicionadas. Primeiro erro: ${firstError}`);
    }
    setReload((r) => r + 1);
  }

  async function toggleInvalid(m: RemoteMedia) {
    setActionError(null);
    try {
      await send("PATCH", paths.remoteMediaItem(slug, m.id), { is_invalid: !m.is_invalid });
      setReload((r) => r + 1);
    } catch (e) {
      setActionError(errorText(e));
    }
  }

  async function removeMedia() {
    if (!removing) return;
    setBusy(true);
    setActionError(null);
    try {
      await send("DELETE", paths.remoteMediaItem(slug, removing.id));
      setPreview(null);
      setReload((r) => r + 1);
    } catch (e) {
      setActionError(errorText(e));
    } finally {
      setBusy(false);
      setRemoving(null);
    }
  }

  async function removeAsset() {
    setBusy(true);
    setActionError(null);
    try {
      await send("DELETE", paths.remoteAsset(slug));
      navigate("/remote-assets");
    } catch (e) {
      setActionError(errorText(e));
      setConfirmAsset(false);
    } finally {
      setBusy(false);
    }
  }

  if (loadError) {
    return (
      <>
        <TopBar sticky />
        <main className="page-full">
          <Empty title="Asset não encontrado">
            <span className="block">{loadError}</span>
            <Link to="/remote-assets" className="link mt-2 inline-block">Voltar à lista</Link>
          </Empty>
        </main>
      </>
    );
  }
  if (!asset) {
    return (
      <>
        <TopBar sticky />
        <main className="page-full"><p className="py-12 text-center text-muted" role="status">Carregando…</p></main>
      </>
    );
  }

  const valid = asset.media.filter((m) => !m.is_invalid).length;
  const invalid = asset.media.length - valid;
  const shown = asset.media.filter((m) =>
    filtro === "valid" ? !m.is_invalid : filtro === "invalid" ? m.is_invalid : true,
  );

  return (
    <>
      <TopBar sticky />
      <main className="page-full">
        <ConfirmDialog
          open={removing !== null}
          title="Excluir mídia"
          message="A mídia será removida permanentemente."
          busy={busy}
          onConfirm={removeMedia}
          onCancel={() => setRemoving(null)}
        />
        <ConfirmDialog
          open={confirmAsset}
          title="Excluir asset"
          message={`"${asset.name}" e todas as suas mídias serão removidos permanentemente.`}
          busy={busy}
          onConfirm={removeAsset}
          onCancel={() => setConfirmAsset(false)}
        />
        <MediaPreviewModal
          media={preview}
          blocked={removing !== null}
          onClose={() => setPreview(null)}
          onRemove={setRemoving}
        />
        {editing && (
          <AssetDialog
            asset={asset}
            onClose={() => setEditing(false)}
            onSaved={() => {
              setEditing(false);
              setReload((r) => r + 1);
            }}
          />
        )}

        <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex min-w-0 items-start gap-3">
            <Link to="/remote-assets" aria-label="Voltar à lista" className="grid size-9 flex-none place-items-center rounded-lg border border-line text-muted hover:bg-soft hover:text-fg">
              <ArrowLeft className="size-4" />
            </Link>
            <div className="min-w-0">
              <h1 className="truncate text-2xl font-bold sm:text-[28px]">{asset.name}</h1>
              <div className="mt-1 flex flex-wrap items-center gap-2">
                <CopyButton value={asset.slug} label={<span className="font-mono">{asset.slug}</span>} />
              </div>
              {asset.description && <p className="meta mt-2">{asset.description}</p>}
            </div>
          </div>
          <div className="flex flex-none gap-2">
            <button type="button" onClick={() => setEditing(true)} className="flex min-h-10 items-center gap-1.5 rounded-lg border border-line px-3 text-sm font-semibold text-muted hover:bg-soft hover:text-fg">
              <Pencil className="size-3.5" /> Editar
            </button>
            <button type="button" onClick={() => setConfirmAsset(true)} className="flex min-h-10 items-center gap-1.5 rounded-lg border border-bad-line px-3 text-sm font-semibold text-bad hover:bg-bad-bg">
              <Trash2 className="size-3.5" /> Apagar asset
            </button>
          </div>
        </div>

        <section className="mb-6 rounded-xl border border-line bg-surface p-4">
          <div className="flex items-center justify-between gap-3">
            <h2>Adicionar URLs</h2>
            <button type="button" onClick={() => setAdding((v) => !v)} aria-expanded={adding} className="flex min-h-9 items-center gap-1.5 rounded-lg bg-ink px-3 text-xs font-semibold text-on-accent">
              <Plus className="size-3.5" /> {adding ? "Fechar" : "Adicionar"}
            </button>
          </div>
          {adding && (
            <div className="mt-3 flex flex-col gap-3">
              <textarea
                className="control min-h-28 font-mono text-[13px]"
                value={urlsText}
                onChange={(e) => setUrlsText(e.target.value)}
                placeholder={"https://exemplo.com/video1.mp4\nhttps://exemplo.com/imagem1.jpg"}
                aria-label="URLs das mídias"
              />
              <div className="flex flex-wrap items-center justify-between gap-3">
                <span className="meta">
                  {extractUrls(urlsText).length} URL(s) · uma por linha; duplicadas são ignoradas.
                </span>
                <button
                  type="button"
                  onClick={addUrls}
                  disabled={busy || extractUrls(urlsText).length === 0}
                  className="min-h-10 rounded-lg bg-ink px-4 text-sm font-semibold text-on-accent disabled:opacity-50"
                >
                  {busy ? "Adicionando…" : "Adicionar mídias"}
                </button>
              </div>
              {addError && <p className="rounded-md bg-bad-bg px-3 py-2 text-sm text-bad" role="alert">{addError}</p>}
            </div>
          )}
        </section>

        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex gap-2">
            <button type="button" className={chip(filtro === "all")} onClick={() => setFiltro("all")} aria-pressed={filtro === "all"}>Todas ({asset.media.length})</button>
            <button type="button" className={chip(filtro === "valid")} onClick={() => setFiltro("valid")} aria-pressed={filtro === "valid"}>Válidas ({valid})</button>
            <button type="button" className={chip(filtro === "invalid")} onClick={() => setFiltro("invalid")} aria-pressed={filtro === "invalid"}>Inválidas ({invalid})</button>
          </div>
          <div className="flex gap-1 rounded-lg border border-line p-0.5" role="group" aria-label="Visualização">
            <button type="button" className={`grid size-8 place-items-center rounded-md ${view === "table" ? "bg-soft text-fg" : "text-muted hover:text-fg"}`} onClick={() => setView("table")} aria-pressed={view === "table"} aria-label="Tabela" title="Tabela">
              <List className="size-4" />
            </button>
            <button type="button" className={`grid size-8 place-items-center rounded-md ${view === "grid" ? "bg-soft text-fg" : "text-muted hover:text-fg"}`} onClick={() => setView("grid")} aria-pressed={view === "grid"} aria-label="Grade" title="Grade">
              <LayoutGrid className="size-4" />
            </button>
          </div>
        </div>

        {actionError && <p className="mb-4 rounded-md bg-bad-bg px-3 py-2 text-sm text-bad" role="alert">{actionError}</p>}

        {shown.length === 0 ? (
          <Empty title="Nenhuma mídia aqui">{asset.media.length ? "Mude o filtro." : "Adicione URLs acima."}</Empty>
        ) : view === "grid" ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
            {shown.map((m) => (
              <div key={m.id} className={`group relative aspect-square overflow-hidden rounded-xl border border-line bg-soft ${m.is_invalid ? "opacity-50" : ""}`}>
                <button type="button" onClick={() => setPreview(m)} className="block size-full" aria-label={`Ver mídia ${m.id}`}>
                  {m.type === "video" ? (
                    <span className="grid size-full place-items-center text-muted"><Video className="size-7" /></span>
                  ) : (
                    <img src={m.url} alt="" loading="lazy" className="size-full object-cover" />
                  )}
                </button>
                {m.is_invalid && <AlertTriangle className="absolute top-1.5 right-1.5 size-4 text-bad" aria-label="Inválida" />}
                <button
                  type="button"
                  onClick={() => setRemoving(m)}
                  aria-label="Excluir mídia"
                  title="Excluir mídia"
                  className="absolute bottom-1.5 right-1.5 grid size-7 place-items-center rounded-lg bg-bad-bg text-bad opacity-0 group-hover:opacity-100 focus:opacity-100"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-line bg-surface">
            <table className="w-full min-w-[560px] text-sm">
              <thead>
                <tr className="text-left text-xs text-muted">
                  <th className="px-3 py-2.5 font-semibold">Preview</th>
                  <th className="px-3 py-2.5 font-semibold">URL</th>
                  <th className="px-3 py-2.5 font-semibold">Ext.</th>
                  <th className="px-3 py-2.5 font-semibold">Status</th>
                  <th className="px-3 py-2.5 text-right font-semibold">Ações</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((m) => (
                  <tr key={m.id} className={`border-t border-line ${m.is_invalid ? "opacity-60" : "hover:bg-soft"}`}>
                    <td className="px-3 py-2">
                      <button type="button" onClick={() => setPreview(m)} className="grid size-12 place-items-center overflow-hidden rounded-lg border border-line bg-soft" aria-label={`Ver mídia ${m.id}`}>
                        {m.type === "video" ? <Video className="size-4 text-muted" /> : <img src={m.url} alt="" loading="lazy" className="size-full object-cover" />}
                      </button>
                    </td>
                    <td className="max-w-0 px-3 py-2">
                      <a href={m.url} target="_blank" rel="noreferrer" title={m.url} className="block truncate font-mono text-xs">{m.url}</a>
                    </td>
                    <td className="px-3 py-2 text-xs text-muted uppercase">{m.extension ?? "—"}</td>
                    <td className="px-3 py-2">
                      {m.is_invalid ? (
                        <span className="flex items-center gap-1.5 text-xs font-semibold text-bad"><AlertTriangle className="size-3.5" /> Inválida</span>
                      ) : (
                        <span className="flex items-center gap-1.5 text-xs font-semibold text-ok"><CheckCircle className="size-3.5" /> Válida</span>
                      )}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex justify-end gap-1.5">
                        <button
                          type="button"
                          onClick={() => toggleInvalid(m)}
                          title={m.is_invalid ? "Marcar como válida" : "Marcar como inválida"}
                          aria-label={m.is_invalid ? "Marcar como válida" : "Marcar como inválida"}
                          className="grid size-8 place-items-center rounded-lg border border-line text-muted hover:bg-soft hover:text-fg"
                        >
                          {m.is_invalid ? <CheckCircle className="size-3.5" /> : <AlertTriangle className="size-3.5" />}
                        </button>
                        <button
                          type="button"
                          onClick={() => setRemoving(m)}
                          title="Excluir mídia"
                          aria-label="Excluir mídia"
                          className="grid size-8 place-items-center rounded-lg border border-line text-bad hover:bg-bad-bg"
                        >
                          <Trash2 className="size-3.5" />
                        </button>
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
