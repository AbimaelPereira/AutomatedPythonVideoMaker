import type { ContentStatus, JobStatus, JobType, Network, PubStatus, SceneStatus } from "./types";

export type Tone = "idle" | "wait" | "busy" | "ok" | "bad" | "off";
export type AnyStatus = ContentStatus | SceneStatus | JobStatus | PubStatus;

export const STATUS: Record<AnyStatus, [label: string, tone: Tone]> = {
  queued: ["Na fila", "idle"],
  pending: ["Na fila", "idle"],
  waiting_content: ["Esperando conteúdo", "idle"],
  preparing: ["Preparando", "busy"],
  running: ["Rodando", "busy"],
  rendering: ["Renderizando", "busy"],
  uploading: ["Enviando", "busy"],
  prepared: ["Preparado", "idle"],
  previewed: ["Com prévia", "idle"],
  awaiting_approval: ["Aguardando aprovação", "wait"],
  scheduled: ["Agendado", "wait"],
  rendered: ["Renderizado", "ok"],
  done: ["Concluído", "ok"],
  published: ["Publicado", "ok"],
  failed: ["Falhou", "bad"],
  canceled: ["Cancelado", "off"],
};

export const CONTENT_STATUSES: ContentStatus[] = [
  "queued", "preparing", "prepared", "awaiting_approval", "rendering", "rendered", "failed",
];
export const PUB_STATUSES: PubStatus[] = [
  "waiting_content", "awaiting_approval", "queued", "uploading", "scheduled", "published", "failed", "canceled",
];

export const JOB_TYPE: Record<JobType, string> = {
  prepare: "Preparo",
  preview: "Prévia",
  render_video: "Render do vídeo",
  render_transition: "Transição",
  render_image: "Render da imagem",
  render_audio: "Render do áudio",
  concat_video: "Junção das cenas",
  mux: "Mixagem final",
};

export const NETWORK: Record<Network, string> = { youtube: "YouTube", instagram: "Instagram" };
export const TYPE = { video: "Vídeo", image: "Imagem" } as const;
export const PRIVACY = { public: "Público", unlisted: "Não listado", private: "Privado" } as const;
export const MEDIA_TYPE = { reels: "Reels", image: "Imagem", carousel: "Carrossel", story: "Story" } as const;
export const PREVIEW_MODE = { none: "Sem prévia", auto: "Automática", approve: "Com aprovação" } as const;

const dateTime = new Intl.DateTimeFormat("pt-BR", {
  day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit",
});

export const when = (iso: string | null) => (iso ? dateTime.format(new Date(iso)) : "—");

/** Duração de mídia: 0:07, 1:30. */
export function clock(ms: number | null): string {
  if (ms == null) return "—";
  const s = Math.round(ms / 1000);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

/** Tempo de processamento: 850 ms, 20,2 s, 3 min 05 s. */
export function elapsed(ms: number | null): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${ms} ms`;
  if (ms < 60000) return `${(ms / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} s`;
  return `${Math.floor(ms / 60000)} min ${String(Math.floor((ms % 60000) / 1000)).padStart(2, "0")} s`;
}

export function bytes(n: number | null): string {
  if (n == null) return "arquivo ausente";
  const units = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i++;
  }
  return `${n.toLocaleString("pt-BR", { maximumFractionDigits: i ? 1 : 0 })} ${units[i]}`;
}

export const sceneNo = (n: number) => String(n).padStart(2, "0");

export function kindOf(url: string): "image" | "video" | "audio" | "other" {
  const clean = url.split("?")[0].toLowerCase();
  if (clean.startsWith("data:image") || /\.(png|jpe?g|webp|gif|svg|avif)$/.test(clean)) return "image";
  if (clean.startsWith("data:video") || /\.(mp4|webm|mov|mkv)$/.test(clean)) return "video";
  if (clean.startsWith("data:audio") || /\.(mp3|wav|m4a|aac|ogg|flac)$/.test(clean)) return "audio";
  return "other";
}
