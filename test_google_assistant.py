"""Tests de la couche Google (Dialogflow CX/ES, questions en texte, clés Google, HTTP)."""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime
from http.server import ThreadingHTTPServer

from application import AccountStore, AlexaSkill
from google_assistant import GoogleAssistant, dialogflow_request, parse_day, understand
import oauth_server

MONDAY = date(2026, 12, 7)


class FakeService:
    def __init__(self):
        self.calls = []

    def timetable(self, start, end):
        self.calls.append(("timetable", start))
        return {"code": 200, "data": []}

    def homework(self, day):
        self.calls.append(("homework", day))
        return {"code": 200, "data": {}}

    def grades(self):
        self.calls.append(("grades", None))
        return {"code": 200, "data": {"notes": []}}

    def absences(self):
        return {"code": 200, "data": {"absencesRetards": []}}

    def messages(self):
        return {"code": 200, "data": {"messages": {"received": []}}}

    def upcoming_homework(self):
        return {"code": 200, "data": {}}


class UnderstandTests(unittest.TestCase):
    def test_days(self):
        self.assertEqual(parse_day("demain", MONDAY), date(2026, 12, 8))
        self.assertEqual(parse_day("après-demain", MONDAY), date(2026, 12, 9))
        self.assertEqual(parse_day("jeudi", MONDAY), date(2026, 12, 10))
        self.assertEqual(parse_day("lundi prochain", MONDAY), date(2026, 12, 14))
        self.assertEqual(parse_day("le 3 janvier", MONDAY), date(2027, 1, 3))
        self.assertEqual(parse_day("le 15/12", MONDAY), date(2026, 12, 15))
        self.assertIsNone(parse_day("mes notes", MONDAY))

    def test_conversation_end_phrases(self):
        for phrase in ("merci", "c'est tout", "non merci", "ça ira", "stop", "au revoir"):
            self.assertEqual(understand(phrase, MONDAY)[0], "StopIntent", phrase)
        self.assertEqual(understand("merci, et mes notes ?", MONDAY)[0], "GetGradesIntent")

    def test_intents(self):
        cases = {
            "mes notes": "GetGradesIntent",
            "c'est quoi mes devoirs pour jeudi": "GetHomeworkIntent",
            "mon emploi du temps demain": "GetScheduleIntent",
            "j'ai quoi aujourd'hui": "GetScheduleIntent",
            "mon prochain cours": "GetNextClassIntent",
            "mes prochains contrôles": "GetAssessmentsIntent",
            "mes absences": "GetAbsencesIntent",
            "mes nouveaux messages": "GetMessagesIntent",
            "aide": "HelpIntent",
            "stop": "StopIntent",
            "bonjour la météo": None,
        }
        for text, expected in cases.items():
            self.assertEqual(understand(text, MONDAY)[0], expected, text)
        self.assertEqual(
            understand("mes devoirs pour jeudi", MONDAY)[1], {"jour": {"value": "2026-12-10"}}
        )

    def test_dialogflow_cx_and_es(self):
        kind, name, slots, _ = dialogflow_request(
            {
                "fulfillmentInfo": {"tag": "devoirs"},
                "sessionInfo": {"parameters": {"jour": {"year": 2026, "month": 12, "day": 11}}},
                "text": "mes devoirs vendredi",
            },
            MONDAY,
        )
        self.assertEqual((kind, name, slots), ("cx", "GetHomeworkIntent", {"jour": {"value": "2026-12-11"}}))
        kind, name, slots, _ = dialogflow_request(
            {
                "queryResult": {
                    "queryText": "mon emploi du temps",
                    "parameters": {"jour": "2026-12-08T12:00:00+01:00"},
                    "intent": {"displayName": "GetScheduleIntent"},
                }
            },
            MONDAY,
        )
        self.assertEqual((kind, name, slots), ("es", "GetScheduleIntent", {"jour": {"value": "2026-12-08"}}))
        # Intent de repli : la phrase est comprise par le serveur.
        _, name, _, _ = dialogflow_request(
            {"queryResult": {"queryText": "mes notes", "intent": {"displayName": "Default Fallback Intent"}}},
            MONDAY,
        )
        self.assertEqual(name, "GetGradesIntent")
        # Date absurde envoyée par l'agent : ignorée, pas d'erreur.
        _, name, slots, _ = dialogflow_request(
            {"fulfillmentInfo": {"tag": "devoirs"},
             "sessionInfo": {"parameters": {"jour": {"year": 10**30, "month": 1, "day": 1}}}},
            MONDAY,
        )
        self.assertEqual((name, slots), ("GetHomeworkIntent", {}))


class GoogleServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
        self.store = AccountStore(self.tmp.name)
        self.user = self.store.register("a@example.test", "a" * 12)
        self.service = FakeService()
        skill = AlexaSkill(self.store, services={self.user: self.service}, clock=lambda: datetime(2026, 12, 7, 9, 0))
        self.google = GoogleAssistant(skill)
        self.key = self.store.create_google_key(self.user)
        handler = type("H", (oauth_server.OAuthHandler,), {"skill": skill, "google": self.google})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()

    def _post(self, path, payload, key=None):
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        request = urllib.request.Request(self.base + path, json.dumps(payload).encode(), headers)
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read())

    def test_key_is_hashed_and_replaceable(self):
        raw = self.store.db.execute("SELECT key_hash FROM google_keys").fetchone()[0]
        self.assertNotIn(self.key, raw)
        self.assertEqual(self.store.user_for_google_key(self.key), self.user)
        new = self.store.create_google_key(self.user)
        with self.assertRaises(PermissionError):
            self.store.user_for_google_key(self.key)
        self.store.revoke_google_key(self.user)
        with self.assertRaises(PermissionError):
            self.store.user_for_google_key(new)

    def test_webhook_requires_key(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._post("/google/webhook", {"queryResult": {"queryText": "mes notes"}})
        self.assertEqual(caught.exception.code, 401)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self._post("/google/webhook", {"queryResult": {"queryText": "mes notes"}}, "ecggh_faux")
        self.assertEqual(caught.exception.code, 401)

    def test_dialogflow_es_webhook(self):
        result = self._post(
            "/google/webhook",
            {"queryResult": {"queryText": "mes devoirs pour mercredi", "intent": {"displayName": "devoirs"}}},
            self.key,
        )
        self.assertIn("fulfillmentText", result)
        self.assertIn(("homework", date(2026, 12, 9)), self.service.calls)

    def test_dialogflow_cx_webhook(self):
        result = self._post(
            "/google/webhook", {"fulfillmentInfo": {"tag": "notes"}, "text": "mes notes"}, self.key
        )
        self.assertTrue(result["fulfillmentResponse"]["messages"][0]["text"]["text"][0])
        self.assertIn(("grades", None), self.service.calls)

    def test_ask_get_text_and_post_json(self):
        url = self.base + "/google/ask?format=text&q=mon+emploi+du+temps+demain&key=" + self.key
        with urllib.request.urlopen(url, timeout=5) as response:
            self.assertTrue(response.read().decode())
            self.assertTrue(response.headers["Content-Type"].startswith("text/plain"))
        self.assertIn(("timetable", date(2026, 12, 8)), self.service.calls)
        result = self._post("/google/ask", {"q": "aide"}, self.key)
        self.assertEqual(result["intent"], "HelpIntent")
        self.assertFalse(result["fin"])

    def test_launch_keeps_conversation_open(self):
        text, end = self.google.answer(self.user, "LaunchRequest", {})
        self.assertIn("Bienvenue", text)
        self.assertFalse(end)

    def test_voice_app_is_served_without_key(self):
        """L'app vocale (PWA) est publique : la clé reste dans le téléphone."""
        with urllib.request.urlopen(self.base + "/google/app", timeout=5) as response:
            page = response.read().decode()
            csp = response.headers["Content-Security-Policy"]
            self.assertIn("/google/app/manifest.webmanifest", page)
            self.assertIn("script-src 'self'", csp)
            self.assertNotIn("unsafe-inline", csp)
            self.assertEqual(response.headers["Permissions-Policy"], "microphone=(self)")
        with urllib.request.urlopen(self.base + "/google/app/manifest.webmanifest", timeout=5) as response:
            manifest = json.loads(response.read())
            self.assertEqual(manifest["start_url"], "/google/app")
            self.assertTrue(manifest["shortcuts"])
        with urllib.request.urlopen(self.base + "/google/app/sw.js", timeout=5) as response:
            self.assertEqual(response.headers["Service-Worker-Allowed"], "/google/app")
            self.assertNotIn("/google/ask", response.read().decode())
        with urllib.request.urlopen(self.base + "/google/app/icon-192.png", timeout=5) as response:
            self.assertTrue(response.read().startswith(b"\x89PNG"))
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.base + "/google/app/../../etc/passwd", timeout=5)
        self.assertEqual(caught.exception.code, 404)


class RoutingTests(unittest.TestCase):
    """Le routeur de test et les Caddyfile envoient les mêmes chemins au service oauth."""

    def test_site_forms_stay_on_web(self):
        import dev_server

        for path in ("/google/key", "/google/revoke", "/dashboard", "/"):
            self.assertEqual(dev_server.backend_port(path), dev_server.WEB_PORT, path)
        for path in ("/google/ask?q=aide", "/google/webhook", "/google/home/token", "/google/home/authorize?state=x", "/google/app", "/google/app/app.js", "/alexa", "/oauth/token"):
            self.assertEqual(dev_server.backend_port(path), dev_server.OAUTH_PORT, path)

    def test_caddyfiles_do_not_send_key_form_to_oauth(self):
        from pathlib import Path

        for name in ("Caddyfile", "Caddyfile.router"):
            text = Path(__file__).with_name(name).read_text()
            self.assertNotIn("reverse_proxy /google/*", text, name)
            self.assertIn("@google path /google/ask /google/webhook /google/app /google/app/* /google/home/*", text, name)


if __name__ == "__main__":
    unittest.main()
