"""Serveur de test tout-en-un, sans Docker : site + service Google + routeur.

Pour essayer EC-to-ggh sur un PC (Linux, macOS, Windows) avant d'installer le
vrai serveur, ou pour une démo avec un tunnel HTTPS temporaire :

    python -m venv .venv && .venv/bin/pip install -r requirements.txt
    .venv/bin/python dev_server.py              # http://127.0.0.1:8080
    cloudflared tunnel --url http://127.0.0.1:8080   # adresse https://….trycloudflare.com

Le script lance ``account_server.py`` (port 8000) et ``oauth_server.py``
(port 8001), puis un petit routeur sur 8080 qui fait comme le Caddyfile :
``/google/*``, ``/oauth/*`` et ``/alexa`` vont au service ``oauth``, le reste
au site. La base et la clé de chiffrement de test sont dans ``dev-data/``
(ignoré par Git). **Uniquement pour des tests** : utilise ``install.sh`` et
Docker pour un vrai serveur.
"""

from __future__ import annotations

import http.client
import os
import signal
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "dev-data"
WEB_PORT, OAUTH_PORT = 8000, 8001
OAUTH_PREFIXES = ("/oauth/", "/google/app/", "/google/home/")
# Comme les Caddyfile : /google/key et /google/revoke (formulaires du site) restent sur web.
OAUTH_PATHS = {"/alexa", "/google/ask", "/google/webhook", "/google/app"}
HOP_BY_HOP = {"connection", "keep-alive", "transfer-encoding", "upgrade", "proxy-connection", "te", "trailer"}


def backend_port(path: str) -> int:
    clean = path.split("?", 1)[0]
    if clean in OAUTH_PATHS or clean.startswith(OAUTH_PREFIXES):
        return OAUTH_PORT
    return WEB_PORT


class Router(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _proxy(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP_BY_HOP}
        headers["X-Forwarded-For"] = self.client_address[0]
        conn = http.client.HTTPConnection("127.0.0.1", backend_port(self.path), timeout=30)
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            res = conn.getresponse()
            data = res.read()
        except OSError:
            self.send_error(502, "service EC-to-ggh pas encore prêt")
            return
        finally:
            conn.close()
        self.send_response(res.status, res.reason)
        for k, v in res.getheaders():
            if k.lower() not in HOP_BY_HOP and k.lower() != "content-length":
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = do_HEAD = _proxy

    def log_message(self, format: str, *args: object) -> None:
        sys.stderr.write(f"[routeur] {self.command} {self.path.split('?', 1)[0]} -> {args[1] if len(args) > 1 else ''}\n")


def dev_env() -> dict[str, str]:
    DATA.mkdir(exist_ok=True)
    key_file = DATA / "secret.key"
    if not key_file.exists():
        from cryptography.fernet import Fernet

        key_file.write_bytes(Fernet.generate_key())
        key_file.chmod(0o600)
    env = dict(os.environ)
    env.setdefault("ECO_TO_ALEXA_SECRET_KEY", key_file.read_text().strip())
    env.setdefault("ECO_TO_ALEXA_DB", str(DATA / "ec_to_alexa.sqlite3"))
    # Cookies sans « Secure » pour que http://127.0.0.1 marche aussi.
    env.setdefault("ECO_TO_ALEXA_SECURE_COOKIES", "0")
    env.setdefault("ECO_TO_ALEXA_TRUSTED_PROXIES", "127.0.0.1")
    env.setdefault("ECO_TO_ALEXA_HOST", "127.0.0.1")
    # Google Home : identifiants OAuth de test créés une fois, gardés dans dev-data/.
    if env.get("GOOGLE_HOME_PROJECT_ID"):
        for name in ("GOOGLE_HOME_CLIENT_ID", "GOOGLE_HOME_CLIENT_SECRET"):
            path = DATA / name.lower()
            if not path.exists():
                import secrets

                prefix = "ec-to-ggh-" if name.endswith("_ID") else ""
                path.write_text(prefix + secrets.token_urlsafe(24 if prefix else 32))
                path.chmod(0o600)
            env.setdefault(name, path.read_text().strip())
    return env


def print_google_home(env: dict[str, str], public: str) -> None:
    """Valeurs à recopier dans la console Google Home Developer."""
    if not env.get("GOOGLE_HOME_PROJECT_ID"):
        print("Google Home : lance avec GOOGLE_HOME_PROJECT_ID=<id du projet> pour l'activer.")
        return
    print("Console Google Home › Cloud-to-cloud › Setup & configuration :")
    print(f"  OAuth Client ID        : {env['GOOGLE_HOME_CLIENT_ID']}")
    print(f"  OAuth Client secret    : {env['GOOGLE_HOME_CLIENT_SECRET']}")
    print(f"  Authorization URL      : {public}/google/home/authorize")
    print(f"  Token URL              : {public}/google/home/token")
    print(f"  Cloud fulfillment URL  : {public}/google/home/fulfillment")


def main() -> None:
    port = int(os.environ.get("DEV_PORT", "8080"))
    public = os.environ.get("ECO_TO_ALEXA_PUBLIC_URL", f"http://127.0.0.1:{port}")
    env = dev_env()
    env["ECO_TO_ALEXA_PUBLIC_URL"] = public
    children = [
        subprocess.Popen([sys.executable, "account_server.py"], cwd=ROOT, env=env),
        subprocess.Popen([sys.executable, "oauth_server.py"], cwd=ROOT, env=env),
    ]

    def stop(*_: object) -> None:
        for child in children:
            child.terminate()
        sys.exit(0)

    signal.signal(signal.SIGTERM, stop)
    time.sleep(1)
    server = ThreadingHTTPServer(("127.0.0.1", port), Router)
    print(f"\nEC-to-ggh (test) : http://127.0.0.1:{port}   — adresse affichée sur le site : {public}")
    print(f"App vocale : {public}/google/app   (Ctrl+C pour arrêter)")
    print_google_home(env, public)
    print()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop()


if __name__ == "__main__":
    main()
