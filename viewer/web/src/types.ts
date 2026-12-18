// Fonte da verdade: docs/contracts (viewer web), seção 6.
export type ISO = string;            // ISO 8601 com offset ("Z" ou "-03:00")
export type Url = string | null;     // "/storage/<key>" ou null
export type ContentStatus = "queued"|"preparing"|"prepared"|"awaiting_approval"|"rendering"|"rendered"|"failed";
export type SceneStatus = "pending"|"preparing"|"prepared"|"previewed"|"awaiting_approval"|"rendering"|"rendered"|"failed";
export type JobType = "prepare"|"preview"|"render_video"|"render_transition"|"render_image"|"render_audio"|"concat_video"|"mux";
export type JobStatus = "pending"|"running"|"done"|"failed";
export type PubStatus = "waiting_content"|"awaiting_approval"|"queued"|"uploading"|"scheduled"|"published"|"failed"|"canceled";
export type Network = "youtube"|"instagram";

export interface Brand {                    // E1
  slug: string; name: string; description: string | null; is_test: boolean;
  colors: { bg: string; fg: string; muted: string; accent: string; surface: string; on_accent: string };
  logo: { symbol_url: Url; full_url: Url } | null;   // light; null se theme.logos ausente
}
export interface Progress { done: number; total: number }
export interface ContentListItem {          // E2
  uid: string; brand_slug: string | null; title: string | null; type: "video"|"image";
  status: ContentStatus; in_progress: boolean; progress: Progress;
  created_at: ISO; updated_at: ISO; scene_count: number; duration_ms: number | null;
  cover_url: Url; parent_uid: string | null; children_count: number;
  publications: { network: Network; status: PubStatus }[];
  error: string | null;
}
export interface ContentList { total: number; any_in_progress: boolean; items: ContentListItem[] }
export interface Step { step: JobType; status: "pending"|"running"|"done"|"failed"; done: number; total: number }
export interface Scene {
  position: number; chapter: number | null; status: SceneStatus; in_progress: boolean;
  duration_ms: number | null; approved_at: ISO | null; preview_ms: number | null; render_ms: number | null;
  error: string | null;
  preview_urls: Url[];       // [] se nenhum
  output_url: Url; thumb_url: Url;   // thumb = preview_urls do meio ?? output_url se .png ?? null
  has_narration: boolean; word_count: number;
}
export interface Job {
  id: number; scene_position: number | null; type: JobType; status: JobStatus; attempts: number;
  error: string | null; started_at: ISO | null; finished_at: ISO | null; duration_ms: number | null;
}
export interface Publication {
  network: Network; uid: string; brand_slug: string | null; status: PubStatus; in_progress: boolean; approval: "required"|"auto";
  imported: boolean;                  // youtube source='imported'
  account: string | null;             // channel_title | "@" + username
  content_uid: string | null; content_title: string | null;
  title: string | null;               // youtube title; instagram null
  text: string | null;                // youtube description | instagram caption
  tags: string[] | null; privacy: "public"|"unlisted"|"private" | null; made_for_kids: boolean | null;
  media_type: "reels"|"image"|"carousel"|"story" | null;
  scheduled_at: ISO | null; published_at: ISO | null; created_at: ISO;
  external_url: string | null; thumb_url: Url;   // output_key do thumbnail_content_id
  attempts: number; next_attempt_at: ISO | null; error: string | null;
}
export interface ContentChild { uid: string; title: string | null; status: ContentStatus; in_progress: boolean; thumb_url: Url }
export interface ContentDetail {            // E3
  uid: string; title: string | null; type: "video"|"image"; preview_mode: "none"|"auto"|"approve";
  status: ContentStatus; in_progress: boolean; progress: Progress; steps: Step[];
  created_at: ISO; updated_at: ISO; error: string | null;
  output: { ratio: string; width: number; height: number; quality: string | null } | null; // resolved.output da cena 1
  duration_ms: number | null;
  video_url: Url; audio_url: Url; output_url: Url;
  scenes: Scene[]; jobs: Job[]; superseded_jobs: number;
  parent: { uid: string; title: string | null } | null;
  children: ContentChild[];
  publications: Publication[];
}
export interface ContentJson {               // E4
  request: unknown; settings: unknown;
  scenes: { position: number; chapter: number | null; request: unknown; resolved: unknown | null }[];
}
export interface NarrationScene {            // E5
  position: number; duration_ms: number | null;
  text: string | null; audio_url: Url;
  timestamps_source: "native"|"whisper" | null;
  words: { word: string; start_ms: number; end_ms: number }[];
}
export interface Narration {
  scenes: NarrationScene[];
  subtitle: { enabled: boolean; style: "classic"|"karaoke"; max_words: number } | null; // resolved.settings.subtitle da cena 1
}
export interface AssetFile {                 // E6
  key: string; url: Url;
  kind: "image"|"video"|"audio"|"font"|"other";   // pela extensão
  origin: "prepare"|"library"|"transition";       // contents/<uid>/assets | assets/ | contents/<uid>/transitions
  size_bytes: number | null;          // null se não existe
  used_by: number[];                  // posições de cena (vazio p/ transição e arquivo não referenciado)
}
export interface PublicationList { any_in_progress: boolean; total: number; items: Publication[] } // E7

// Remote assets (contrato viewer-remote-assets, seção 4.4); API /remote-assets via proxy.
export interface RemoteAssetItem {
  id: number; slug: string; name: string; description: string | null;
  created_at: ISO; updated_at: ISO; media_count: number; media_valid: number;
}
export interface RemoteMedia {
  id: number; asset_slug: string; url: string; type: "image" | "video";
  extension: string | null; is_invalid: boolean; last_used: ISO | null; created_at: ISO;
}
export interface RemoteAssetDetail extends RemoteAssetItem { media: RemoteMedia[] }
