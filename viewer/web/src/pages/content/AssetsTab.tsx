import { Link } from "react-router-dom";
import { mediaSrc, paths } from "../../api";
import { Audio, Picture, Video } from "../../components/media";
import { CopyButton, Empty, Waiting } from "../../components/ui";
import { bytes, sceneNo } from "../../format";
import { useVersioned } from "../../hooks";
import type { AssetFile } from "../../types";
import type { TabProps } from "./ContentPage";

const ORIGINS: [AssetFile["origin"], string][] = [
  ["prepare", "Gerados no preparo"],
  ["library", "Da biblioteca"],
  ["transition", "Transições"],
];
const KINDS = { image: "imagem", video: "vídeo", audio: "áudio", font: "fonte", other: "arquivo" };

export function AssetsTab({ slug, uid, content }: TabProps) {
  const { data, error, offline } = useVersioned<{ files: AssetFile[] }>(paths.contentPart(slug, uid, "assets"), content.updated_at);
  if (!data) return <Waiting offline={offline} error={error} />;
  if (!data.files.length) return <Empty title="Nenhum arquivo ainda">Os assets aparecem depois do preparo.</Empty>;

  return (
    <>
      {ORIGINS.map(([origin, title]) => {
        const files = data.files.filter((f) => f.origin === origin);
        if (!files.length) return null;
        return (
          <section key={origin} className="group">
            <h2>
              {title} <span className="count mono">{files.length}</span>
            </h2>
            <ul className="asset-grid">
              {files.map((f) => (
                <Asset key={f.key} file={f} base={`/m/${slug}/c/${uid}`} />
              ))}
            </ul>
          </section>
        );
      })}
    </>
  );
}

function Asset({ file: f, base }: { file: AssetFile; base: string }) {
  const name = f.key.split("/").pop()!;
  return (
    <li className="asset">
      <div className={`asset-view asset-${f.kind}`}>
        {!f.url ? (
          <span className="cover-none">arquivo ausente</span>
        ) : f.kind === "image" ? (
          <Picture url={f.url} alt={name} link />
        ) : f.kind === "video" ? (
          <Video url={f.url} label={name} />
        ) : f.kind === "audio" ? (
          <Audio url={f.url} label={name} />
        ) : (
          <a href={mediaSrc(f.url)} target="_blank" rel="noreferrer">Abrir {KINDS[f.kind]}</a>
        )}
      </div>
      <CopyButton value={f.key} label={<span className="mono">{name}</span>} className="key" />
      <span className="meta">
        {KINDS[f.kind]} · {bytes(f.size_bytes)}
      </span>
      {f.used_by.length > 0 && (
        <span className="used-by">
          <span className="meta">Cenas</span>
          {f.used_by.map((n) => (
            <Link key={n} to={{ pathname: `${base}/cenas`, hash: `#cena-${sceneNo(n)}` }} className="mono">
              {sceneNo(n)}
            </Link>
          ))}
        </span>
      )}
    </li>
  );
}
