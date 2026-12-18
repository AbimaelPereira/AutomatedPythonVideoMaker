/** Mensagem de erro para mostrar na tela (HttpError ou falha de rede). */
export function errorText(e: unknown): string {
  if (e instanceof Error && e.name !== "AbortError") return e.message;
  return "Sem resposta do servidor. Confira se o viewer e a API estão rodando.";
}

/** Slug no formato da API: minúsculas, números e `_` (ex.: "Teste QA" -> "teste_qa"). */
export function slugify(name: string): string {
  return name
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
}

/** Extrai http(s) de um texto colado (uma por linha, ou separadas por espaço), sem repetir. */
export function extractUrls(text: string): string[] {
  const found = text.match(/https?:\/\/[^\s"'<>,]+/g) ?? [];
  return [...new Set(found)];
}

const VIDEO_EXT = new Set(["mp4", "webm", "mov"]);

/** Tipo e extensão a partir da URL (a API aceita ambos, mas o padrão é imagem). */
export function mediaFields(url: string): { type: "image" | "video"; extension?: string } {
  const ext = url.split(/[?#]/)[0].split(".").pop()?.toLowerCase() ?? "";
  const valid = /^[a-z0-9]{1,10}$/.test(ext) && ext !== url.toLowerCase();
  return {
    type: VIDEO_EXT.has(ext) ? "video" : "image",
    ...(valid ? { extension: ext } : {}),
  };
}
