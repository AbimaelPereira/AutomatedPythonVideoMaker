import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { decifrarToken } from "../src/crypto.js";
import {
  IG, ORIGEM, TOKEN, TOKEN_ENC, TOKEN_KEY, ambiente, chamar, conta, criar, cron, existe, graphFalsa, limpar, linha,
} from "./helpers.js";

let mf, env;
beforeAll(async () => ({ mf, env } = await ambiente()));
afterAll(() => mf.dispose());
beforeEach(async () => {
  await limpar(env);
  graphFalsa();
});
afterEach(() => vi.unstubAllGlobals());

describe("auth", () => {
  it.each([
    ["PUT", `/accounts/${IG}`],
    ["POST", "/posts"],
    ["DELETE", "/posts/a"],
    ["GET", "/results"],
    ["POST", "/results/ack"],
    ["GET", "/qualquer"],
  ])("%s %s exige Bearer", async (metodo, caminho) => {
    expect((await chamar(env, metodo, caminho, undefined, { chave: null })).status).toBe(401);
    expect((await chamar(env, metodo, caminho, undefined, { chave: "errada" })).status).toBe(401);
  });

  it("sem PUBLISHER_API_KEY configurada nega tudo", async () => {
    const r = await chamar({ ...env, PUBLISHER_API_KEY: undefined }, "GET", "/results", undefined, { chave: "undefined" });
    expect(r.status).toBe(401);
  });
});

describe("contas", () => {
  it("decifra o vetor gerado em Python", async () => {
    expect(await decifrarToken(TOKEN_ENC, TOKEN_KEY)).toBe(TOKEN);
  });

  it("PUT grava e atualiza", async () => {
    expect((await conta(env)).status).toBe(204);
    expect((await conta(env)).status).toBe(204);
    const { results } = await env.DB.prepare("SELECT * FROM accounts").all();
    expect(results).toHaveLength(1);
    expect(results[0]).toMatchObject({ ig_user_id: IG, token_enc: TOKEN_ENC, expires_at: "2027-01-01T00:00:00.000Z" });
  });

  it("rejeita token_enc que não decifra", async () => {
    const r = await chamar(env, "PUT", `/accounts/${IG}`, { token_enc: btoa("x".repeat(40)), expires_at: null });
    expect(r.status).toBe(400);
  });
});

describe("POST /posts", () => {
  it("é idempotente pelo id", async () => {
    const a = await criar(env, "p1");
    expect(a.status).toBe(201);
    const corpo = await a.json();
    expect(corpo).toEqual({ id: "p1", media_urls: [`${ORIGEM}/m/ig/p1/0.mp4`] });
    const b = await criar(env, "p1", { caption: "outra" });
    expect(b.status).toBe(200);
    expect(await b.json()).toEqual(corpo);
    expect((await env.DB.prepare("SELECT COUNT(*) n FROM posts").first()).n).toBe(1);
    expect((await linha(env, "p1")).caption).toBe("legenda");
  });

  it("normaliza scheduled_at para UTC", async () => {
    await criar(env, "p1", { scheduled_at: "2027-01-01T10:00:00-03:00" });
    expect((await linha(env, "p1")).scheduled_at).toBe("2027-01-01T13:00:00.000Z");
  });

  it.each([
    ["chave fora de ig/<id>/", { r2_keys: ["agenda/x.json"] }],
    ["chave de outro post", { r2_keys: ["ig/outro/0.mp4"] }],
    ["reels com imagem", { r2_keys: ["ig/p1/0.jpg"] }],
    ["carousel com 1", { media_type: "carousel", r2_keys: ["ig/p1/0.jpg"] }],
    ["carousel com 11", { media_type: "carousel", r2_keys: Array.from({ length: 11 }, (_, i) => `ig/p1/${i}.jpg`) }],
    ["tipo desconhecido", { media_type: "live" }],
    ["data sem fuso", { scheduled_at: "2027-01-01T10:00:00" }],
    ["caption longa", { caption: "a".repeat(2201) }],
  ])("rejeita %s", async (_nome, extra) => {
    const r = await chamar(env, "POST", "/posts", { id: "p1", ig_user_id: IG, media_type: "reels", r2_keys: ["ig/p1/0.mp4"], ...extra });
    expect(r.status).toBe(400);
  });
});

describe("DELETE /posts/{id}", () => {
  it("cancela, apaga o R2 e não ressuscita com novo POST", async () => {
    await criar(env, "p1");
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(204);
    expect(await existe(env, "ig/p1/0.mp4")).toBe(false);
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(204);
    expect((await criar(env, "p1")).status).toBe(200);
    expect((await linha(env, "p1")).status).toBe("canceled");
  });

  it("inexistente → 204 com lápide; POST atrasado não reativa nem publica", async () => {
    const g = graphFalsa();
    await conta(env);
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(204);
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(204);
    expect((await linha(env, "p1")).status).toBe("canceled");
    const r = await criar(env, "p1");
    expect(r.status).toBe(200);
    expect(await r.json()).toEqual({ id: "p1", media_urls: [] });
    await cron(env);
    expect(g.chamadas).toEqual([]);
    expect((await linha(env, "p1")).status).toBe("canceled");
    expect(await (await chamar(env, "GET", "/results")).json()).toEqual([]);
  });

  it("lápide de id inexistente sai na limpeza de 30 dias", async () => {
    await chamar(env, "DELETE", "/posts/p1");
    await cron(env);
    expect(await linha(env, "p1")).not.toBeNull();
    await env.DB.prepare("UPDATE posts SET updated_at = '2020-01-01T00:00:00.000Z'").run();
    await cron(env);
    expect(await linha(env, "p1")).toBeNull();
  });

  it("POST e DELETE concorrentes terminam sempre cancelados", async () => {
    for (let i = 0; i < 10; i++) {
      const par = [() => criar(env, `c${i}`), () => chamar(env, "DELETE", `/posts/c${i}`)];
      if (i % 2) par.reverse();
      const respostas = await Promise.all(par.map((f) => f()));
      expect(respostas.every((r) => r.ok)).toBe(true);
      expect((await linha(env, `c${i}`)).status).toBe("canceled");
    }
  });

  it("failed sem media_publish tentado → 204", async () => {
    await criar(env, "p1");
    await env.DB.prepare("UPDATE posts SET status = 'failed'").run();
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(204);
    expect((await linha(env, "p1")).status).toBe("canceled");
  });

  it.each([["published", 0], ["processing", 1], ["failed", 1]])("%s (flag %i) → 409 e mantém a mídia", async (status, flag) => {
    await criar(env, "p1");
    await env.DB.prepare("UPDATE posts SET status = ?, published_flag = ?").bind(status, flag).run();
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(409);
    expect(await existe(env, "ig/p1/0.mp4")).toBe(true);
  });
});

describe("resultados", () => {
  it("lista só published/failed e o ack apaga só esses", async () => {
    for (const id of ["a", "b", "c"]) await criar(env, id);
    await env.DB.prepare("UPDATE posts SET status = 'published', external_id = 'm1' WHERE id = 'a'").run();
    await env.DB.prepare("UPDATE posts SET status = 'failed', error = 'x' WHERE id = 'b'").run();
    const lista = await (await chamar(env, "GET", "/results")).json();
    expect(lista.map((x) => x.id).sort()).toEqual(["a", "b"]);
    expect(Object.keys(lista[0]).sort()).toEqual(["error", "external_id", "external_url", "id", "published_at", "status"]);
    expect((await chamar(env, "POST", "/results/ack", { ids: ["a", "b", "c"] })).status).toBe(204);
    expect(await linha(env, "a")).toBeNull();
    expect(await linha(env, "b")).toBeNull();
    expect((await linha(env, "c")).status).toBe("pending");
  });

  it("ack sem lista → 400", async () => {
    expect((await chamar(env, "POST", "/results/ack", {})).status).toBe(400);
  });
});

describe("GET /m/*", () => {
  const get = (caminho, headers) => chamar(env, "GET", caminho, undefined, { chave: null, headers });

  it("serve a mídia sem auth", async () => {
    await env.R2.put("ig/p1/0.mp4", "0123456789");
    const r = await get("/m/ig/p1/0.mp4");
    expect(r.status).toBe(200);
    expect(r.headers.get("content-type")).toBe("video/mp4");
    expect(r.headers.get("content-length")).toBe("10");
    expect(await r.text()).toBe("0123456789");
  });

  it("atende Range", async () => {
    await env.R2.put("ig/p1/0.mp4", "0123456789");
    const r = await get("/m/ig/p1/0.mp4", { Range: "bytes=2-4" });
    expect(r.status).toBe(206);
    expect(r.headers.get("content-range")).toBe("bytes 2-4/10");
    expect(await r.text()).toBe("234");
    expect(await (await get("/m/ig/p1/0.mp4", { Range: "bytes=-3" })).text()).toBe("789");
    expect((await get("/m/ig/p1/0.mp4", { Range: "bytes=50-" })).status).toBe(416);
  });

  it("não expõe nada fora de ig/", async () => {
    await env.R2.put("agenda/segredo.json", "{}");
    for (const c of ["/m/agenda/segredo.json", "/m/ig/p1/../../agenda/segredo.json", "/m/ig/p1/%2e%2e%2fsegredo", "/m/ig/p1/nada.jpg"])
      expect([401, 404]).toContain((await get(c)).status);
  });
});
