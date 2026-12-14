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
    <div className="json">
      <section className="group">
        <h2>Conteúdo</h2>
        <Block title="Pedido" code="request" value={data.request} />
        <Block title="Configurações" code="settings" value={data.settings} />
      </section>
      {data.scenes.map((s) => (
        <section key={s.position} className="group">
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
    <div className="json-block">
      <details onToggle={(e) => setOpen(e.currentTarget.open)}>
        <summary>
          {title} <code>{code}</code>
          {empty && <span className="meta">vazio</span>}
        </summary>
        {open && <pre>{text()}</pre>}
      </details>
      {!empty && <CopyButton value={text()} label="JSON" />}
    </div>
  );
}
