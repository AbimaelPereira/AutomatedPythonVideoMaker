/** D1 e R2 locais (miniflare, em memória) + Graph API simulada. Nenhuma chamada de rede externa. */
import { readFileSync } from "node:fs";
import { Miniflare } from "miniflare";
import { vi } from "vitest";
import worker from "../src/index.js";

export const API_KEY = "chave-de-teste";
export const TOKEN = "IGQ-token-de-teste";
export const IG = "17840000000000000";
export const ORIGEM = "https://publisher.exemplo.workers.dev";
export const GRAPH = "https://graph.test/v0";
// vetor gerado em Python (cryptography.AESGCM): chave = bytes 0..31, iv = bytes 100..111
export const TOKEN_KEY = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8=";
export const TOKEN_ENC = "ZGVmZ2hpamtsbW5vAVyPSw2GPftQTzuN9xEPjjanb2wbBvI85ImdaupaNl2h8Q==";

export async function ambiente() {
  const mf = new Miniflare({
    modules: true,
    script: "export default {}",
    compatibilityDate: "2025-11-01",
    d1Databases: ["DB"],
    r2Buckets: ["R2"],
  });
  const DB = await mf.getD1Database("DB");
  const sql = readFileSync(new URL("../migrations/0001_init.sql", import.meta.url), "utf8").replace(/--.*$/gm, "");
  for (const s of sql.split(";").map((x) => x.trim()).filter(Boolean)) await DB.prepare(s).run();
  const env = { DB, R2: await mf.getR2Bucket("R2"), PUBLISHER_API_KEY: API_KEY, TOKEN_KEY, GRAPH_BASE: GRAPH };
  return { mf, env };
}

export async function limpar(env) {
  await env.DB.prepare("DELETE FROM posts").run();
  await env.DB.prepare("DELETE FROM accounts").run();
  const { objects } = await env.R2.list();
  if (objects.length) await env.R2.delete(objects.map((o) => o.key));
}

export function chamar(env, metodo, caminho, corpo, { chave = API_KEY, headers = {} } = {}) {
  return worker.fetch(
    new Request(ORIGEM + caminho, {
      method: metodo,
      headers: { ...(chave ? { Authorization: `Bearer ${chave}` } : {}), ...headers },
      body: corpo === undefined ? undefined : JSON.stringify(corpo),
    }),
    env,
  );
}

export async function cron(env) {
  const pendentes = [];
  await worker.scheduled({ cron: "* * * * *" }, env, { waitUntil: (p) => pendentes.push(p) });
  await Promise.all(pendentes);
}

export async function criar(env, id, extra = {}) {
  const tipo = extra.media_type || "reels";
  const keys = extra.r2_keys || [`ig/${id}/0.${tipo === "reels" ? "mp4" : "jpg"}`];
  for (const k of keys) await env.R2.put(k, "0123456789");
  return chamar(env, "POST", "/posts", { id, ig_user_id: IG, media_type: tipo, caption: "legenda", r2_keys: keys, ...extra });
}

export const conta = (env) => chamar(env, "PUT", `/accounts/${IG}`, { token_enc: TOKEN_ENC, expires_at: "2027-01-01T00:00:00Z" });
export const linha = (env, id) => env.DB.prepare("SELECT * FROM posts WHERE id = ?").bind(id).first();
export const existe = async (env, k) => (await env.R2.head(k)) !== null;
/** Vence o backoff/trava para a próxima execução do cron. */
export const vencer = (env) => env.DB.prepare("UPDATE posts SET next_attempt_at = NULL").run();

/** Graph simulada: guarda as chamadas; os ganchos permitem injetar status e falhas. */
export function graphFalsa() {
  const g = {
    chamadas: [],
    containers: new Map(),
    publicados: [],
    status: null, // (id, container) => resposta do GET de status
    aoCriar: null, // (campos) => resposta alternativa
    aoPublicar: null, // (container) => resposta alternativa
  };
  let n = 0;
  vi.stubGlobal("fetch", async (entrada, init = {}) => {
    const url = new URL(entrada);
    if (!url.href.startsWith(GRAPH)) throw new Error(`rede real proibida nos testes: ${url.host}`);
    const metodo = init.method || "GET";
    const campos = Object.fromEntries(metodo === "GET" ? url.searchParams : init.body);
    const caminho = url.pathname.slice(new URL(GRAPH).pathname.length + 1);
    g.chamadas.push({ metodo, caminho, campos });
    if (campos.access_token !== TOKEN) return Response.json({ error: { message: "token inválido", code: 190 } }, { status: 400 });
    if (metodo === "POST" && caminho === `${IG}/media`) {
      const r = g.aoCriar?.(campos);
      if (r) return Response.json(r);
      const id = `c${++n}`;
      g.containers.set(id, { campos, status_code: "FINISHED" });
      return Response.json({ id });
    }
    if (metodo === "POST" && caminho === `${IG}/media_publish`) {
      const c = g.containers.get(campos.creation_id);
      const r = g.aoPublicar?.(c);
      if (r) return Response.json(r);
      c.status_code = "PUBLISHED";
      g.publicados.push(campos.creation_id);
      return Response.json({ id: `m-${campos.creation_id}` });
    }
    if (g.containers.has(caminho)) {
      const c = g.containers.get(caminho);
      return Response.json(g.status?.(caminho, c) || { status_code: c.status_code });
    }
    if (caminho.startsWith("m-")) return Response.json({ permalink: `https://instagram.test/p/${caminho}` });
    return Response.json({ error: { message: "objeto não existe", code: 100 } }, { status: 400 });
  });
  g.criados = () => g.chamadas.filter((c) => c.metodo === "POST" && c.caminho === `${IG}/media`);
  g.tentativas = () => g.chamadas.filter((c) => c.caminho === `${IG}/media_publish`);
  return g;
}
