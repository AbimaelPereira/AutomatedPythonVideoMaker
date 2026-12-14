export class HttpError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** GET que devolve o corpo como texto, para comparar respostas sem refazer a árvore. */
export async function getText(path: string, signal?: AbortSignal): Promise<string> {
  if (import.meta.env.VITE_MOCK) {
    const { mockGet } = await import("./mocks");
    return mockGet(path);
  }
  const res = await fetch(path, { signal, headers: { Accept: "application/json" } });
  if (!res.ok) {
    const detail = await res.json().then((b) => b?.detail).catch(() => null);
    throw new HttpError(res.status, typeof detail === "string" ? detail : `Erro ${res.status}`);
  }
  return res.text();
}

const enc = encodeURIComponent;

export const paths = {
  brands: () => "/api/brands",
  contents: (slug: string, query: string) => `/api/brands/${enc(slug)}/contents?${query}`,
  content: (slug: string, uid: string) => `/api/brands/${enc(slug)}/contents/${enc(uid)}`,
  contentPart: (slug: string, uid: string, part: "json" | "narration" | "assets") =>
    `${paths.content(slug, uid)}/${part}`,
  publications: (slug: string, query: string) => `/api/brands/${enc(slug)}/publications?${query}`,
};

/** Chaves do storage podem ter espaço, # ou ?, que quebrariam a URL. */
export function mediaSrc(url: string): string {
  return url.startsWith("/storage/") ? encodeURI(url).replace(/#/g, "%23").replace(/\?/g, "%3F") : url;
}
