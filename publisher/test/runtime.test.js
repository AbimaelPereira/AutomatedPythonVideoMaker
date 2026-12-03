/** Fumaça no runtime real (workerd local): cifra e stream do R2. */
import { fileURLToPath } from "node:url";
import { Miniflare } from "miniflare";
import { afterAll, beforeAll, expect, it } from "vitest";
import { API_KEY, IG, TOKEN_ENC, TOKEN_KEY } from "./helpers.js";

let mf;
beforeAll(async () => {
  mf = new Miniflare({
    modules: true,
    modulesRoot: fileURLToPath(new URL("../src", import.meta.url)),
    scriptPath: fileURLToPath(new URL("../src/index.js", import.meta.url)),
    modulesRules: [{ type: "ESModule", include: ["**/*.js"] }],
    compatibilityDate: "2025-11-01",
    d1Databases: ["DB"],
    r2Buckets: ["R2"],
    bindings: { PUBLISHER_API_KEY: API_KEY, TOKEN_KEY },
  });
  const DB = await mf.getD1Database("DB");
  await DB.prepare("CREATE TABLE accounts (ig_user_id TEXT PRIMARY KEY, token_enc TEXT, expires_at TEXT, updated_at TEXT)").run();
});
afterAll(() => mf.dispose());

it("decifra token no workerd", async () => {
  const r = await mf.dispatchFetch(`http://x/accounts/${IG}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${API_KEY}` },
    body: JSON.stringify({ token_enc: TOKEN_ENC, expires_at: null }),
  });
  expect(r.status).toBe(204);
});

it("stream do R2 com tamanho e Range", async () => {
  await (await mf.getR2Bucket("R2")).put("ig/p1/0.mp4", "0123456789");
  const inteiro = await mf.dispatchFetch("http://x/m/ig/p1/0.mp4");
  expect(inteiro.headers.get("content-length")).toBe("10");
  expect(await inteiro.text()).toBe("0123456789");
  const parte = await mf.dispatchFetch("http://x/m/ig/p1/0.mp4", { headers: { Range: "bytes=5-" } });
  expect(parte.status).toBe(206);
  expect(await parte.text()).toBe("56789");
});
