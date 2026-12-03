/** Rotas HTTP. Todas exigem Bearer PUBLISHER_API_KEY, exceto /m/*. */
import { decifrarToken, iguais } from "./crypto.js";

const TIPOS = ["reels", "image", "carousel", "story"];
const ID = /^[A-Za-z0-9_-]{1,64}$/;
const IG_ID = /^\d{1,32}$/;
const CHAVE_MIDIA = /^ig\/[A-Za-z0-9_-]{1,64}\/[A-Za-z0-9_-][A-Za-z0-9._-]*$/;
const COM_FUSO = /^\d{4}-\d\d-\d\dT.*(Z|[+-]\d\d:?\d\d)$/i;
const MIME = { jpg: "image/jpeg", jpeg: "image/jpeg", png: "image/png", mp4: "video/mp4", mov: "video/quicktime", m4v: "video/mp4" };

const json = (dados, status = 200) => Response.json(dados, { status });
const erro = (status, mensagem) => json({ error: mensagem }, status);
const vazio = () => new Response(null, { status: 204 });
const iso = () => new Date().toISOString();

export async function atender(req, env) {
  const url = new URL(req.url);
  const caminho = url.pathname;
  if (caminho.startsWith("/m/")) return midia(req, env, caminho.slice(3));

  const auth = req.headers.get("Authorization") || "";
  if (!env.PUBLISHER_API_KEY || !(await iguais(auth, `Bearer ${env.PUBLISHER_API_KEY}`))) return erro(401, "não autorizado");

  let m;
  if ((m = caminho.match(/^\/accounts\/([^/]+)$/)) && req.method === "PUT") return salvarConta(req, env, m[1]);
  if (caminho === "/posts" && req.method === "POST") return criarPost(req, env, url.origin);
  if ((m = caminho.match(/^\/posts\/([^/]+)$/)) && req.method === "DELETE") return apagarPost(env, m[1]);
  if (caminho === "/results" && req.method === "GET") return resultados(env);
  if (caminho === "/results/ack" && req.method === "POST") return confirmar(req, env);
  return erro(404, "rota não encontrada");
}

async function corpo(req) {
  try {
    const j = await req.json();
    return j && typeof j === "object" && !Array.isArray(j) ? j : null;
  } catch {
    return null;
  }
}

/** ISO com fuso → ISO UTC; null/ausente → null; inválido → undefined. */
function dataUtc(v) {
  if (v == null) return null;
  if (typeof v !== "string" || !COM_FUSO.test(v) || Number.isNaN(Date.parse(v))) return undefined;
  return new Date(v).toISOString();
}

async function salvarConta(req, env, igId) {
  if (!IG_ID.test(igId)) return erro(400, "ig_user_id inválido");
  const b = await corpo(req);
  if (!b || typeof b.token_enc !== "string") return erro(400, "token_enc obrigatório");
  const expira = dataUtc(b.expires_at);
  if (expira === undefined) return erro(400, "expires_at deve ser ISO com fuso");
  try {
    await decifrarToken(b.token_enc, env.TOKEN_KEY);
  } catch {
    return erro(400, "token_enc não decifra com TOKEN_KEY");
  }
  await env.DB.prepare(
    `INSERT INTO accounts (ig_user_id, token_enc, expires_at, updated_at) VALUES (?, ?, ?, ?)
     ON CONFLICT (ig_user_id) DO UPDATE SET token_enc = excluded.token_enc,
       expires_at = excluded.expires_at, updated_at = excluded.updated_at`,
  ).bind(igId, b.token_enc, expira, iso()).run();
  return vazio();
}

function validarPost(b) {
  if (!b) return "corpo JSON inválido";
  if (typeof b.id !== "string" || !ID.test(b.id)) return "id inválido";
  if (typeof b.ig_user_id !== "string" || !IG_ID.test(b.ig_user_id)) return "ig_user_id inválido (string numérica)";
  if (!TIPOS.includes(b.media_type)) return "media_type inválido";
  if (b.caption != null && (typeof b.caption !== "string" || [...b.caption].length > 2200)) return "caption inválida (máx. 2200)";
  if (b.share_to_feed != null && ![true, false, 0, 1].includes(b.share_to_feed)) return "share_to_feed deve ser boolean";
  if (b.cover_offset_ms != null && !(Number.isInteger(b.cover_offset_ms) && b.cover_offset_ms >= 0)) return "cover_offset_ms inválido";
  const k = b.r2_keys;
  if (!Array.isArray(k) || !k.every((x) => typeof x === "string" && CHAVE_MIDIA.test(x) && x.startsWith(`ig/${b.id}/`)))
    return "r2_keys deve ser lista de chaves ig/<id>/<arquivo>";
  const [min, max] = b.media_type === "carousel" ? [2, 10] : [1, 1];
  if (k.length < min || k.length > max) return `${b.media_type}: quantidade de arquivos deve ser de ${min} a ${max}`;
  if (b.media_type === "reels" && !/\.(mp4|mov|m4v)$/i.test(k[0])) return "reels exige vídeo";
  return null;
}

async function criarPost(req, env, origem) {
  const b = await corpo(req);
  const problema = validarPost(b);
  if (problema) return erro(400, problema);
  const quando = dataUtc(b.scheduled_at);
  if (quando === undefined) return erro(400, "scheduled_at deve ser ISO com fuso");
  const agora = iso();
  const r = await env.DB.prepare(
    `INSERT INTO posts (id, ig_user_id, media_type, caption, share_to_feed, cover_offset_ms, r2_keys, media_base,
       scheduled_at, status, created_at, updated_at)
     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?) ON CONFLICT (id) DO NOTHING`,
  ).bind(
    b.id, b.ig_user_id, b.media_type, b.caption ?? null, (b.share_to_feed ?? true) ? 1 : 0, b.cover_offset_ms ?? null,
    JSON.stringify(b.r2_keys), origem, quando, agora, agora,
  ).run();
  const post = await env.DB.prepare("SELECT r2_keys, media_base FROM posts WHERE id = ?").bind(b.id).first();
  const media_urls = JSON.parse(post.r2_keys).map((k) => `${post.media_base}/m/${k}`);
  return json({ id: b.id, media_urls }, r.meta.changes ? 201 : 200);
}

/**
 * Cancela (fica como lápide por 30 dias, p/ um POST repetido ou atrasado não ressuscitar) e apaga a mídia.
 * Id desconhecido também ganha lápide: o POST dele pode ainda estar a caminho. O INSERT vem antes do
 * UPDATE, então um POST concorrente ou perde para a lápide ou é cancelado em seguida.
 */
async function apagarPost(env, id) {
  if (!ID.test(id)) return vazio(); // nunca seria aceito no POST
  const agora = iso();
  await env.DB.prepare(
    `INSERT INTO posts (id, ig_user_id, media_type, r2_keys, media_base, status, created_at, updated_at)
     VALUES (?, '', '', '[]', '', 'canceled', ?, ?) ON CONFLICT (id) DO NOTHING`,
  ).bind(id, agora, agora).run();
  await env.DB.prepare(
    `UPDATE posts SET status = 'canceled', next_attempt_at = NULL, updated_at = ?
      WHERE id = ? AND status IN ('pending','processing','failed') AND published_flag = 0`,
  ).bind(agora, id).run();
  const post = await env.DB.prepare("SELECT status, r2_keys FROM posts WHERE id = ?").bind(id).first();
  // 409 inclui failed com published_flag: pode ter publicado; a linha fica até o ack de /results
  if (post.status !== "canceled") return erro(409, "publicado, em publicação ou pode ter publicado");
  const chaves = JSON.parse(post.r2_keys);
  if (chaves.length) await env.R2.delete(chaves);
  return vazio();
}

async function resultados(env) {
  const { results } = await env.DB.prepare(
    `SELECT id, status, external_id, external_url, error, published_at FROM posts
      WHERE status IN ('published','failed') ORDER BY updated_at LIMIT 100`,
  ).all();
  return json(results);
}

async function confirmar(req, env) {
  const b = await corpo(req);
  if (!b || !Array.isArray(b.ids) || !b.ids.every((i) => typeof i === "string")) return erro(400, "ids deve ser lista de strings");
  if (b.ids.length) {
    const sql = env.DB.prepare("DELETE FROM posts WHERE id = ? AND status IN ('published','failed')");
    await env.DB.batch(b.ids.map((i) => sql.bind(i)));
  }
  return vazio();
}

/** Stream do R2 para a Graph API. Só o prefixo ig/ (o bucket `general` é compartilhado). */
async function midia(req, env, chave) {
  if (req.method !== "GET" && req.method !== "HEAD") return erro(405, "método não permitido");
  if (!CHAVE_MIDIA.test(chave)) return erro(404, "não encontrado");
  const info = await env.R2.head(chave);
  if (!info) return erro(404, "não encontrado");
  const headers = new Headers({
    "Content-Type": info.httpMetadata?.contentType || MIME[chave.split(".").pop().toLowerCase()] || "application/octet-stream",
    "Accept-Ranges": "bytes",
    "Content-Length": String(info.size),
  });
  const faixa = lerFaixa(req.headers.get("Range"), info.size);
  if (faixa === false) return new Response(null, { status: 416, headers: { "Content-Range": `bytes */${info.size}` } });
  if (faixa) {
    headers.set("Content-Range", `bytes ${faixa.offset}-${faixa.offset + faixa.length - 1}/${info.size}`);
    headers.set("Content-Length", String(faixa.length));
  }
  const status = faixa ? 206 : 200;
  if (req.method === "HEAD") return new Response(null, { status, headers });
  const obj = await env.R2.get(chave, faixa ? { range: faixa } : undefined);
  if (!obj) return erro(404, "não encontrado");
  return new Response(obj.body, { status, headers });
}

/** null = sem faixa (ou formato ignorado); false = insatisfazível. */
function lerFaixa(h, tamanho) {
  const m = /^bytes=(\d*)-(\d*)$/.exec(h || "");
  if (!m || (!m[1] && !m[2])) return null;
  if (!m[1]) {
    const n = Math.min(Number(m[2]), tamanho);
    return n ? { offset: tamanho - n, length: n } : false;
  }
  const ini = Number(m[1]);
  const fim = m[2] ? Math.min(Number(m[2]), tamanho - 1) : tamanho - 1;
  return ini < tamanho && fim >= ini ? { offset: ini, length: fim - ini + 1 } : false;
}
