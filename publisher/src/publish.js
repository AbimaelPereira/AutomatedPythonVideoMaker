/**
 * Cron: publica os posts vencidos. Uma etapa por execução:
 *   1) cria o container (carousel: filhos + pai)  2) quando FINISHED, media_publish.
 * published_flag é gravado ANTES do media_publish: a partir daí o container nunca é recriado
 * (o media_publish às vezes publica E devolve erro) → sem post duplicado.
 * Trava: status=processing + next_attempt_at no futuro; escritas só valem se status continua processing
 * (um DELETE no meio cancela de verdade).
 */
import { decifrarToken } from "./crypto.js";
import { clienteGraph } from "./graph.js";

export const MAX_TENTATIVAS = 5;
const BACKOFF_MIN = [1, 5, 30, 30];
const TRAVA_MS = 5 * 60_000;
const POR_EXECUCAO = 10;
const GUARDA_CANCELADOS_MS = 30 * 24 * 3600_000;
const OBJETO_INEXISTENTE = 100; // code da Graph quando o container não existe mais

const iso = (ms = Date.now()) => new Date(ms).toISOString();
const eVideo = (chave) => /\.(mp4|mov|m4v)$/i.test(chave);

export async function rodar(env) {
  const agora = iso();
  await env.DB.prepare("DELETE FROM posts WHERE status = 'canceled' AND updated_at < ?")
    .bind(iso(Date.now() - GUARDA_CANCELADOS_MS)).run();
  const { results } = await env.DB.prepare(
    `SELECT id FROM posts WHERE status IN ('pending','processing')
       AND (scheduled_at IS NULL OR scheduled_at <= ?1)
       AND (next_attempt_at IS NULL OR next_attempt_at <= ?1)
     ORDER BY updated_at LIMIT ${POR_EXECUCAO}`, // rodízio: container demorado não trava a fila
  ).bind(agora).all();
  for (const { id } of results) {
    try {
      const post = await reservar(env, id);
      if (post) await processar(env, post);
    } catch (e) {
      console.log(`${id}: falha interna: ${e.message}`); // a trava vence e outra execução retoma
    }
  }
}

async function reservar(env, id) {
  const agora = iso();
  return env.DB.prepare(
    `UPDATE posts SET status = 'processing', next_attempt_at = ?1, updated_at = ?2
      WHERE id = ?3 AND status IN ('pending','processing') AND (next_attempt_at IS NULL OR next_attempt_at <= ?2)
     RETURNING *`,
  ).bind(iso(Date.now() + TRAVA_MS), agora, id).first();
}

/** Grava campos se o post continua em processamento. Devolve false se foi cancelado no meio. */
async function salvar(env, id, campos) {
  const c = { ...campos, updated_at: iso() };
  const nomes = Object.keys(c);
  const r = await env.DB.prepare(
    `UPDATE posts SET ${nomes.map((n) => `${n} = ?`).join(", ")} WHERE id = ? AND status = 'processing'`,
  ).bind(...nomes.map((n) => c[n]), id).run();
  return r.meta.changes > 0;
}

async function processar(env, post) {
  let graph;
  try {
    const conta = await env.DB.prepare("SELECT token_enc FROM accounts WHERE ig_user_id = ?").bind(post.ig_user_id).first();
    if (!conta) throw new Error("conta não cadastrada no publisher");
    graph = clienteGraph(env, await decifrarToken(conta.token_enc, env.TOKEN_KEY));
  } catch (e) {
    return falhar(env, post, e);
  }
  return post.container_id ? publicar(env, graph, post) : preparar(env, graph, post);
}

async function preparar(env, graph, post) {
  try {
    const id = await criarContainer(env, graph, post);
    if (id) await salvar(env, post.id, { container_id: id, next_attempt_at: null, error: null });
  } catch (e) {
    await falhar(env, post, e, { container_id: null });
  }
}

/** Devolve o id do container a publicar, ou null se o post foi cancelado no meio. */
async function criarContainer(env, graph, post) {
  const chaves = JSON.parse(post.r2_keys);
  const urls = chaves.map((k) => `${post.media_base}/m/${k}`);
  const midia = (i) => (eVideo(chaves[i]) ? { video_url: urls[i] } : { image_url: urls[i] });
  const novo = async (campos) => (await graph("POST", `${post.ig_user_id}/media`, campos)).id;
  const legenda = post.caption ? { caption: post.caption } : {};

  if (post.media_type === "reels") {
    return novo({
      media_type: "REELS", video_url: urls[0], ...legenda,
      share_to_feed: post.share_to_feed ? "true" : "false",
      ...(post.cover_offset_ms == null ? {} : { thumb_offset: String(post.cover_offset_ms) }),
    });
  }
  if (post.media_type === "story") return novo({ media_type: "STORIES", ...midia(0) });
  if (post.media_type === "image") return novo({ ...midia(0), ...legenda });

  const filhos = [];
  for (let i = 0; i < urls.length; i++) {
    filhos.push(await novo({ ...midia(i), ...(eVideo(chaves[i]) ? { media_type: "VIDEO" } : {}), is_carousel_item: "true" }));
    if (!(await salvar(env, post.id, { children_ids: JSON.stringify(filhos) }))) return null;
  }
  return novo({ media_type: "CAROUSEL", children: filhos.join(","), ...legenda });
}

async function publicar(env, graph, post) {
  // external_id gravado = media_publish deu certo e a execução morreu antes de concluir
  if (post.external_id) return concluir(env, graph, post, post.external_id);
  let st;
  try {
    st = await graph("GET", post.container_id, { fields: "status_code,status" });
  } catch (e) {
    // já tentou publicar e o container não existe mais = foi publicado
    if (post.published_flag && e.code === OBJETO_INEXISTENTE) return concluir(env, graph, post, null);
    return falhar(env, post, e);
  }
  if (st.status_code === "PUBLISHED") return concluir(env, graph, post, null);
  if (st.status_code === "IN_PROGRESS") return salvar(env, post.id, { next_attempt_at: null });
  if (st.status_code !== "FINISHED") {
    const erro = new Error(`container ${st.status_code}: ${st.status || ""}`);
    // depois de tentar publicar nunca recria: encerra e pede conferência
    if (post.published_flag) return falhar(env, post, erro, {}, true);
    return falhar(env, post, erro, { container_id: null });
  }
  if (!(await salvar(env, post.id, { published_flag: 1 }))) return; // cancelado antes de publicar
  post.published_flag = 1;
  let midiaId;
  try {
    midiaId = (await graph("POST", `${post.ig_user_id}/media_publish`, { creation_id: post.container_id })).id;
  } catch (e) {
    e.message = `media_publish: ${e.message}`;
    return falhar(env, post, e); // mantém o container: a próxima execução confere o status
  }
  return concluir(env, graph, post, midiaId);
}

/** `published` só é gravado depois da tentativa de permalink: /results + ack apagam a linha. */
async function concluir(env, graph, post, midiaId) {
  // guarda o id antes do permalink (status segue processing): se a execução morrer, retoma sem republicar
  if (midiaId && !(await salvar(env, post.id, { external_id: midiaId }))) return;
  let url = null;
  // story: a Graph não dá permalink útil (some em 24h)
  if (midiaId && post.media_type !== "story") {
    try {
      url = (await graph("GET", midiaId, { fields: "permalink" })).permalink || null;
    } catch (e) {
      console.log(`${post.id}: publicado, sem permalink: ${e.message}`);
    }
  }
  const salvo = await salvar(env, post.id, {
    status: "published", external_id: midiaId, external_url: url, error: null,
    published_at: iso(), next_attempt_at: null,
  });
  if (!salvo) return;
  console.log(`${post.id}: publicado`);
  try {
    await env.R2.delete(JSON.parse(post.r2_keys));
  } catch (e) {
    console.log(`${post.id}: não apagou o R2 (o lifecycle cobre): ${e.message}`);
  }
}

async function falhar(env, post, erro, campos = {}, definitivo = false) {
  const tentativas = post.attempts + 1;
  const fim = definitivo || tentativas >= MAX_TENTATIVAS;
  let msg = String(erro.message);
  // preserva o erro do media_publish: as falhas seguintes sobrescreveriam a causa
  const anterior = post.published_flag && /media_publish: [^|]*/.exec(post.error || "")?.[0].trim();
  if (anterior && !msg.includes(anterior)) msg = `${msg} | ${anterior}`;
  if (fim && post.published_flag) msg = `conferir no Instagram antes de reenviar (pode ter publicado): ${msg}`;
  console.log(`${post.id}: erro ${tentativas}/${MAX_TENTATIVAS}: ${msg}`);
  await salvar(env, post.id, {
    ...campos,
    attempts: tentativas,
    error: msg.slice(0, 500),
    status: fim ? "failed" : "processing",
    next_attempt_at: fim ? null : iso(Date.now() + BACKOFF_MIN[tentativas - 1] * 60_000),
  });
}
