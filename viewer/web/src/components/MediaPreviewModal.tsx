import { useEffect } from "react";
import { X } from "lucide-react";
import type { RemoteMedia } from "../types";

interface Props {
  media: RemoteMedia | null;
  /** Com outro diálogo por cima (confirmação), Esc não fecha este. */
  blocked?: boolean;
  onClose: () => void;
  onRemove: (media: RemoteMedia) => void;
}

/** Vídeo com controles, imagem inteira. Esc e clique fora fecham. */
export function MediaPreviewModal({ media, blocked = false, onClose, onRemove }: Props) {
  useEffect(() => {
    if (!media) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && !blocked && onClose();
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [media, blocked, onClose]);
  if (!media) return null;
  return (
    <div className="fixed inset-0 z-40 grid place-items-center p-4" role="dialog" aria-modal="true" aria-label="Pré-visualização da mídia">
      <div className="absolute inset-0 bg-black/80" onClick={onClose} />
      <div className="relative flex max-h-[92vh] w-full max-w-4xl flex-col items-center gap-3">
        <div className="flex w-full justify-end">
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar"
            className="grid size-9 place-items-center rounded-full bg-surface text-fg shadow-lg hover:bg-soft"
          >
            <X className="size-4" />
          </button>
        </div>
        {media.type === "video" ? (
          <video key={media.url} src={media.url} controls autoPlay playsInline className="max-h-[78vh] max-w-full rounded-xl shadow-2xl" />
        ) : (
          <img src={media.url} alt="" className="max-h-[78vh] max-w-full rounded-xl object-contain shadow-2xl" />
        )}
        <div className="flex w-full items-center justify-between gap-3 rounded-xl border border-line bg-surface p-3">
          <a href={media.url} target="_blank" rel="noreferrer" className="link min-w-0 truncate font-mono text-[13px]">
            {media.url}
          </a>
          <button
            type="button"
            onClick={() => onRemove(media)}
            className="flex-none rounded-lg bg-bad px-4 py-2 text-sm font-semibold text-surface"
          >
            Remover mídia
          </button>
        </div>
      </div>
    </div>
  );
}
