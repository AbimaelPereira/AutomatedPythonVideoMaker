export class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** GET que devolve o corpo como texto, para comparar respostas sem refazer a árvore. */
export async function getText(path: string, signal?: AbortSignal): Promise<string> {
  const res = await fetch(path, { signal, headers: { Accept: "application/json" } });
  if (!res.ok) {
    const detail = await res.json().then((b) => b?.detail).catch(() => null);
    throw new HttpError(res.status, typeof detail === "string" ? detail : `Erro ${res.status}`);
  }
  return res.text();
}

/** GET que devolve JSON já tipado (mesmo tratamento de erro de `getText`). */
export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  return JSON.parse(await getText(path, signal)) as T;
}

/** Escrita JSON (POST/PATCH) ou sem corpo (DELETE). 204 devolve `undefined`. */
export async function send<T>(method: "POST" | "PATCH" | "DELETE", path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body !== undefined ? { "Content-Type": "application/json", Accept: "application/json" } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join("; ")
          : `Erro ${res.status}`;
    throw new HttpError(res.status, message || `Erro ${res.status}`);
  }
  return data as T;
}

const enc = encodeURIComponent;

export const paths = {
  brands: () => "/api/brands",
  contents: (slug: string, query: string) => `/api/brands/${enc(slug)}/contents?${query}`,
  content: (slug: string, uid: string) => `/api/brands/${enc(slug)}/contents/${enc(uid)}`,
  contentPart: (slug: string, uid: string, part: "json" | "narration" | "assets") =>
    `${paths.content(slug, uid)}/${part}`,
  publications: (slug: string, query: string) => `/api/brands/${enc(slug)}/publications?${query}`,
  remoteAssets: (q: string) => `/api/remote-assets${q ? `?q=${enc(q)}` : ""}`,
  remoteAsset: (slug: string) => `/api/remote-assets/${enc(slug)}`,
  remoteMedia: (slug: string) => `/api/remote-assets/${enc(slug)}/media`,
  remoteMediaItem: (slug: string, id: number) => `/api/remote-assets/${enc(slug)}/media/${id}`,
};
