"""Couche Google d'EC-to-ggh : Dialogflow (CX et ES) et requêtes en texte libre.

Le moteur est le même que celui de la skill Alexa (``AlexaSkill.handle_for_user``) :
mêmes intents, mêmes phrases, même client École Directe. Ce module ne fait que :

* traduire une requête Google (webhook Dialogflow CX, webhook Dialogflow ES,
  ou simple phrase envoyée par une app Google Home / un raccourci) en
  « intent + emplacements » au format interne ;
* renvoyer la réponse dans le format attendu par l'appelant.

L'élève est identifié par sa **clé Google** (créée sur le site, stockée hachée),
transmise dans l'en-tête ``Authorization: Bearer …`` ou, à défaut, dans le
paramètre ``key`` de l'URL (pour les outils qui ne savent pas envoyer d'en-tête).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta
from typing import Any

# Intents internes reconnus par AlexaSkill._answer
INTENTS = {
    "GetTodayScheduleIntent",
    "GetTomorrowScheduleIntent",
    "GetScheduleIntent",
    "GetNextClassIntent",
    "GetHomeworkIntent",
    "GetGradesIntent",
    "GetAbsencesIntent",
    "GetMessagesIntent",
    "GetAssessmentsIntent",
}

# Noms d'intents ou de tags Dialogflow acceptés en plus des noms internes.
ALIASES = {
    "emploi_du_temps": "GetScheduleIntent",
    "emploi-du-temps": "GetScheduleIntent",
    "schedule": "GetScheduleIntent",
    "aujourdhui": "GetTodayScheduleIntent",
    "demain": "GetTomorrowScheduleIntent",
    "prochain_cours": "GetNextClassIntent",
    "next_class": "GetNextClassIntent",
    "devoirs": "GetHomeworkIntent",
    "homework": "GetHomeworkIntent",
    "notes": "GetGradesIntent",
    "grades": "GetGradesIntent",
    "absences": "GetAbsencesIntent",
    "messages": "GetMessagesIntent",
    "evaluations": "GetAssessmentsIntent",
    "assessments": "GetAssessmentsIntent",
    "aide": "HelpIntent",
    "help": "HelpIntent",
    "stop": "StopIntent",
    "accueil": "LaunchRequest",
    "welcome": "LaunchRequest",
    "default welcome intent": "LaunchRequest",
    "default fallback intent": "FallbackIntent",
}

WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MONTHS = [
    "janvier", "fevrier", "mars", "avril", "mai", "juin",
    "juillet", "aout", "septembre", "octobre", "novembre", "decembre",
]


def _plain(text: str) -> str:
    """Minuscules sans accents ni apostrophes typographiques."""
    text = unicodedata.normalize("NFKD", text.replace("’", "'").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def parse_day(text: str, today: date) -> date | None:
    """Reconnaît « aujourd'hui », « demain », « après-demain », « lundi », « 12 mars », « 12/03 »."""
    t = _plain(text)
    if "apres-demain" in t or "apres demain" in t:
        return today + timedelta(days=2)
    if "demain" in t:
        return today + timedelta(days=1)
    if "aujourd" in t or "ce jour" in t:
        return today
    if "hier" in t:
        return today - timedelta(days=1)
    match = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if match:
        try:
            return date(int(match[1]), int(match[2]), int(match[3]))
        except ValueError:
            return None
    match = re.search(r"\b(\d{1,2})[/.](\d{1,2})(?:[/.](\d{2,4}))?\b", t)
    if match:
        return _build_date(today, int(match[1]), int(match[2]), match[3])
    match = re.search(r"\b(\d{1,2}|1er|premier)\s+(" + "|".join(MONTHS) + r")\b", t)
    if match:
        day = 1 if match[1] in {"1er", "premier"} else int(match[1])
        return _build_date(today, day, MONTHS.index(match[2]) + 1, None)
    for index, name in enumerate(WEEKDAYS):
        if re.search(rf"\b{name}\b", t):
            delta = (index - today.weekday()) % 7
            if "prochain" in t and delta == 0:
                delta = 7
            return today + timedelta(days=delta)
    return None


def _build_date(today: date, day: int, month: int, year: str | None) -> date | None:
    if year:
        y = int(year)
        y = y + 2000 if y < 100 else y
    else:
        y = today.year
        # « le 3 janvier » dit en décembre : l'année suivante.
        if month < today.month - 6:
            y += 1
    try:
        return date(y, month, day)
    except ValueError:
        return None


def understand(text: str, today: date) -> tuple[str | None, dict[str, Any]]:
    """Mini-compréhension du français pour les phrases libres.

    Renvoie (intent interne, emplacements au format Alexa) ou (None, {}).
    """
    t = _plain(text).strip()
    if not t:
        return "LaunchRequest", {}
    day = parse_day(t, today)
    slots = {"jour": {"value": day.isoformat()}} if day else {}
    if re.search(r"\b(stop|arrete|annule|au revoir|c'est tout|ca ira|non merci)\b", t) or t in {"merci", "merci beaucoup", "non", "rien"}:
        return "StopIntent", {}
    if re.search(r"\b(aide|help|que sais-tu|tu sais faire|quoi demander)\b", t):
        return "HelpIntent", {}
    if re.search(r"\b(message|messages|mail|mails|courrier)\b", t):
        return "GetMessagesIntent", {}
    if re.search(r"\b(absence|absences|retard|retards|absent)\b", t):
        return "GetAbsencesIntent", {}
    if re.search(r"\b(evaluation|evaluations|controle|controles|interro|interros|examen|examens|ds|devoir surveille|devoirs surveilles)\b", t):
        return "GetAssessmentsIntent", {}
    if re.search(r"\b(note|notes|moyenne|moyennes|resultat|resultats)\b", t):
        return "GetGradesIntent", {}
    if re.search(r"\b(devoir|devoirs|cahier de texte|a faire|travail)\b", t):
        return "GetHomeworkIntent", slots
    if re.search(r"\b(prochain cours|cours suivant|apres|ensuite|maintenant)\b", t) and not day:
        return "GetNextClassIntent", {}
    if re.search(r"\b(emploi du temps|edt|cours|planning|journee|commence|finis|termine|j'ai quoi|ai-je quoi|programme)\b", t):
        if day:
            return "GetScheduleIntent", slots
        return "GetTodayScheduleIntent", {}
    if day:
        return "GetScheduleIntent", slots
    return None, {}


def _resolve(name: str | None) -> str | None:
    if not name:
        return None
    if name in INTENTS or name in {"HelpIntent", "StopIntent", "LaunchRequest", "FallbackIntent"}:
        return name
    return ALIASES.get(_plain(name).strip())


def _param_date(value: Any) -> str | None:
    """Paramètre @sys.date de Dialogflow : chaîne ISO (ES) ou objet {year, month, day} (CX)."""
    if isinstance(value, list):
        value = value[0] if value else None
    if isinstance(value, dict):
        if {"year", "month", "day"} <= set(value):
            try:
                return date(int(value["year"]), int(value["month"]), int(value["day"])).isoformat()
            except (TypeError, ValueError, OverflowError):
                return None
        value = value.get("date") or value.get("startDate")
    if isinstance(value, str) and len(value) >= 10:
        try:
            return datetime.fromisoformat(value[:10]).date().isoformat()
        except ValueError:
            return None
    return None


def dialogflow_request(payload: dict[str, Any], today: date) -> tuple[str, str | None, dict[str, Any], str]:
    """Analyse un webhook Dialogflow.

    Renvoie (format « cx » ou « es », intent interne, emplacements, texte de l'utilisateur).
    """
    if "fulfillmentInfo" in payload or "sessionInfo" in payload:
        kind = "cx"
        tag = (payload.get("fulfillmentInfo") or {}).get("tag")
        params = (payload.get("sessionInfo") or {}).get("parameters") or {}
        intent_info = payload.get("intentInfo") or {}
        params = {**{k: (v or {}).get("resolvedValue") for k, v in (intent_info.get("parameters") or {}).items()}, **params}
        text = str(payload.get("text") or payload.get("transcript") or "")
        name = _resolve(tag) or _resolve(intent_info.get("displayName"))
    else:
        kind = "es"
        result = payload.get("queryResult") or {}
        params = result.get("parameters") or {}
        text = str(result.get("queryText") or "")
        name = _resolve((result.get("intent") or {}).get("displayName")) or _resolve(
            (result.get("action") or "")
        )
    slots: dict[str, Any] = {}
    iso = _param_date(params.get("jour") or params.get("date"))
    if iso:
        slots["jour"] = {"value": iso}
    if name in {None, "FallbackIntent"} and text:
        guessed, guessed_slots = understand(text, today)
        if guessed:
            name = guessed
            slots = slots or guessed_slots
    elif name and not slots and text:
        # Date dite dans la phrase mais non extraite par l'agent.
        _, guessed_slots = understand(text, today)
        if "jour" in guessed_slots and name in {"GetScheduleIntent", "GetHomeworkIntent", "GetTodayScheduleIntent", "GetTomorrowScheduleIntent"}:
            slots = guessed_slots
            if name in {"GetTodayScheduleIntent", "GetTomorrowScheduleIntent"}:
                name = "GetScheduleIntent"
    return kind, name, slots, text


def internal_request(name: str | None, slots: dict[str, Any]) -> dict[str, Any]:
    """Requête au format attendu par AlexaSkill.handle_for_user."""
    if name == "LaunchRequest":
        return {"request": {"type": "LaunchRequest"}}
    return {"request": {"type": "IntentRequest", "intent": {"name": name or "", "slots": slots}}}


def spoken_text(response: dict[str, Any]) -> tuple[str, bool]:
    """Texte et fin de conversation depuis une réponse du moteur."""
    body = response.get("response") or {}
    card = body.get("card") or {}
    text = card.get("content") if card.get("type") == "Simple" and card.get("title") == "École Directe" else None
    if not text:
        ssml = ((body.get("outputSpeech") or {}).get("ssml")) or ""
        text = re.sub(r"</?speak>", "", ssml)
        text = text.replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")
    return text, bool(body.get("shouldEndSession", True))


def dialogflow_response(kind: str, text: str, end: bool) -> dict[str, Any]:
    if kind == "cx":
        payload: dict[str, Any] = {
            "fulfillmentResponse": {"messages": [{"text": {"text": [text]}}]},
            "sessionInfo": {"parameters": {"ec_fin": end}},
        }
        return payload
    return {
        "fulfillmentText": text,
        "fulfillmentMessages": [{"text": {"text": [text]}}],
    }


class GoogleAssistant:
    """Relie les requêtes Google au moteur commun (``AlexaSkill``)."""

    HELP = (
        "Tu peux me demander : mon emploi du temps demain, mon prochain cours, "
        "mes devoirs pour lundi, mes notes, mes prochaines évaluations, "
        "mes absences ou mes messages."
    )

    def __init__(self, skill: Any) -> None:
        self.skill = skill

    def _today(self) -> date:
        return self.skill.clock().date()

    def answer(self, user_id: int, name: str | None, slots: dict[str, Any]) -> tuple[str, bool]:
        if name == "StopIntent":
            return "À bientôt.", True
        if name == "HelpIntent":
            return self.HELP, False
        if name is None or name == "FallbackIntent":
            return "Je n'ai pas compris. " + self.HELP, False
        response = self.skill.handle_for_user(user_id, internal_request(name, slots))
        text, end = spoken_text(response)
        text = text.replace("EC to Alexa", "EC to ggh")
        if name == "LaunchRequest":
            return text, False
        return text, end

    def ask(self, user_id: int, question: str) -> dict[str, Any]:
        name, slots = understand(question, self._today())
        text, end = self.answer(user_id, name, slots)
        return {"question": question, "intent": name, "text": text, "fin": end}

    def webhook(self, user_id: int, payload: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
        kind, name, slots, _ = dialogflow_request(payload, self._today())
        text, end = self.answer(user_id, name, slots)
        return dialogflow_response(kind, text, end), name
