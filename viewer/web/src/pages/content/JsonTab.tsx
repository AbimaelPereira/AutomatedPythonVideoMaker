import { useState } from "react";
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

function Block({ title, code, value }: { title: string; code: string; value: unknown }) {
  const [open, setOpen] = useState(false);
  const empty = value == null;
  const text = () => JSON.stringify(value, null, 2);
  return (
    <div className="relative rounded-lg border border-line bg-surface">
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary className="rounded-lg py-2.5 pr-28 pl-3.5 font-semibold">
          {title} <code className="mx-2 font-mono text-xs font-normal text-muted">{code}</code>
          {empty && <span className="meta">vazio</span>}
        </summary>
        {open && <pre className="max-h-120 overflow-auto border-t border-line px-3.5 py-3 font-mono text-xs/relaxed">{text()}</pre>}
      </details>
      {!empty && <CopyButton value={text()} label="JSON" className="absolute top-2.5 right-2.5" />}
    </div>
  );
}
