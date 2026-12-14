"""Intégration Google Home « maison connectée » (cloud-to-cloud) d'EC-to-ggh.

Google ne laisse plus un service tiers répondre à « Ok Google, … » avec sa
propre voix (fin des Conversational Actions, juin 2023). La maison connectée,
elle, fonctionne toujours, y compris en mode test sans publication. On s'en
sert ainsi :

* le serveur se déclare comme un ensemble de **scènes** (« Mes devoirs »,
  « Mon emploi du temps demain »…) ;
* « Ok Google, active mes devoirs » (téléphone, Gemini, enceinte Nest) envoie
  une commande ``ActivateScene`` à ``/google/home/fulfillment`` ;
* le serveur répond tout de suite à Google (qui dit « D'accord… »), puis va lire
  École Directe et **envoie la réponse en notification** sur le téléphone via
  ntfy (https://ntfy.sh ou un serveur ntfy à soi).

La liaison de compte est un OAuth 2.0 « authorization code » classique :
l'élève se connecte avec son compte EC-to-ggh dans l'app Google Home, Google
reçoit un jeton d'accès (1 h) et un jeton de rafraîchissement.

Variables d'environnement (voir ``.env.example``) :

``GOOGLE_HOME_PROJECT_ID``
    ID du projet de la console Google Home Developer (sert aux URL de retour).
``GOOGLE_HOME_CLIENT_ID`` / ``GOOGLE_HOME_CLIENT_SECRET``
    Identifiants inventés par nous et recopiés dans la console.
``NTFY_SERVER``
    Serveur ntfy (``https://ntfy.sh`` par défaut).
"""

from __future__ import annotations

import base64
import hmac
import threading
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping

GOOGLE_REDIRECT_HOSTS = ("oauth-redirect.googleusercontent.com", "oauth-redirect-sandbox.googleusercontent.com")

# Scènes déclarées à Google : identifiant, nom affiché, surnoms, phrase posée au moteur.
SCENES: tuple[tuple[str, str, tuple[str, ...], str], ...] = (
    ("devoirs", "Mes devoirs", ("devoirs", "mes devoirs pour demain", "le cahier de texte"), "mes devoirs pour demain"),
    ("edt_demain", "Mon emploi du temps demain", ("emploi du temps demain", "mes cours demain"), "mon emploi du temps demain"),
    ("edt", "Mon emploi du temps", ("emploi du temps", "mes cours aujourd'hui"), "mon emploi du temps aujourd'hui"),
    ("prochain_cours", "Mon prochain cours", ("prochain cours",), "mon prochain cours"),
    ("notes", "Mes notes", ("notes", "mes dernières notes"), "mes notes"),
    ("evaluations", "Mes évaluations", ("évaluations", "mes contrôles"), "mes prochaines évaluations"),
    ("messages", "Mes messages", ("messages école directe",), "mes messages"),
    ("absences", "Mes absences", ("absences",), "mes absences"),
)
SCENE_BY_ID = {scene[0]: scene for scene in SCENES}


@dataclass(frozen=True)
class GoogleHomeConfig:
    project_id: str
    client_id: str
    client_secret: str
    ntfy_server: str = "https://ntfy.sh"

    @property
    def redirect_uris(self) -> tuple[str, ...]:
        return tuple(f"https://{host}/r/{self.project_id}" for host in GOOGLE_REDIRECT_HOSTS)

    def client_ok(self, client_id: str, client_secret: str) -> bool:
        return hmac.compare_digest(client_id, self.client_id) and hmac.compare_digest(
            client_secret, self.client_secret
        )


def config_from_env(env: Mapping[str, str]) -> GoogleHomeConfig | None:
    """None tant que les trois réglages Google Home ne sont pas remplis."""
    project = env.get("GOOGLE_HOME_PROJECT_ID", "").strip()
    client_id = env.get("GOOGLE_HOME_CLIENT_ID", "").strip()
    secret = env.get("GOOGLE_HOME_CLIENT_SECRET", "").strip()
    if not (project and client_id and secret):
        return None
    server = (env.get("NTFY_SERVER", "") or "https://ntfy.sh").strip().rstrip("/")
    if not server.startswith("https://"):
        raise ValueError("NTFY_SERVER doit être une adresse https://")
    return GoogleHomeConfig(project, client_id, secret, server)


def ntfy_subscribe_url(config_or_server: GoogleHomeConfig | str, topic: str) -> str:
    server = config_or_server.ntfy_server if isinstance(config_or_server, GoogleHomeConfig) else config_or_server
    return f"{server}/{topic}"


def send_ntfy(server: str, topic: str, title: str, text: str, timeout: float = 10) -> None:
    """Publie une notification ntfy (titre en en-tête, texte en corps)."""
    request = urllib.request.Request(
        f"{server}/{topic}",
        data=text.encode("utf-8"),
        method="POST",
        headers={
            # Les en-têtes HTTP sont en latin-1 : ntfy accepte le titre encodé RFC 2047.
            "Title": "=?UTF-8?B?" + base64.b64encode(title.encode()).decode() + "?=",
            "Tags": "school_satchel",
            "Priority": "4",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        response.read()


class GoogleHomeFulfillment:
    """Répond aux intents SYNC, QUERY, EXECUTE et DISCONNECT de Google Home."""

    def __init__(
        self,
        store: Any,
        assistant: Any,
        config: GoogleHomeConfig,
        notify: Callable[[str, str, str, str], None] = send_ntfy,
        background: Callable[[Callable[[], None]], None] | None = None,
        log: Callable[[str], None] = lambda message: None,
    ) -> None:
        self.store = store
        self.assistant = assistant
        self.config = config
        self.notify = notify
        self.background = background or (lambda job: threading.Thread(target=job, daemon=True).start())
        self.log = log

    # -- Requêtes ----------------------------------------------------------
    def handle(self, user_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        request_id = str(payload.get("requestId") or "")
        inputs = payload.get("inputs") or []
        if not isinstance(inputs, list) or not inputs or not isinstance(inputs[0], dict):
            raise ValueError("inputs manquant")
        intent = str(inputs[0].get("intent") or "")
        body = inputs[0].get("payload") or {}
        if intent == "action.devices.SYNC":
            return {"requestId": request_id, "payload": self.sync(user_id)}
        if intent == "action.devices.QUERY":
            return {"requestId": request_id, "payload": self.query(body)}
        if intent == "action.devices.EXECUTE":
            return {"requestId": request_id, "payload": self.execute(user_id, body)}
        if intent == "action.devices.DISCONNECT":
            self.store.revoke_google_home(user_id)
            self.log("Google Home : compte délié (DISCONNECT)")
            return {}
        raise ValueError(f"intent Google Home inconnu : {intent[:60]}")

    def sync(self, user_id: int) -> dict[str, Any]:
        self.store.ensure_google_home_settings(user_id)
        return {
            "agentUserId": f"ec-to-ggh-{user_id}",
            "devices": [
                {
                    "id": scene_id,
                    "type": "action.devices.types.SCENE",
                    "traits": ["action.devices.traits.Scene"],
                    "name": {"defaultNames": [name], "name": name, "nicknames": list(nicknames)},
                    "willReportState": False,
                    "attributes": {"sceneReversible": False},
                    "deviceInfo": {"manufacturer": "EC to ggh", "model": "scene-ecole-directe", "swVersion": "1"},
                }
                for scene_id, name, nicknames, _ in SCENES
            ],
        }

    @staticmethod
    def query(body: dict[str, Any]) -> dict[str, Any]:
        devices = body.get("devices") or []
        return {
            "devices": {
                str(device.get("id")): {"online": True, "status": "SUCCESS"}
                for device in devices
                if isinstance(device, dict) and device.get("id") in SCENE_BY_ID
            }
        }

    def execute(self, user_id: int, body: dict[str, Any]) -> dict[str, Any]:
        done: list[str] = []
        unknown: list[str] = []
        for command in body.get("commands") or []:
            ids = [str(d.get("id")) for d in command.get("devices") or [] if isinstance(d, dict)]
            steps = [str(e.get("command")) for e in command.get("execution") or [] if isinstance(e, dict)]
            for scene_id in ids:
                if scene_id in SCENE_BY_ID and "action.devices.commands.ActivateScene" in steps:
                    done.append(scene_id)
                else:
                    unknown.append(scene_id)
        for scene_id in done:
            self.background(lambda scene_id=scene_id: self.deliver(user_id, scene_id))
        results: list[dict[str, Any]] = []
        if done:
            results.append({"ids": done, "status": "SUCCESS", "states": {"online": True}})
        if unknown:
            results.append({"ids": unknown, "status": "ERROR", "errorCode": "functionNotSupported"})
        return {"commands": results}

    # -- Réponse envoyée au téléphone ----------------------------------------
    def deliver(self, user_id: int, scene_id: str) -> None:
        _, name, _, question = SCENE_BY_ID[scene_id]
        try:
            text = self.assistant.ask(user_id, question)["text"]
        except Exception as error:  # noqa: BLE001 - toujours prévenir l'élève
            self.log(f"Google Home : lecture École Directe impossible ({type(error).__name__})")
            text = "Je n'ai pas réussi à lire École Directe. Réessaie dans un instant."
        topic = self.store.ensure_google_home_settings(user_id)
        try:
            self.notify(self.config.ntfy_server, topic, name, text)
            self.log(f"Google Home : scène {scene_id} envoyée en notification")
        except Exception as error:  # noqa: BLE001 - jamais d'exception dans le fil de fond
            self.log(f"Google Home : notification impossible ({type(error).__name__})")


def token_response(store: Any, config: GoogleHomeConfig, fields: Mapping[str, str], client: tuple[str, str]) -> dict[str, Any]:
    """Point de terminaison /google/home/token (authorization_code et refresh_token)."""
    client_id, client_secret = client
    if not config.client_ok(client_id, client_secret):
        raise PermissionError("client Google Home non autorisé")
    grant = fields.get("grant_type", "")
    if grant == "authorization_code":
        redirect_uri = fields.get("redirect_uri", "")
        if redirect_uri not in config.redirect_uris:
            raise PermissionError("URL de redirection non autorisée")
        return store.google_home_tokens_for_code(fields.get("code", ""), client_id, redirect_uri)
    if grant == "refresh_token":
        return store.google_home_refresh(fields.get("refresh_token", ""))
    raise ValueError("grant_type non pris en charge")


def scenes_for_docs() -> str:
    return "\n".join(f"- « Ok Google, active {name.lower()} »" for _, name, _, _ in SCENES)


__all__ = [
    "GoogleHomeConfig",
    "GoogleHomeFulfillment",
    "SCENES",
    "config_from_env",
    "send_ntfy",
    "token_response",
    "ntfy_subscribe_url",
]
