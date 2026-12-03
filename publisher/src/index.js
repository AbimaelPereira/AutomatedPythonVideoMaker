/** Publicador do Instagram: API HTTP (api.js) + cron de 1 min (publish.js). */
import { atender } from "./api.js";
import { rodar } from "./publish.js";

export default {
  fetch: (req, env) => atender(req, env),
  async scheduled(_ev, env, ctx) {
    ctx.waitUntil(rodar(env));
  },
};
