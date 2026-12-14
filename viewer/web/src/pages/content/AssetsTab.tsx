import { Link } from "react-router-dom";
import { paths } from "../../api";
import { Audio, Picture, Video } from "../../components/media";
import { CopyButton, Empty, Missing, Waiting } from "../../components/ui";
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
    <div className="space-y-7">
      {ORIGINS.map(([origin, title]) => {
        const files = data.files.filter((f) => f.origin === origin);
        if (!files.length) return null;
        return (
          <section key={origin}>
            <h2 className="mb-2.5">
              {title} <span className="num text-muted">{files.length}</span>
            </h2>
            <ul className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,210px),1fr))] items-start gap-3.5">
              {files.map((f) => (
                <Asset key={f.key} file={f} base={`/m/${slug}/c/${uid}`} />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

function Asset({ file: f, base }: { file: AssetFile; base: string }) {
  const name = f.key.split("/").pop()!;
  return (
    <li className="flex min-w-0 flex-col gap-1.5 rounded-xl border border-line bg-surface p-2.5">
      <div
        className={`grid h-45 grid-cols-1 place-items-center overflow-hidden rounded-md [&_a]:w-full [&_img]:h-45 [&_img]:w-full [&_img]:object-contain [&_video]:h-45 [&_video]:w-full [&_video]:object-contain ${
          f.kind === "image" || f.kind === "video" ? "bg-stage" : "bg-soft"
        } ${f.kind === "audio" ? "px-2" : ""}`}
      >
        {!f.url ? (
          <Missing>arquivo ausente</Missing>
        ) : f.kind === "image" ? (
          <Picture url={f.url} alt={name} link />
        ) : f.kind === "video" ? (
          <Video url={f.url} label={name} />
        ) : f.kind === "audio" ? (
          <Audio url={f.url} label={name} />
        ) : (
          <a href={f.url} target="_blank" rel="noreferrer" className="link !w-auto">Abrir {KINDS[f.kind]}</a>
        )}
      </div>
      <CopyButton value={f.key} label={<span className="num">{name}</span>} className="justify-between self-stretch" />
      <span className="meta">
        {KINDS[f.kind]} · {bytes(f.size_bytes)}
      </span>
      {f.used_by.length > 0 && (
        <span className="flex flex-wrap items-center gap-1.5">
          <span className="meta">Cenas</span>
          {f.used_by.map((n) => (
            <Link key={n} to={{ pathname: `${base}/cenas`, hash: `#cena-${sceneNo(n)}` }} className="num rounded border border-line px-1.5 no-underline hover:border-edge hover:bg-soft">
              {sceneNo(n)}
            </Link>
          ))}
        </span>
      )}
    </li>
  );
}
