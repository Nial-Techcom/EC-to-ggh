"""Tests de l'intégration Google Home « maison connectée » (OAuth, scènes, notifications)."""

import base64
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

from application import AccountStore, AlexaSkill
from google_assistant import GoogleAssistant
import google_home
import oauth_server
from test_google_assistant import FakeService

CONFIG = google_home.GoogleHomeConfig("mon-carnet-123", "ggh-client", "ggh-secret", "https://ntfy.example.test")
REDIRECT = "https://oauth-redirect.googleusercontent.com/r/mon-carnet-123"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class GoogleHomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
        self.store = AccountStore(self.tmp.name)
        self.user = self.store.register("eleve@example.test", "motdepasse-solide")
        self.service = FakeService()
        skill = AlexaSkill(self.store, services={self.user: self.service}, clock=lambda: datetime(2026, 12, 7, 9, 0))
        self.sent = []
        self.home = google_home.GoogleHomeFulfillment(
            self.store,
            GoogleAssistant(skill),
            CONFIG,
            notify=lambda server, topic, title, text: self.sent.append((server, topic, title, text)),
            background=lambda job: job(),  # synchrone pour les tests
        )
        handler = type("H", (oauth_server.OAuthHandler,), {"skill": skill, "home": self.home})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"
        self.opener = urllib.request.build_opener(NoRedirect)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()

    # -- outils -------------------------------------------------------------
    def form(self, path, fields, headers=None):
        request = urllib.request.Request(
            self.base + path, urlencode(fields).encode(),
            {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})},
        )
        try:
            with self.opener.open(request, timeout=5) as response:
                return response.status, dict(response.headers), response.read().decode()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read().decode()

    def fulfill(self, payload, token):
        request = urllib.request.Request(
            self.base + "/google/home/fulfillment", json.dumps(payload).encode(),
            {"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def link(self):
        params = {"client_id": "ggh-client", "redirect_uri": REDIRECT, "state": "etat-123", "response_type": "code"}
        status, headers, _ = self.form(
            "/google/home/authorize", {**params, "email": "eleve@example.test", "password": "motdepasse-solide"}
        )
        self.assertEqual(status, 302)
        location = urlparse(headers["Location"])
        self.assertEqual(f"{location.scheme}://{location.netloc}{location.path}", REDIRECT)
        query = parse_qs(location.query)
        self.assertEqual(query["state"], ["etat-123"])
        basic = base64.b64encode(b"ggh-client:ggh-secret").decode()
        status, _, body = self.form(
            "/google/home/token",
            {"grant_type": "authorization_code", "code": query["code"][0], "redirect_uri": REDIRECT},
            {"Authorization": f"Basic {basic}"},
        )
        self.assertEqual(status, 200, body)
        return json.loads(body)

    # -- tests ----------------------------------------------------------------
    def test_authorize_page_checks_client_and_redirect(self):
        good = urlencode({"client_id": "ggh-client", "redirect_uri": REDIRECT, "state": "s", "response_type": "code"})
        with urllib.request.urlopen(f"{self.base}/google/home/authorize?{good}", timeout=5) as response:
            page = response.read().decode()
            self.assertIn("Autoriser Google Home", page)
            self.assertIn("oauth-redirect.googleusercontent.com", response.headers["Content-Security-Policy"])
        for bad in (
            {"client_id": "autre", "redirect_uri": REDIRECT, "state": "s"},
            {"client_id": "ggh-client", "redirect_uri": "https://pirate.example/r/mon-carnet-123", "state": "s"},
            {"client_id": "ggh-client", "redirect_uri": REDIRECT},
        ):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(f"{self.base}/google/home/authorize?{urlencode(bad)}", timeout=5)
            self.assertEqual(caught.exception.code, 400)

    def test_wrong_password_shows_form_again(self):
        params = {"client_id": "ggh-client", "redirect_uri": REDIRECT, "state": "s", "email": "eleve@example.test", "password": "faux"}
        status, _, page = self.form("/google/home/authorize", params)
        self.assertEqual(status, 401)
        self.assertIn("E-mail ou mot de passe incorrect", page)

    def test_full_link_sync_execute_refresh_disconnect(self):
        tokens = self.link()
        self.assertEqual(tokens["token_type"], "Bearer")
        self.assertTrue(tokens["refresh_token"])
        self.assertTrue(self.store.google_home_info(self.user)["linked_at"])

        status, body = self.fulfill({"requestId": "1", "inputs": [{"intent": "action.devices.SYNC"}]}, tokens["access_token"])
        self.assertEqual(status, 200)
        devices = body["payload"]["devices"]
        self.assertIn("devoirs", [d["id"] for d in devices])
        self.assertTrue(all(d["type"] == "action.devices.types.SCENE" for d in devices))

        status, body = self.fulfill(
            {"requestId": "2", "inputs": [{"intent": "action.devices.QUERY", "payload": {"devices": [{"id": "notes"}]}}]},
            tokens["access_token"],
        )
        self.assertTrue(body["payload"]["devices"]["notes"]["online"])

        execute = {"requestId": "3", "inputs": [{"intent": "action.devices.EXECUTE", "payload": {"commands": [{
            "devices": [{"id": "devoirs"}, {"id": "inconnu"}],
            "execution": [{"command": "action.devices.commands.ActivateScene", "params": {"deactivate": False}}],
        }]}}]}
        status, body = self.fulfill(execute, tokens["access_token"])
        results = {tuple(r["ids"]): r["status"] for r in body["payload"]["commands"]}
        self.assertEqual(results, {("devoirs",): "SUCCESS", ("inconnu",): "ERROR"})
        self.assertEqual(len(self.sent), 1)
        server, topic, title, text = self.sent[0]
        self.assertEqual((server, title), ("https://ntfy.example.test", "Mes devoirs"))
        self.assertEqual(topic, self.store.google_home_info(self.user)["ntfy_topic"])
        self.assertTrue(text)
        self.assertTrue(any(call[0] == "homework" for call in self.service.calls))

        basic = base64.b64encode(b"ggh-client:ggh-secret").decode()
        status, _, body = self.form(
            "/google/home/token", {"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]},
            {"Authorization": f"Basic {basic}"},
        )
        self.assertEqual(status, 200)
        fresh = json.loads(body)["access_token"]
        self.assertNotEqual(fresh, tokens["access_token"])

        status, body = self.fulfill({"requestId": "4", "inputs": [{"intent": "action.devices.DISCONNECT"}]}, fresh)
        self.assertEqual((status, body), (200, {}))
        status, _ = self.fulfill({"requestId": "5", "inputs": [{"intent": "action.devices.SYNC"}]}, fresh)
        self.assertEqual(status, 401)
        self.assertIsNone(self.store.google_home_info(self.user)["linked_at"])

    def test_token_rejects_wrong_client_reused_code_and_alexa_codes(self):
        params = {"client_id": "ggh-client", "redirect_uri": REDIRECT, "state": "s",
                  "email": "eleve@example.test", "password": "motdepasse-solide"}
        _, headers, _ = self.form("/google/home/authorize", params)
        code = parse_qs(urlparse(headers["Location"]).query)["code"][0]
        fields = {"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT, "client_id": "ggh-client"}
        status, _, _ = self.form("/google/home/token", {**fields, "client_secret": "faux"})
        self.assertEqual(status, 400)
        status, _, _ = self.form("/google/home/token", {**fields, "client_secret": "ggh-secret"})
        self.assertEqual(status, 200)
        status, _, _ = self.form("/google/home/token", {**fields, "client_secret": "ggh-secret"})
        self.assertEqual(status, 400, "un code ne sert qu'une fois")
        alexa_code = self.store.create_authorization_code(self.user, "ec-to-alexa", REDIRECT)
        status, _, _ = self.form("/google/home/token", {**fields, "code": alexa_code, "client_secret": "ggh-secret"})
        self.assertEqual(status, 400, "un code Alexa ne donne pas de jeton Google Home")

    def test_fulfillment_requires_access_token_not_refresh_token(self):
        tokens = self.link()
        status, _ = self.fulfill({"requestId": "1", "inputs": [{"intent": "action.devices.SYNC"}]}, tokens["refresh_token"])
        self.assertEqual(status, 401)
        status, _ = self.fulfill({"requestId": "1", "inputs": [{"intent": "action.devices.SYNC"}]}, "")
        self.assertEqual(status, 401)

    def test_tokens_are_hashed_and_topic_is_random(self):
        tokens = self.link()
        raw = " ".join(row[0] for row in self.store.db.execute("SELECT token_hash FROM google_home_tokens"))
        self.assertNotIn(tokens["access_token"], raw)
        first = self.store.ensure_google_home_settings(self.user)
        self.assertTrue(first.startswith("ecggh-") and len(first) >= 20)
        self.assertNotEqual(self.store.new_google_home_topic(self.user), first)

    def test_not_configured(self):
        self.server.RequestHandlerClass.home = None
        status, _, body = self.form("/google/home/token", {"grant_type": "authorization_code"})
        self.assertEqual(status, 503)

    def test_config_from_env(self):
        self.assertIsNone(google_home.config_from_env({"GOOGLE_HOME_PROJECT_ID": "p"}))
        config = google_home.config_from_env(
            {"GOOGLE_HOME_PROJECT_ID": "p", "GOOGLE_HOME_CLIENT_ID": "c", "GOOGLE_HOME_CLIENT_SECRET": "s"}
        )
        self.assertEqual(config.redirect_uris[1], "https://oauth-redirect-sandbox.googleusercontent.com/r/p")
        self.assertEqual(config.ntfy_server, "https://ntfy.sh")
        with self.assertRaises(ValueError):
            google_home.config_from_env({"GOOGLE_HOME_PROJECT_ID": "p", "GOOGLE_HOME_CLIENT_ID": "c",
                                         "GOOGLE_HOME_CLIENT_SECRET": "s", "NTFY_SERVER": "http://x"})


if __name__ == "__main__":
    unittest.main()
