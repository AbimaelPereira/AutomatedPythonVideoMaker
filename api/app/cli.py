"""Utilitários de linha de comando.

    uv run python -m app.cli create-token --email x@y.com --brand slug [--name worker]
    uv run python -m app.cli youtube-connect --brand slug
    uv run python -m app.cli instagram-connect --brand slug --token <token EAA> --ig-user-id <id>
    uv run python -m app.cli accounts-list --brand slug

`create-token` cria usuário e vínculo com a marca se não existirem e imprime o token (uma única vez).
`*-connect` grava a conta com os tokens cifrados (os tokens nunca são impressos).
"""

import argparse
import base64
import hashlib
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from sqlalchemy import select

from app.brands.models import Brand
from app.core import clients, google
from app.core.db import SessionLocal
from app.core.external import ExternalError
from app.core.security import generate_token
from app.publications import accounts
from app.users.models import ApiToken, BrandUser, User


def create_token(email: str, brand_slug: str, name: str | None) -> str:
    with SessionLocal() as s:
        brand = s.scalar(select(Brand).where(Brand.slug == brand_slug))
        if brand is None:
            raise SystemExit(f"Marca '{brand_slug}' não existe")
        user = s.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email)
            s.add(user)
            s.flush()
        if s.get(BrandUser, (brand.id, user.id)) is None:
            s.add(BrandUser(brand_id=brand.id, user_id=user.id))
            s.flush()
        token, prefix, digest = generate_token()
        s.add(ApiToken(user_id=user.id, brand_id=brand.id, name=name, prefix=prefix, token_hash=digest))
        s.commit()
        return token


def oauth_loopback(timeout_s: int = 300) -> google.Tokens:
    """Fluxo OAuth de app desktop: abre o navegador e recebe o código em 127.0.0.1 (com PKCE)."""
    got: dict[str, str] = {}
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            if q.get("state") == state:
                got.update(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Pode fechar esta aba e voltar ao terminal.".encode())

        def log_message(self, *args):  # não imprime a URL com o código
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        redirect = f"http://127.0.0.1:{server.server_port}"
        url = google.auth_url(redirect, state, challenge)
        print(f"Autorize no navegador:\n{url}")
        webbrowser.open(url)
        server.timeout = 1
        deadline = time.monotonic() + timeout_s
        while not ("code" in got or "error" in got) and time.monotonic() < deadline:
            server.handle_request()
    if "code" not in got:
        raise SystemExit(f"Autorização não concluída: {got.get('error', 'sem resposta')}")
    return clients.youtube().exchange_code(got["code"], redirect, verifier)


def main() -> None:
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("create-token")
    t.add_argument("--email", required=True)
    t.add_argument("--brand", required=True)
    t.add_argument("--name")
    for name in ("youtube-connect", "instagram-connect", "accounts-list"):
        c = sub.add_parser(name)
        c.add_argument("--brand", required=True)
        if name == "instagram-connect":
            c.add_argument("--token", required=True, help="token do login do Facebook, sem expiração")
            c.add_argument("--ig-user-id", required=True, help="id numérico da conta profissional")
    a = p.parse_args()
    if a.cmd == "create-token":
        print(create_token(a.email, a.brand, a.name))
        return
    with SessionLocal() as s:
        try:
            brand = accounts.brand_by_slug(s, a.brand)
            if a.cmd == "youtube-connect":
                acc = accounts.save_youtube(s, brand, oauth_loopback())
                print(f"YouTube conectado: id={acc.id} canal={acc.channel_title} ({acc.channel_id})")
            elif a.cmd == "instagram-connect":
                acc, warning = accounts.connect_instagram(s, brand, a.token, a.ig_user_id)
                print(f"Instagram conectado: id={acc.id} @{acc.username} ({acc.ig_user_id})")
                if warning:
                    print(f"aviso: não enviado ao publisher (o worker tenta de novo): {warning}")
            else:
                print("\n".join(accounts.describe(s, brand)) or "nenhuma conta")
        except (ValueError, ExternalError) as e:
            raise SystemExit(str(e))


if __name__ == "__main__":
    main()
