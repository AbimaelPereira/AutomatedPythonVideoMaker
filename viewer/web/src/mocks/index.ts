// Dados inventados para desenvolver sem o backend (`npm run dev:mock`). Apagar na integração.
import { HttpError } from "../api";
import type {
  AssetFile, Brand, ContentDetail, ContentJson, ContentList, ContentListItem, Narration,
  Publication, PublicationList, Scene,
} from "../types";
// Servidos pelo dev server direto da pasta, para não irem para o dist.
const audioFile = "/src/mocks/demo.m4a";
const videoFile = "/src/mocks/demo.mp4";

const started = Date.now();
const at = (offsetMin: number) => new Date(started + offsetMin * 60000).toISOString();

const art = (hue: number, label: string, w = 270, h = 480) =>
  `data:image/svg+xml,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="100%" height="100%" fill="hsl(${hue} 45% 32%)"/><circle cx="${w * 0.7}" cy="${h * 0.3}" r="${w * 0.3}" fill="hsl(${(hue + 40) % 360} 60% 60%)"/><text x="50%" y="70%" fill="#fff" font-family="sans-serif" font-size="${w / 9}" font-weight="700" text-anchor="middle">${label}</text></svg>`,
  )}`;

const logo = (text: string, color: string) =>
  `data:image/svg+xml,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96"><rect width="96" height="96" rx="24" fill="${color}"/><path d="M24 70 48 22l24 48z" fill="#fff"/><title>${text}</title></svg>`,
  )}`;

const colors = (accent: string, on_accent = "#FFFFFF") => ({
  bg: "#101218", fg: "#F5F6F8", muted: "#9AA1AE", accent, surface: "#1C1F29", on_accent,
});

const brands: Brand[] = [
  { slug: "cafe-exemplo", name: "Café Exemplo", description: "Receitas e curiosidades sobre café, em vídeos curtos.", is_test: false, colors: colors("#B4531F"), logo: { symbol_url: logo("cafe", "#B4531F"), full_url: null } },
  { slug: "farol-exemplo", name: "Farol Exemplo", description: "Histórias do mar. Marca com destaque amarelo para testar o texto sobre a cor.", is_test: false, colors: colors("#F2C230", "#161A23"), logo: null },
  { slug: "default", name: "Default", description: "Marca usada nos testes.", is_test: true, colors: colors("#4C5BD4"), logo: null },
];

interface Spec {
  uid: string; title: string; type: "video" | "image"; status: ContentListItem["status"];
  durations: number[]; hue: number; error?: string; live?: boolean; parent?: string;
}

const specs: Spec[] = [
  { uid: "01MOCKRODANDO0000000000001", title: "5 erros que estragam o café coado (em produção agora)", type: "video", status: "rendering", durations: [6200, 9800, 4100, 12000, 7300], hue: 22, live: true },
  { uid: "01MOCKPRONTO00000000000002", title: "Por que o expresso tem espuma", type: "video", status: "rendered", durations: [5000, 8000, 11000, 6000], hue: 200 },
  { uid: "01MOCKFALHOU00000000000003", title: "Moagem certa para cada método", type: "video", status: "failed", durations: [7000, 7000, 9000], hue: 340, error: "ffmpeg saiu com código 1: Invalid data found when processing input (scenes/02/narration.m4a). token=[oculto]" },
  { uid: "01MOCKAPROVAR0000000000004", title: "A história do cappuccino em 40 segundos", type: "video", status: "awaiting_approval", durations: [10000, 10000, 12000, 8000], hue: 130 },
  { uid: "01MOCKLONGO000000000000005", title: "Do grão à xícara: o caminho completo, etapa por etapa, sem pular nada", type: "video", status: "rendered", durations: Array.from({ length: 24 }, (_, i) => 3000 + ((i * 1700) % 9000)), hue: 280 },
  { uid: "01MOCKTHUMB000000000000006", title: "Capa: expresso", type: "image", status: "rendered", durations: [0], hue: 200, parent: "01MOCKPRONTO00000000000002" },
  { uid: "01MOCKIMAGEM00000000000007", title: "Cartão: dica da semana", type: "image", status: "queued", durations: [0], hue: 50 },
];

/** O conteúdo "ao vivo" avança uma cena a cada 9 s e termina. */
const liveDone = (s: Spec) => Math.min(s.durations.length, Math.floor((Date.now() - started) / 9000));

function scenes(s: Spec): Scene[] {
  return s.durations.map((duration, i) => {
    const position = i + 1;
    let status: Scene["status"] =
      s.status === "failed" ? (position === 2 ? "failed" : "prepared") : s.status === "queued" ? "pending" : s.status === "awaiting_approval" ? "awaiting_approval" : "rendered";
    if (s.live) status = position <= liveDone(s) ? "rendered" : position === liveDone(s) + 1 ? "rendering" : "prepared";
    const done = status === "rendered";
    const image = s.type === "image";
    const thumb = art((s.hue + i * 23) % 360, `cena ${position}`);
    const previews = status === "awaiting_approval" || status === "prepared" ? [thumb, art((s.hue + i * 23 + 15) % 360, "meio"), art((s.hue + i * 23 + 30) % 360, "fim")] : [];
    return {
      position, chapter: s.durations.length > 10 ? Math.ceil(position / 8) : null, status,
      in_progress: status === "rendering", duration_ms: image ? null : duration,
      approved_at: null, preview_ms: previews.length ? 3400 : null, render_ms: done ? 20222 : null,
      error: status === "failed" ? s.error ?? null : null,
      preview_urls: previews,
      output_url: done ? (image ? thumb : videoFile) : null,
      thumb_url: status === "pending" ? null : thumb,
      has_narration: !image, word_count: image ? 0 : 12,
    };
  });
}

function publications(): Publication[] {
  const base = {
    in_progress: false, approval: "auto" as const, imported: false, title: null, text: null, tags: null,
    privacy: null, made_for_kids: null, media_type: null, published_at: null, external_url: null,
    thumb_url: null, attempts: 0, next_attempt_at: null, error: null, scheduled_at: null,
  };
  return [
    { ...base, network: "youtube", uid: "pub-1", status: "scheduled", account: "Café Exemplo", content_uid: specs[1].uid, content_title: specs[1].title, title: "Por que o expresso tem espuma #shorts", text: "A pressão explica quase tudo.\n\nNeste vídeo: óleos, gás e moagem.", tags: ["café", "expresso"], privacy: "public", made_for_kids: false, scheduled_at: at(600), created_at: at(-90), thumb_url: art(200, "capa", 480, 270) },
    { ...base, network: "instagram", uid: "pub-2", status: "failed", account: "@cafe.exemplo", content_uid: specs[1].uid, content_title: specs[1].title, text: "A pressão explica quase tudo. #cafe", media_type: "reels", scheduled_at: at(-200), attempts: 3, next_attempt_at: at(30), created_at: at(-220), error: "Publicador respondeu 502: media ainda em processamento." },
    { ...base, network: "youtube", uid: "pub-3", status: "published", imported: true, account: "Café Exemplo", content_uid: null, content_title: null, title: "Vídeo antigo importado do canal", privacy: "public", published_at: at(-60 * 24 * 40), external_url: "https://youtu.be/exemplo", created_at: at(-60 * 24 * 40) },
    { ...base, network: "youtube", uid: "pub-4", status: "awaiting_approval", approval: "required", account: "Café Exemplo", content_uid: specs[3].uid, content_title: specs[3].title, title: "A história do cappuccino", text: "Do convento à cafeteria.", privacy: "private", made_for_kids: false, created_at: at(-15) },
  ];
}

function detail(s: Spec): ContentDetail {
  const list = scenes(s);
  const done = list.filter((x) => x.status === "rendered").length;
  const finished = s.live ? done === list.length : s.status === "rendered";
  const failed = s.status === "failed";
  const image = s.type === "image";
  const children = specs.filter((c) => c.parent === s.uid).map((c) => ({ uid: c.uid, title: c.title, status: c.status, in_progress: false, thumb_url: art(c.hue, "capa", 480, 270) }));
  const parent = specs.find((c) => c.uid === s.parent);
  return {
    uid: s.uid, title: s.title, type: s.type, preview_mode: s.status === "awaiting_approval" ? "approve" : "auto",
    status: s.live && finished ? "rendered" : s.status,
    in_progress: !!s.live && !finished,
    progress: { done, total: list.length },
    steps: s.status === "queued" ? [] : [
      { step: "prepare", status: "done", done: list.length, total: list.length },
      { step: image ? "render_image" : "render_video", status: failed ? "failed" : finished ? "done" : s.live ? "running" : "pending", done, total: list.length },
      ...(image ? [] : [{ step: "mux" as const, status: finished ? ("done" as const) : ("pending" as const), done: finished ? 1 : 0, total: 1 }]),
    ],
    created_at: at(-120), updated_at: s.live ? at(-10 + done) : at(-100), error: failed ? s.error ?? null : null,
    output: s.status === "queued" ? null : image ? { ratio: "16:9", width: 1280, height: 720, quality: "high" } : { ratio: "9:16", width: 1080, height: 1920, quality: "high" },
    duration_ms: image ? null : s.durations.reduce((a, b) => a + b, 0),
    video_url: !image && (finished || s.live) ? videoFile : null,
    audio_url: !image && (finished || s.live) ? audioFile : null,
    output_url: finished ? (image ? art(s.hue, "final", 480, 270) : `${videoFile}?final`) : null,
    scenes: list,
    jobs: list.map((x, i) => ({
      id: i + 1, scene_position: x.position, type: image ? "render_image" as const : "render_video" as const,
      status: x.status === "rendered" ? "done" as const : x.status === "rendering" ? "running" as const : x.status === "failed" ? "failed" as const : "pending" as const,
      attempts: x.status === "failed" ? 3 : 1, error: x.error,
      started_at: x.status === "pending" ? null : at(-101), finished_at: x.status === "rendered" ? at(-100) : null,
      duration_ms: x.status === "rendered" ? 20220 : null,
    })),
    superseded_jobs: failed ? 2 : 0,
    parent: parent ? { uid: parent.uid, title: parent.title } : null,
    children,
    publications: publications().filter((p) => p.content_uid === s.uid),
  };
}

function item(s: Spec): ContentListItem {
  const d = detail(s);
  return {
    uid: d.uid, title: d.title, type: d.type, status: d.status, in_progress: d.in_progress, progress: d.progress,
    created_at: at(-120 - specs.indexOf(s) * 300), updated_at: d.updated_at, scene_count: d.scenes.length,
    duration_ms: d.duration_ms,
    cover_url: d.children[0]?.thumb_url ?? d.scenes[0]?.thumb_url ?? null,
    parent_uid: null, children_count: d.children.length,
    publications: d.publications.map((p) => ({ network: p.network, status: p.status })),
    error: d.error,
  };
}

const PHRASE = "Você provavelmente está moendo o café do jeito errado e isso muda o sabor".split(" ");

function narration(s: Spec): Narration {
  return {
    subtitle: { enabled: true, style: "karaoke", max_words: 4 },
    scenes: s.durations.map((duration_ms, i) => ({
      position: i + 1, duration_ms, text: PHRASE.join(" "), audio_url: i === 2 ? null : audioFile,
      timestamps_source: i === 2 ? null : i % 2 ? "whisper" : "native",
      words: i === 2 ? [] : PHRASE.map((word, w) => ({ word, start_ms: w * 700, end_ms: w * 700 + 650 })),
    })),
  };
}

function assets(s: Spec): { files: AssetFile[] } {
  const p = `contents/${s.uid}`;
  return {
    files: [
      { key: `${p}/assets/9f2c1e7a4b8d0c3f5a6e1d2b7c9f0a1e.svg`, url: art(s.hue, "fundo"), kind: "image", origin: "prepare", size_bytes: 482133, used_by: [1, 2] },
      { key: `${p}/assets/clipe-mar.mp4`, url: videoFile, kind: "video", origin: "prepare", size_bytes: 68426, used_by: [3] },
      { key: "assets/music/calma.m4a", url: audioFile, kind: "audio", origin: "library", size_bytes: 27535, used_by: [1] },
      { key: "assets/fonts/Legenda-Bold.ttf", url: "/storage/assets/fonts/Legenda-Bold.ttf", kind: "font", origin: "library", size_bytes: 91000, used_by: [1, 2, 3] },
      { key: "assets/sfx/sumiu.mp3", url: null, kind: "audio", origin: "library", size_bytes: null, used_by: [2] },
      { key: `${p}/transitions/01-02.mp4`, url: videoFile, kind: "video", origin: "transition", size_bytes: 68426, used_by: [] },
    ],
  };
}

function json(s: Spec): ContentJson {
  return {
    request: { title: s.title, type: s.type, preview: "auto" },
    settings: { subtitle: { enabled: true, style: "karaoke" } },
    scenes: s.durations.map((duration_ms, i) => ({
      position: i + 1, chapter: null, request: { narration: PHRASE.join(" ") },
      resolved: s.status === "queued" ? null : { version: 1, scene: { duration_ms, visual_elements: [{ type: "image", key: `contents/${s.uid}/assets/x.png` }] } },
    })),
  };
}

function route(url: URL): unknown {
  const [, api, resource, slug, kind, uid, part] = url.pathname.split("/");
  if (api !== "api" || resource !== "brands") return undefined;
  if (!slug) return brands;
  if (!brands.some((b) => b.slug === slug)) return undefined;
  const q = url.searchParams;
  const offset = Number(q.get("offset") ?? 0);
  const limit = Number(q.get("limit") ?? 50);
  const mine = slug === "cafe-exemplo";

  if (kind === "publications") {
    let all = mine ? publications() : [];
    if (q.get("network")) all = all.filter((p) => p.network === q.get("network"));
    if (q.get("status")) all = all.filter((p) => p.status === q.get("status"));
    return { any_in_progress: false, total: all.length, items: all.slice(offset, offset + limit) } satisfies PublicationList;
  }
  if (!uid) {
    const needle = (q.get("q") ?? "").toLowerCase();
    let all = mine ? specs.filter((s) => !s.parent).map(item) : [];
    if (needle) all = all.filter((c) => `${c.title} ${c.uid}`.toLowerCase().includes(needle));
    if (q.get("status")) all = all.filter((c) => c.status === q.get("status"));
    if (q.get("type")) all = all.filter((c) => c.type === q.get("type"));
    return { total: all.length, any_in_progress: all.some((c) => c.in_progress), items: all.slice(offset, offset + limit) } satisfies ContentList;
  }
  const spec = mine ? specs.find((s) => s.uid === uid) : undefined;
  if (!spec) return undefined;
  if (part === "json") return json(spec);
  if (part === "narration") return narration(spec);
  if (part === "assets") return assets(spec);
  return detail(spec);
}

export function mockGet(path: string): string {
  const body = route(new URL(path, location.origin));
  if (body === undefined) throw new HttpError(404, "Não encontrado");
  return JSON.stringify(body);
}
