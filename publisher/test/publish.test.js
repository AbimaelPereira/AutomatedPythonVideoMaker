import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ORIGEM, TOKEN, ambiente, chamar, conta, criar, cron, existe, graphFalsa, limpar, linha, vencer,
} from "./helpers.js";

let mf, env, g;
beforeAll(async () => ({ mf, env } = await ambiente()));
afterAll(() => mf.dispose());
beforeEach(async () => {
  await limpar(env);
  g = graphFalsa();
  await conta(env);
  vi.spyOn(console, "log").mockImplementation(() => {});
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const erroGraph = (message, code = 2) => ({ error: { message, code } });

describe("cron: publicação", () => {
  it("reels: container → status → media_publish → permalink; apaga o R2", async () => {
    await criar(env, "p1", { share_to_feed: false, cover_offset_ms: 1500 });
    await cron(env);
    expect(g.criados()[0].campos).toMatchObject({
      media_type: "REELS", video_url: `${ORIGEM}/m/ig/p1/0.mp4`, caption: "legenda",
      share_to_feed: "false", thumb_offset: "1500",
    });
    expect(g.publicados).toEqual([]);
    expect(await existe(env, "ig/p1/0.mp4")).toBe(true);
    await cron(env);
    const p = await linha(env, "p1");
    expect(p).toMatchObject({ status: "published", external_id: "m-c1", external_url: "https://instagram.test/p/m-c1", error: null });
    expect(p.published_at).toBeTruthy();
    expect(await existe(env, "ig/p1/0.mp4")).toBe(false);
    await cron(env);
    expect(g.publicados).toEqual(["c1"]);
  });

  it("imagem usa image_url", async () => {
    await criar(env, "p1", { media_type: "image" });
    await cron(env);
    expect(g.criados()[0].campos).toMatchObject({ image_url: `${ORIGEM}/m/ig/p1/0.jpg`, caption: "legenda" });
    expect(g.criados()[0].campos.media_type).toBeUndefined();
  });

  it("carousel cria filhos e depois o pai", async () => {
    const r2_keys = ["ig/p1/0.jpg", "ig/p1/1.jpg", "ig/p1/2.jpg"];
    await criar(env, "p1", { media_type: "carousel", r2_keys });
    await cron(env);
    const c = g.criados();
    expect(c).toHaveLength(4);
    expect(c.slice(0, 3).map((x) => x.campos.is_carousel_item)).toEqual(["true", "true", "true"]);
    expect(c[3].campos).toMatchObject({ media_type: "CAROUSEL", children: "c1,c2,c3", caption: "legenda" });
    expect(await linha(env, "p1")).toMatchObject({ container_id: "c4", children_ids: '["c1","c2","c3"]' });
    await cron(env);
    expect(g.publicados).toEqual(["c4"]);
    for (const k of r2_keys) expect(await existe(env, k)).toBe(false);
  });

  it("story: grava external_id, sem external_url", async () => {
    await criar(env, "p1", { media_type: "story", r2_keys: ["ig/p1/0.mp4"] });
    await cron(env);
    await cron(env);
    expect(g.criados()[0].campos).toMatchObject({ media_type: "STORIES", video_url: `${ORIGEM}/m/ig/p1/0.mp4` });
    expect(await linha(env, "p1")).toMatchObject({ status: "published", external_id: "m-c1", external_url: null });
  });

  it("respeita scheduled_at", async () => {
    await criar(env, "p1", { scheduled_at: new Date(Date.now() + 3600_000).toISOString() });
    await cron(env);
    expect(g.chamadas).toEqual([]);
    expect((await linha(env, "p1")).status).toBe("pending");
  });

  it("IN_PROGRESS espera sem contar tentativa", async () => {
    await criar(env, "p1");
    await cron(env);
    g.status = () => ({ status_code: "IN_PROGRESS" });
    await cron(env);
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({ status: "processing", attempts: 0, next_attempt_at: null });
    expect(g.publicados).toEqual([]);
  });

  it("execuções simultâneas não publicam em dobro", async () => {
    await criar(env, "p1");
    await Promise.all([cron(env), cron(env)]);
    expect(g.criados()).toHaveLength(1);
    await Promise.all([cron(env), cron(env)]);
    expect(g.tentativas()).toHaveLength(1);
  });
});

describe("cron: sem post duplicado", () => {
  const publicaMasErra = (c) => {
    c.status_code = "PUBLISHED";
    return erroGraph("erro inesperado");
  };

  it("media_publish publica e devolve erro → confirma pelo status, sem repetir", async () => {
    g.aoPublicar = publicaMasErra;
    await criar(env, "p1");
    await cron(env);
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({ status: "processing", published_flag: 1, container_id: "c1", attempts: 1 });
    await vencer(env);
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({ status: "published", external_id: null, error: null });
    expect(g.tentativas()).toHaveLength(1);
    expect(g.criados()).toHaveLength(1);
    expect(await existe(env, "ig/p1/0.mp4")).toBe(false);
  });

  it("published só aparece em /results depois da tentativa de permalink", async () => {
    await criar(env, "p1");
    await cron(env);
    const original = globalThis.fetch;
    let durante;
    vi.stubGlobal("fetch", async (u, init) => {
      if (String(u).includes("fields=permalink")) {
        durante = await (await chamar(env, "GET", "/results")).json();
        await chamar(env, "POST", "/results/ack", { ids: ["p1"] });
      }
      return original(u, init);
    });
    await cron(env);
    expect(durante).toEqual([]);
    const [r] = await (await chamar(env, "GET", "/results")).json();
    expect(r).toMatchObject({ id: "p1", external_id: "m-c1", external_url: "https://instagram.test/p/m-c1" });
  });

  it("execução morre antes de concluir → retoma o permalink sem republicar", async () => {
    await criar(env, "p1");
    await cron(env);
    const DB = {
      prepare: (sql) => {
        if (sql.includes("published_at = ?")) throw new Error("queda");
        return env.DB.prepare(sql);
      },
    };
    await cron({ ...env, DB });
    expect(await linha(env, "p1")).toMatchObject({ status: "processing", published_flag: 1, external_id: "m-c1" });
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(409);
    g.containers.get("c1").status_code = "FINISHED"; // mesmo com status atrasado, não republica
    await vencer(env);
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({
      status: "published", external_id: "m-c1", external_url: "https://instagram.test/p/m-c1",
    });
    expect(g.tentativas()).toHaveLength(1);
    expect(g.criados()).toHaveLength(1);
  });

  it("container sumiu após publicar → publicado", async () => {
    g.aoPublicar = () => erroGraph("timeout");
    await criar(env, "p1");
    await cron(env);
    await cron(env);
    g.containers.clear();
    await vencer(env);
    await cron(env);
    expect((await linha(env, "p1")).status).toBe("published");
    expect(g.criados()).toHaveLength(1);
  });

  it("erro passageiro no status após publicar não conclui nem recria", async () => {
    g.aoPublicar = () => erroGraph("timeout");
    await criar(env, "p1");
    await cron(env);
    await cron(env);
    g.status = () => erroGraph("instabilidade", 2);
    await vencer(env);
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({ status: "processing", container_id: "c1", attempts: 2 });
  });

  it("container EXPIRED após tentar publicar → failed, sem recriar", async () => {
    g.aoPublicar = () => erroGraph("timeout");
    await criar(env, "p1");
    await cron(env);
    await cron(env);
    g.status = () => ({ status_code: "EXPIRED" });
    await vencer(env);
    await cron(env);
    const p = await linha(env, "p1");
    expect(p.status).toBe("failed");
    expect(p.error).toMatch(/conferir no Instagram/);
    expect(p.error).toMatch(/media_publish: instagram: timeout/);
    expect(g.criados()).toHaveLength(1);
    // DELETE não apaga: o resultado segue entregue até o ack
    expect((await chamar(env, "DELETE", "/posts/p1")).status).toBe(409);
    const [r] = await (await chamar(env, "GET", "/results")).json();
    expect(r).toMatchObject({ id: "p1", status: "failed" });
    expect(r.error).toMatch(/conferir no Instagram/);
    expect((await chamar(env, "POST", "/results/ack", { ids: ["p1"] })).status).toBe(204);
    expect(await linha(env, "p1")).toBeNull();
  });
});

describe("cron: erros", () => {
  it("backoff 1/5/30/30 min e failed na 5ª tentativa", async () => {
    g.aoCriar = () => erroGraph("mídia recusada");
    await criar(env, "p1");
    for (const [i, min] of [1, 5, 30, 30].entries()) {
      const antes = Date.now();
      await cron(env);
      const p = await linha(env, "p1");
      expect(p).toMatchObject({ status: "processing", attempts: i + 1 });
      expect(Math.round((Date.parse(p.next_attempt_at) - antes) / 60_000)).toBe(min);
      await cron(env); // dentro do backoff: nada
      expect(g.criados()).toHaveLength(i + 1);
      await vencer(env);
    }
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({ status: "failed", attempts: 5, error: "instagram: mídia recusada" });
    const [r] = await (await chamar(env, "GET", "/results")).json();
    expect(r).toMatchObject({ id: "p1", status: "failed", published_at: null });
  });

  it("container ERROR antes de publicar é recriado", async () => {
    await criar(env, "p1");
    await cron(env);
    g.containers.get("c1").status_code = "ERROR";
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({ container_id: null, attempts: 1 });
    await vencer(env);
    await cron(env);
    await cron(env);
    expect(g.publicados).toEqual(["c2"]);
  });

  it("conta ausente vira erro", async () => {
    await env.DB.prepare("DELETE FROM accounts").run();
    await criar(env, "p1");
    await cron(env);
    expect(await linha(env, "p1")).toMatchObject({ attempts: 1, error: "conta não cadastrada no publisher" });
    expect(g.chamadas).toEqual([]);
  });

  it("token não aparece no erro", async () => {
    vi.stubGlobal("fetch", async (u, init) => {
      throw new Error(`falhou ${u} ${init?.body}`);
    });
    await criar(env, "p1");
    await cron(env);
    const { error } = await linha(env, "p1");
    expect(error).toContain("falha de rede");
    expect(error).not.toContain(TOKEN);
  });

  it("DELETE durante a criação do container impede a publicação", async () => {
    await criar(env, "p1", { media_type: "carousel", r2_keys: ["ig/p1/0.jpg", "ig/p1/1.jpg"] });
    const original = globalThis.fetch;
    vi.stubGlobal("fetch", async (u, init) => {
      const r = await original(u, init);
      await chamar(env, "DELETE", "/posts/p1");
      return r;
    });
    await cron(env);
    await cron(env);
    expect((await linha(env, "p1")).status).toBe("canceled");
    expect(g.criados()).toHaveLength(1);
    expect(g.publicados).toEqual([]);
  });

  it("limpa cancelados com mais de 30 dias", async () => {
    await criar(env, "p1");
    await env.DB.prepare("UPDATE posts SET status = 'canceled', updated_at = '2020-01-01T00:00:00.000Z'").run();
    await cron(env);
    expect(await linha(env, "p1")).toBeNull();
  });
});
