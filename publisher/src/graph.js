const PADRAO = "https://graph.instagram.com/v24.0";

export class ErroGraph extends Error {
  constructor(mensagem, code) {
    super(mensagem);
    this.code = code;
  }
}

/** Cliente mínimo da Graph API, preso ao token de uma conta. O token nunca vai para mensagens de erro. */
export function clienteGraph(env, token) {
  const base = env.GRAPH_BASE || PADRAO;
  const limpar = (s) => String(s).split(token).join("***");
  return async function graph(metodo, caminho, campos = {}) {
    const p = new URLSearchParams({ ...campos, access_token: token });
    let r, j;
    try {
      r = metodo === "GET"
        ? await fetch(`${base}/${caminho}?${p}`)
        : await fetch(`${base}/${caminho}`, { method: "POST", body: p });
      j = await r.json();
    } catch (e) {
      throw new ErroGraph(limpar(`instagram: falha de rede/resposta${r ? ` (HTTP ${r.status})` : ""}: ${e.message}`));
    }
    if (j.error) throw new ErroGraph(limpar(`instagram: ${j.error.message}`), j.error.code);
    if (!r.ok) throw new ErroGraph(`instagram: HTTP ${r.status}`);
    return j;
  };
}
