/** token_enc = base64( iv[12] || ciphertext || tag[16] ), AES-256-GCM sem AAD. Formato em CLAUDE.md. */
const IV = 12;
const TAG = 16;

const deB64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));

export async function decifrarToken(tokenEnc, chaveB64) {
  const chave = deB64(String(chaveB64 || "").trim());
  if (chave.length !== 32) throw new Error("TOKEN_KEY inválida (esperado base64 de 32 bytes)");
  const k = await crypto.subtle.importKey("raw", chave, "AES-GCM", false, ["decrypt"]);
  const bruto = deB64(tokenEnc);
  if (bruto.length <= IV + TAG) throw new Error("token_enc curto demais");
  const claro = await crypto.subtle.decrypt({ name: "AES-GCM", iv: bruto.subarray(0, IV) }, k, bruto.subarray(IV));
  return new TextDecoder().decode(claro);
}

/** Comparação em tempo constante (compara os hashes). */
export async function iguais(a, b) {
  const [x, y] = await Promise.all(
    [a, b].map(async (v) => new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(v)))),
  );
  return x.reduce((d, v, i) => d | (v ^ y[i]), 0) === 0;
}
