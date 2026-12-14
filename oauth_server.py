"""Endpoints HTTP de la liaison de compte Alexa (OAuth 2.0) et du webhook du skill.

À placer derrière un reverse proxy HTTPS (Caddy dans docker-compose). Le
processus n'écoute que sur loopback sauf configuration explicite.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Mapping
from urllib.parse import parse_qs, unquote, urlencode, urlparse

from alexa_verify import AlexaRequestVerifier, AlexaVerificationError
from amazon_link import public_base_url
from application import (
    AccountStore,
    AlexaSkill,
    OAuthAccountLinking,
    SharedRateLimiter,
    read_body,
    trusted_client_address,
)
from google_assistant import GoogleAssistant
import google_app
import google_home
import ui

RATE_LIMITER = SharedRateLimiter()


def log_event(message: str) -> None:
    """Journal court sur stderr (docker compose logs oauth) : jamais de jeton ni de donnée scolaire."""
    print(f"[ec-to-ggh] {message}", file=sys.stderr, flush=True)

# Hôtes de redirection Account Linking d'Amazon (Europe, Amérique, Japon).
ALEXA_LINK_HOSTS = ("layla.amazon.com", "pitangui.amazon.com", "alexa.amazon.co.jp")
# Les requêtes Alexa font quelques kilo-octets ; on garde une marge confortable.
MAX_ALEXA_BODY = 131_072


def redirect_uris_from_env(env: Mapping[str, str]) -> list[str]:
    uris = [
        uri.strip()
        for uri in env.get("ALEXA_OAUTH_REDIRECT_URI", "").split(",")
        if uri.strip()
    ]
    vendor_id = env.get("ALEXA_VENDOR_ID", "").strip()
    if vendor_id:
        uris += [f"https://{host}/api/skill/link/{vendor_id}" for host in ALEXA_LINK_HOSTS]
    # Liaison lancée depuis le site : Amazon échange notre code avec cette URL.
    base = public_base_url(env)
    if base and env.get("ALEXA_APP_CLIENT_ID", "").strip():
        uris.append(base + "/amazon/callback")
    return list(dict.fromkeys(uris))


def oauth_from_env(store: AccountStore, env: Mapping[str, str]) -> OAuthAccountLinking | None:
    """Retourne None tant que la liaison de compte Alexa n'est pas configurée."""
    client_id = env.get("ALEXA_OAUTH_CLIENT_ID", "").strip()
    client_secret = env.get("ALEXA_OAUTH_CLIENT_SECRET", "").strip()
    uris = redirect_uris_from_env(env)
    if not client_id or not client_secret or not uris:
        return None
    return OAuthAccountLinking(store, client_id, uris, client_secret)


def verifier_from_env(env: Mapping[str, str]) -> AlexaRequestVerifier | None:
    """Retourne None tant que ALEXA_SKILL_ID n'est pas défini : /alexa reste fermé."""
    skill_id = env.get("ALEXA_SKILL_ID", "").strip()
    if not skill_id:
        return None
    unsigned = env.get("ECO_TO_ALEXA_ALLOW_UNSIGNED_LOCAL", "0") == "1"
    return AlexaRequestVerifier(skill_id, verify_signature=not unsigned)


def alexa_access_token(request: dict[str, Any]) -> str:
    """Alexa transmet le jeton OAuth dans le corps, jamais dans un en-tête."""
    system = (request.get("context") or {}).get("System") or {}
    token = (system.get("user") or {}).get("accessToken")
    if not token:
        token = ((request.get("session") or {}).get("user") or {}).get("accessToken")
    return str(token or "")


class OAuthHandler(BaseHTTPRequestHandler):
    oauth: OAuthAccountLinking | None = None
    skill: AlexaSkill
    verifier: AlexaRequestVerifier | None = None
    account_url: str = "/"
    google: GoogleAssistant | None = None
    home: google_home.GoogleHomeFulfillment | None = None

    # -- GET --------------------------------------------------------------
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/healthz":
            self._send_json(
                200,
                {
                    "status": "ok",
                    "oauth": self.oauth is not None,
                    "alexa": self.verifier is not None,
                    "google": self.google is not None,
                },
            )
            return
        if parsed.path == "/google/ask":
            if not RATE_LIMITER.allow((trusted_client_address(self),), limit=60):
                self._send_json(429, {"error": "temporarily_unavailable"})
                return
            params = {key: values[0] for key, values in parse_qs(parsed.query).items()}
            self._google_ask(params.get("q", ""), params)
            return
        if parsed.path == ui.CSS_PATH:
            self._send(200, "text/css", ui.CSS.encode("utf-8"), cache=True)
            return
        if parsed.path == "/google/home/authorize":
            params = {key: values[0] for key, values in parse_qs(parsed.query).items()}
            if not self._valid_home_authorize(params):
                self._send_json(400 if self.home else 503, {"error": "invalid_request" if self.home else "google_home_not_configured"})
                return
            self._send_html(200, self._home_login_page(params))
            return
        if parsed.path == google_app.APP_PATH or parsed.path.startswith(google_app.APP_PATH + "/"):
            self._google_app(parsed.path)
            return
        if parsed.path != "/oauth/authorize":
            self._send_json(404, {"error": "not_found"})
            return
        if self.oauth is None:
            self._send_json(503, {"error": "oauth_not_configured"})
            return
        params = {key: values[0] for key, values in parse_qs(parsed.query).items()}
        if not self._valid_authorize_request(params):
            self._send_json(400, {"error": "invalid_request"})
            return
        self._send_html(200, self._login_page(params))

    # -- POST -------------------------------------------------------------
    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            if not RATE_LIMITER.allow((trusted_client_address(self),), limit=60):
                self._send_json(429, {"error": "temporarily_unavailable"})
                return
            if not RATE_LIMITER.allow(("global",), limit=1000):
                self._send_json(429, {"error": "temporarily_unavailable"})
                return
            # Le corps ne peut être lu qu'une fois : /alexa lit du JSON brut
            # (nécessaire à la signature), les routes OAuth un formulaire.
            if parsed.path == "/alexa":
                self._alexa()
            elif parsed.path == "/google/webhook":
                self._google_webhook(parse_qs(parsed.query))
            elif parsed.path == "/google/ask":
                body = read_body(self, "application/json", MAX_ALEXA_BODY)
                data = json.loads(body.decode("utf-8", "strict"))
                if not isinstance(data, dict):
                    raise ValueError("corps invalide")
                params = {key: values[0] for key, values in parse_qs(parsed.query).items()}
                self._google_ask(str(data.get("q") or data.get("question") or ""), params)
            elif parsed.path.startswith("/google/home/"):
                self._google_home(parsed.path)
            elif not parsed.path.startswith("/oauth/"):
                self._send_json(404, {"error": "not_found"})
            elif self.oauth is None:
                self._send_json(503, {"error": "oauth_not_configured"})
            elif parsed.path == "/oauth/authorize":
                self._authorize(self._form())
            elif parsed.path == "/oauth/token":
                self._token(self._form())
            elif parsed.path == "/oauth/revoke":
                self._revoke(self._form())
            else:
                self._send_json(404, {"error": "not_found"})
        except AlexaVerificationError as error:
            log_event(f"/alexa refusée : {error}")
            self._send_json(400, {"error": "invalid_alexa_request"})
        except PermissionError as error:
            log_event(f"{parsed.path} refusée : {type(error).__name__}")
            self._send_json(400, {"error": "invalid_grant"})
        except (KeyError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
            log_event(f"{parsed.path} requête invalide : {error}")
            self._send_json(400, {"error": "invalid_request"})
        except Exception as error:  # noqa: BLE001 - Alexa doit toujours recevoir une réponse
            log_event(f"{parsed.path} erreur interne : {type(error).__name__}: {error}")
            self._send_json(500, {"error": "server_error"})

    # -- OAuth ------------------------------------------------------------
    def _authorize(self, fields: dict[str, str]) -> None:
        assert self.oauth is not None
        params = {
            key: fields.get(key, "")
            for key in ("client_id", "redirect_uri", "state", "response_type", "scope")
        }
        if not self._valid_authorize_request(params):
            self._send_json(400, {"error": "invalid_request"})
            return
        account_key = fields.get("email", "").strip().lower() or "missing-account"
        if not RATE_LIMITER.allow((f"account:{account_key}",), limit=5):
            self._send_html(429, self._login_page(params, "Trop d'essais. Attends une minute."))
            return
        try:
            code = self.oauth.authorize(
                fields.get("email", ""), fields.get("password", ""), params["redirect_uri"]
            )
        except PermissionError:
            self._send_html(
                401, self._login_page(params, "E-mail ou mot de passe incorrect.")
            )
            return
        log_event("liaison Alexa : connexion acceptée, code envoyé à Amazon")
        query = urlencode({"code": code, "state": params["state"]})
        self.send_response(302)
        self.send_header("Location", f"{params['redirect_uri']}?{query}")
        self._security_headers()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _token(self, fields: dict[str, str]) -> None:
        assert self.oauth is not None
        if fields.get("grant_type") != "authorization_code":
            self._send_json(400, {"error": "unsupported_grant_type"})
            return
        client_id, client_secret = self._client_credentials(fields)
        result = self.oauth.token(
            fields.get("code", ""),
            client_id,
            fields.get("redirect_uri", ""),
            client_secret,
        )
        user_id = self.oauth.store.user_for_token(result["access_token"], "alexa_tokens")
        self.oauth.store.audit(user_id, "alexa_linked")
        log_event(f"liaison Alexa enregistrée pour le compte interne {user_id}")
        self._send_json(200, result)

    def _client_credentials(self, fields: dict[str, str]) -> tuple[str, str]:
        """Identifiants client en HTTP Basic (défaut Alexa) ou dans le corps."""
        client_id = fields.get("client_id", "")
        client_secret = fields.get("client_secret", "")
        scheme, _, value = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() == "basic":
            try:
                decoded = base64.b64decode(value, validate=True).decode("utf-8")
            except (ValueError, UnicodeDecodeError) as error:
                raise ValueError("authentification client invalide") from error
            basic_id, separator, basic_secret = decoded.partition(":")
            if not separator:
                raise ValueError("authentification client invalide")
            client_id, client_secret = unquote(basic_id), unquote(basic_secret)
        return client_id, client_secret

    def _revoke(self, fields: dict[str, str]) -> None:
        assert self.oauth is not None
        token = fields.get("token", "")
        if not token:
            raise ValueError("token manquant")
        self.oauth.revoke(token)
        self._send_json(200, {})

    def _valid_authorize_request(self, params: dict[str, str]) -> bool:
        return (
            self.oauth is not None
            and params.get("response_type") in (None, "", "code")
            and params.get("client_id") == self.oauth.client_id
            and params.get("redirect_uri") in self.oauth.redirect_uris
            and bool(params.get("state"))
            and len(params.get("state", "")) <= 1024
        )

    # -- Webhook Alexa ----------------------------------------------------
    def _alexa(self) -> None:
        if self.verifier is None:
            self._send_json(503, {"error": "alexa_not_configured"})
            return
        body = read_body(self, "application/json", MAX_ALEXA_BODY)
        envelope = json.loads(body.decode("utf-8", "strict"))
        if not isinstance(envelope, dict):
            raise ValueError("corps Alexa invalide")
        self.verifier.verify(self.headers, body, envelope)
        token = alexa_access_token(envelope)
        request = envelope.get("request") or {}
        name = (request.get("intent") or {}).get("name") or request.get("type")
        log_event(f"/alexa acceptée : {name} ({'compte lié' if token else 'sans liaison'})")
        self._send_json(200, self.skill.handle(token or None, envelope))

    # -- Google -----------------------------------------------------------
    def _google_user(self, params: dict[str, str]) -> int | None:
        """Clé Google : en-tête Authorization: Bearer, sinon paramètre ?key=."""
        header = self.headers.get("Authorization", "")
        key = header[7:].strip() if header.lower().startswith("bearer ") else ""
        key = key or str(params.get("key") or "")
        try:
            return self.google.skill.store.user_for_google_key(key) if self.google else None
        except PermissionError:
            return None

    def _google_ask(self, question: str, params: dict[str, str]) -> None:
        if self.google is None:
            self._send_json(503, {"error": "google_not_configured"})
            return
        user_id = self._google_user(params)
        if user_id is None:
            log_event("/google/ask refusée : clé absente ou inconnue")
            self._send_json(401, {"error": "invalid_key"})
            return
        if len(question) > 500:
            raise ValueError("question trop longue")
        result = self.google.ask(user_id, question)
        log_event(f"/google/ask acceptée : {result['intent']}")
        if params.get("format") == "text":
            self._send(200, "text/plain", result["text"].encode("utf-8"))
        else:
            self._send_json(200, result)

    # -- Google Home (maison connectée) --------------------------------------
    HOME_FIELDS = ("client_id", "redirect_uri", "state", "response_type", "scope")

    def _valid_home_authorize(self, params: dict[str, str]) -> bool:
        config = self.home.config if self.home else None
        return (
            config is not None
            and params.get("response_type") in (None, "", "code")
            and hmac.compare_digest(params.get("client_id", ""), config.client_id)
            and params.get("redirect_uri") in config.redirect_uris
            and bool(params.get("state"))
            and len(params.get("state", "")) <= 1024
        )

    def _google_home(self, path: str) -> None:
        if self.home is None:
            self._send_json(503, {"error": "google_home_not_configured"})
            return
        store = self.home.store
        if path == "/google/home/authorize":
            fields = self._form()
            params = {key: fields.get(key, "") for key in self.HOME_FIELDS}
            if not self._valid_home_authorize(params):
                self._send_json(400, {"error": "invalid_request"})
                return
            account_key = fields.get("email", "").strip().lower() or "missing-account"
            if not RATE_LIMITER.allow((f"account:{account_key}",), limit=5):
                self._send_html(429, self._home_login_page(params, "Trop d'essais. Attends une minute."))
                return
            try:
                user_id = store.user_for_login(fields.get("email", ""), fields.get("password", ""))
            except PermissionError:
                self._send_html(401, self._home_login_page(params, "E-mail ou mot de passe incorrect."))
                return
            code = store.create_authorization_code(user_id, params["client_id"], params["redirect_uri"])
            log_event("liaison Google Home : connexion acceptée, code envoyé à Google")
            self.send_response(302)
            self.send_header("Location", f"{params['redirect_uri']}?{urlencode({'code': code, 'state': params['state']})}")
            self._security_headers()
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif path == "/google/home/token":
            fields = self._form()
            try:
                result = google_home.token_response(store, self.home.config, fields, self._client_credentials(fields))
            except PermissionError:
                log_event("/google/home/token refusée")
                self._send_json(400, {"error": "invalid_grant"})
                return
            if fields.get("grant_type") == "authorization_code":
                user_id = store.user_for_google_home_token(result["access_token"])
                store.audit(user_id, "google_home_linked")
                log_event(f"liaison Google Home enregistrée pour le compte interne {user_id}")
            self._send_json(200, result)
        elif path == "/google/home/fulfillment":
            header = self.headers.get("Authorization", "")
            token = header[7:].strip() if header.lower().startswith("bearer ") else ""
            try:
                user_id = store.user_for_google_home_token(token)
            except PermissionError:
                # 401 : Google rafraîchit alors le jeton d'accès.
                log_event("/google/home/fulfillment refusée : jeton absent ou expiré")
                self._send_json(401, {"error": "invalid_token"})
                return
            body = read_body(self, "application/json", MAX_ALEXA_BODY)
            payload = json.loads(body.decode("utf-8", "strict"))
            if not isinstance(payload, dict):
                raise ValueError("corps Google Home invalide")
            response = self.home.handle(user_id, payload)
            intent = ((payload.get("inputs") or [{}])[0] or {}).get("intent", "?")
            log_event(f"/google/home/fulfillment acceptée : {str(intent)[:40]}")
            self._send_json(200, response)
        else:
            self._send_json(404, {"error": "not_found"})

    def _home_login_page(self, params: dict[str, str], error: str = "") -> bytes:
        hidden = "".join(
            f'<input type="hidden" name="{key}" value="{ui.esc(params.get(key, ""))}">'
            for key in self.HOME_FIELDS
        )
        body = f"""
<header class="masthead">
  <p class="brand">EC to ggh</p>
  <h1>Relier Google Home à ton carnet</h1>
  <p class="lede">« Ok Google, active mes devoirs » enverra tes devoirs, ton emploi du temps
  ou tes notes en notification sur ton téléphone. Google ne pourra rien modifier.</p>
</header>
{ui.notice(error, "error") if error else ""}
<section class="panel">
  <h2>Connecte-toi avec ton compte EC to ggh</h2>
  <form method="post" action="/google/home/authorize" class="stack">
    {hidden}
    <label>E-mail <input name="email" type="email" autocomplete="username" required></label>
    <label>Mot de passe <input name="password" type="password" autocomplete="current-password" required></label>
    <button type="submit">Autoriser Google Home</button>
  </form>
  <p class="aside">Pas encore de compte ? <a href="{ui.esc(self.account_url)}">Crée-le sur le site</a>,
  connecte École Directe, puis relance la liaison depuis l'app Google Home.</p>
</section>"""
        return ui.page("Lier Google Home", body).encode("utf-8")

    def _google_app(self, path: str) -> None:
        """App vocale installable (PWA) : voir google_app.py."""
        found = google_app.asset(path)
        if found is None:
            self._send_json(404, {"error": "not_found"})
            return
        mime, body = found
        self.send_response(200)
        self.send_header("Content-Type", f"{mime}; charset=utf-8" if not mime.startswith("image/png") else mime)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", google_app.CSP)
        self.send_header("Permissions-Policy", "microphone=(self)")
        if path.endswith("/sw.js"):
            self.send_header("Service-Worker-Allowed", google_app.APP_PATH)
        # La page et le script changent avec les mises à jour : pas de cache long.
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _google_webhook(self, query: dict[str, list[str]]) -> None:
        if self.google is None:
            self._send_json(503, {"error": "google_not_configured"})
            return
        body = read_body(self, "application/json", MAX_ALEXA_BODY)
        payload = json.loads(body.decode("utf-8", "strict"))
        if not isinstance(payload, dict):
            raise ValueError("corps Dialogflow invalide")
        user_id = self._google_user({k: v[0] for k, v in query.items()})
        if user_id is None:
            log_event("/google/webhook refusée : clé absente ou inconnue")
            self._send_json(401, {"error": "invalid_key"})
            return
        response, name = self.google.webhook(user_id, payload)
        log_event(f"/google/webhook acceptée : {name}")
        self._send_json(200, response)

    # -- Rendu ------------------------------------------------------------
    def _form(self) -> dict[str, str]:
        body = read_body(self, "application/x-www-form-urlencoded")
        return {
            key: values[0]
            for key, values in parse_qs(body.decode("utf-8", "strict")).items()
        }

    def _login_page(self, params: dict[str, str], error: str = "") -> bytes:
        hidden = "".join(
            f'<input type="hidden" name="{key}" value="{ui.esc(params.get(key, ""))}">'
            for key in ("client_id", "redirect_uri", "state", "response_type", "scope")
        )
        body = f"""
<header class="masthead">
  <p class="brand">EC to ggh</p>
  <h1>Autoriser Alexa à lire ton carnet</h1>
  <p class="lede">Alexa pourra te lire ton emploi du temps, tes devoirs, tes notes,
  tes absences et tes messages. Elle ne pourra rien modifier.</p>
</header>
{ui.notice(error, "error") if error else ""}
<section class="panel">
  <h2>Connecte-toi avec ton compte EC to ggh</h2>
  <form method="post" action="/oauth/authorize" class="stack">
    {hidden}
    <label>E-mail <input name="email" type="email" autocomplete="username" required></label>
    <label>Mot de passe <input name="password" type="password" autocomplete="current-password" required></label>
    <button type="submit">Autoriser Alexa</button>
  </form>
  <p class="aside">Pas encore de compte ? <a href="{ui.esc(self.account_url)}">Crée-le sur le site</a>,
  connecte École Directe, puis relance la liaison depuis l'application Alexa.</p>
</section>"""
        return ui.page("Lier Alexa", body).encode("utf-8")

    def _send_html(self, status: int, body: bytes) -> None:
        self._send(status, "text/html", body)

    def _send_json(self, status: int, payload: dict[str, object]) -> None:
        self._send(status, "application/json", json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _send(self, status: int, content_type: str, body: bytes, cache: bool = False) -> None:
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self._security_headers(cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _security_headers(self, cache: bool = False) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        # Chrome applique form-action à la redirection qui suit le formulaire :
        # les hôtes Amazon doivent donc être autorisés pour terminer la liaison.
        form_action = " ".join(
            ["'self'"] + [f"https://{host}" for host in ALEXA_LINK_HOSTS + google_home.GOOGLE_REDIRECT_HOSTS]
        )
        self.send_header(
            "Content-Security-Policy",
            f"default-src 'none'; style-src 'self'; form-action {form_action}; "
            "frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Cache-Control", "public, max-age=3600" if cache else "no-store")

    def log_message(self, format: str, *args: object) -> None:
        return


def main() -> None:
    from ecole_directe import load_dotenv

    load_dotenv()
    secret_key = os.environ.get("ECO_TO_ALEXA_SECRET_KEY", "")
    if not secret_key:
        raise SystemExit("Configure ECO_TO_ALEXA_SECRET_KEY avec une clé Fernet.")
    store = AccountStore(
        os.getenv("ECO_TO_ALEXA_DB", "ec_to_alexa.sqlite3"), secret_key.encode()
    )
    OAuthHandler.oauth = oauth_from_env(store, os.environ)
    OAuthHandler.verifier = verifier_from_env(os.environ)
    OAuthHandler.skill = AlexaSkill.from_store(store)
    OAuthHandler.google = GoogleAssistant(OAuthHandler.skill)
    home_config = google_home.config_from_env(os.environ)
    if home_config:
        OAuthHandler.home = google_home.GoogleHomeFulfillment(
            store, OAuthHandler.google, home_config, log=log_event
        )
    OAuthHandler.account_url = os.environ.get("ECO_TO_ALEXA_PUBLIC_URL", "").rstrip("/") + "/"
    host = os.environ.get("ECO_TO_ALEXA_HOST", "127.0.0.1")
    port = int(os.environ.get("ECO_TO_ALEXA_OAUTH_PORT", "8001"))
    server = ThreadingHTTPServer((host, port), OAuthHandler)
    print(f"Serveur OAuth/Alexa disponible sur http://{host}:{server.server_port}")
    if OAuthHandler.oauth is None:
        print(
            "Liaison de compte non configurée : renseignez ALEXA_OAUTH_CLIENT_ID, "
            "ALEXA_OAUTH_CLIENT_SECRET et ALEXA_VENDOR_ID (ou ALEXA_OAUTH_REDIRECT_URI)."
        )
    if OAuthHandler.verifier is None:
        print("Webhook /alexa fermé : renseignez ALEXA_SKILL_ID (inutile pour Google).")
    print("Google : /google/webhook (Dialogflow) et /google/ask (texte) ouverts aux clés Google du site.")
    if OAuthHandler.home:
        print(f"Google Home : /google/home/* actif (projet {home_config.project_id}, notifications {home_config.ntfy_server}).")
    else:
        print("Google Home fermé : renseignez GOOGLE_HOME_PROJECT_ID, GOOGLE_HOME_CLIENT_ID et GOOGLE_HOME_CLIENT_SECRET.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        store.close()


if __name__ == "__main__":
    main()
