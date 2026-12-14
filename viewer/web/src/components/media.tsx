import { useEffect, useRef, useState, type RefObject } from "react";
import { mediaSrc } from "../api";
import { kindOf } from "../format";

/**
 * O `src` só muda com o player parado: um arquivo novo (ou apagado) durante a
 * reprodução espera o fim, para o polling nunca interromper o que está tocando.
 */
function useStableSrc(url: string | null, ref: RefObject<HTMLMediaElement | null>) {
  const [src, setSrc] = useState(url);
  useEffect(() => {
    if (url === src) return;
    const el = ref.current;
    const idle = () => !el || el.error != null || (el.paused && (el.currentTime === 0 || el.ended));
    if (idle()) {
      setSrc(url);
      return;
    }
    const apply = () => idle() && setSrc(url);
    const events = ["ended", "seeked", "error"];
    events.forEach((e) => el!.addEventListener(e, apply));
    return () => events.forEach((e) => el!.removeEventListener(e, apply));
  }, [url, src, ref]);
  return src;
}

export function Video({ url, poster, label }: { url: string | null; poster?: string | null; label: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  const src = useStableSrc(url, ref);
  if (!src) return null;
  return (
    <video
      key={src}
      ref={ref}
      src={mediaSrc(src)}
      poster={poster ? mediaSrc(poster) : undefined}
      controls
      playsInline
      preload="metadata"
      aria-label={label}
    />
  );
}

export function Audio({ url, label, audioRef }: { url: string | null; label: string; audioRef?: RefObject<HTMLAudioElement | null> }) {
  const own = useRef<HTMLAudioElement>(null);
  const ref = audioRef ?? own;
  const src = useStableSrc(url, ref);
  if (!src) return null;
  return <audio key={src} ref={ref} src={mediaSrc(src)} controls preload="metadata" aria-label={label} />;
}

export function Picture({ url, alt, link = false }: { url: string; alt: string; link?: boolean }) {
  const img = <img key={url} src={mediaSrc(url)} alt={alt} loading="lazy" />;
  if (!link) return img;
  return (
    <a href={mediaSrc(url)} target="_blank" rel="noreferrer" className="picture-link">
      {img}
    </a>
  );
}

/** Imagem, vídeo ou áudio conforme a extensão do arquivo. */
export function AnyMedia({ url, label, poster }: { url: string; label: string; poster?: string | null }) {
  const kind = kindOf(url);
  if (kind === "video") return <Video url={url} label={label} poster={poster} />;
  if (kind === "audio") return <Audio url={url} label={label} />;
  if (kind === "image") return <Picture url={url} alt={label} link />;
  return <a href={mediaSrc(url)} target="_blank" rel="noreferrer">Abrir arquivo</a>;
}
