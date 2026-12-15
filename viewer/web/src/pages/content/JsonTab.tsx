import { useState } from "react";
import { JsonView } from "react-json-view-lite";
import { paths } from "../../api";
import { CopyButton, Waiting } from "../../components/ui";
import { sceneNo } from "../../format";
import { useVersioned } from "../../hooks";
import type { ContentJson } from "../../types";
import type { TabProps } from "./ContentPage";

export function JsonTab({ slug, uid, content }: TabProps) {
  const { data, error, offline } = useVersioned<ContentJson>(paths.contentPart(slug, uid, "json"), content.updated_at);
  if (!data) return <Waiting offline={offline} error={error} />;

  return (
    <div className="space-y-7">
      <section className="space-y-2">
        <h2>Conteúdo</h2>
        <Block title="Pedido" code="request" value={data.request} />
        <Block title="Configurações" code="settings" value={data.settings} />
      </section>
      {data.scenes.map((s) => (
        <section key={s.position} className="space-y-2">
          <h2>Cena {sceneNo(s.position)}</h2>
          <Block title="Pedido" code="request" value={s.request} />
          <Block title="Resolvido" code="resolved" value={s.resolved} />
        </section>
      ))}
    </div>
  );
}

const ABERTOS_PADRAO = 2; // níveis abertos ao abrir o bloco (raiz = nível 0)

const estilo = {
  container: "font-mono text-xs/relaxed whitespace-pre-wrap text-fg [overflow-wrap:anywhere]",
  childFieldsContainer: "ml-2 border-l border-line pl-3",
  label: "mr-1 font-semibold text-fg",
  clickableLabel: "mr-1 cursor-pointer font-semibold text-fg",
  stringValue: "text-ok",
  numberValue: "text-busy",
  booleanValue: "text-wait",
  nullValue: "text-muted italic",
  undefinedValue: "text-muted italic",
  otherValue: "text-fg",
  punctuation: "text-muted",
  collapsedContent: "cursor-pointer text-muted after:content-['…']",
  expandIcon: "mr-1 select-none text-muted after:content-['▸']",
  collapseIcon: "mr-1 select-none text-muted after:content-['▾']",
};

function Block({ title, code, value }: { title: string; code: string; value: unknown }) {
  const [open, setOpen] = useState(false);
  // n força a remontagem da árvore ao mudar o estado; abertos = níveis expandidos
  const [vista, setVista] = useState({ n: 0, abertos: ABERTOS_PADRAO });
  const empty = value == null;
  const arvore = typeof value === "object" && value !== null;
  const text = () => JSON.stringify(value, null, 2);
  const mudar = (abertos: number) => setVista((v) => ({ n: v.n + 1, abertos }));
  return (
    <div className="relative rounded-lg border border-line bg-surface">
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary className="rounded-lg py-2.5 pr-28 pl-3.5 font-semibold">
          {title} <code className="mx-2 font-mono text-xs font-normal text-muted">{code}</code>
          {empty && <span className="meta">vazio</span>}
        </summary>
        {open && arvore && (
          <div className="border-t border-line">
            <div className="flex justify-end gap-2 px-3.5 pt-2.5">
              <button type="button" onClick={() => mudar(Infinity)} className="rounded-md border border-line px-2 py-1 text-xs text-fg hover:bg-soft">
                Expandir tudo
              </button>
              <button type="button" onClick={() => mudar(0)} className="rounded-md border border-line px-2 py-1 text-xs text-fg hover:bg-soft">
                Recolher tudo
              </button>
            </div>
            <div className="max-h-120 overflow-auto px-3.5 py-3">
              <JsonView key={vista.n} data={value as object} shouldExpandNode={(nivel) => nivel < vista.abertos} style={estilo} clickToExpandNode />
            </div>
          </div>
        )}
        {open && !arvore && !empty && (
          <pre className="max-h-120 overflow-auto border-t border-line px-3.5 py-3 font-mono text-xs/relaxed whitespace-pre-wrap [overflow-wrap:anywhere]">{text()}</pre>
        )}
      </details>
      {!empty && <CopyButton value={text()} label="JSON" className="absolute top-2.5 right-2.5" />}
    </div>
  );
}
