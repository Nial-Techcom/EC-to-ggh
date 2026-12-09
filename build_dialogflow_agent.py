"""Génère l'agent Dialogflow ES d'EC-to-ggh (fichier .zip à importer).

Les phrases d'exemple viennent du même modèle vocal que la skill Alexa
(skill-package/interactionModels/custom/fr-FR.json) : les deux projets
comprennent donc exactement les mêmes questions.

    python build_dialogflow_agent.py --url https://ecole.mondomaine.fr --key ecggh_…

puis, dans https://dialogflow.cloud.google.com : Paramètres de l'agent ›
Export and Import › RESTORE FROM ZIP. Sans --key, ajoutez l'en-tête
« Authorization: Bearer <clé> » dans Fulfillment › Webhook.
"""

from __future__ import annotations

import argparse
import json
import re
import uuid
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODEL = ROOT / "skill-package" / "interactionModels" / "custom" / "fr-FR.json"
EXAMPLE_DAY = "demain"

EXTRA = {
    "Accueil": (["bonjour", "salut", "ouvre mon carnet scolaire", "parler à EC to ggh"], ["WELCOME"]),
    "HelpIntent": (["aide", "aide-moi", "qu'est-ce que je peux te demander", "que sais-tu faire"], []),
    "StopIntent": (["stop", "arrête", "annule", "au revoir", "merci c'est tout"], []),
}


def _uid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ec-to-ggh/" + name))


def _phrase(sample: str) -> dict:
    parts = re.split(r"(\{jour\})", sample)
    data = []
    for part in parts:
        if not part:
            continue
        if part == "{jour}":
            data.append({"text": EXAMPLE_DAY, "alias": "jour", "meta": "@sys.date", "userDefined": True})
        else:
            data.append({"text": part, "userDefined": False})
    return {"id": _uid(sample), "data": data, "isTemplate": False, "count": 0, "lang": "fr", "updated": 0}


def _intent(name: str, samples: list[str], events: list[str], has_day: bool, fallback: bool = False) -> tuple[dict, list]:
    parameters = []
    if has_day:
        parameters.append(
            {"id": _uid(name + "/jour"), "name": "jour", "required": False, "dataType": "@sys.date",
             "value": "$jour", "defaultValue": "", "isList": False, "prompts": [],
             "promptMessages": [], "noMatchPromptMessages": [], "noInputPromptMessages": [],
             "outputDialogContexts": []}
        )
    intent = {
        "id": _uid(name),
        "name": name,
        "auto": True,
        "contexts": [],
        "responses": [{
            "resetContexts": False,
            "action": name,
            "affectedContexts": [],
            "parameters": parameters,
            "messages": [{"type": "0", "title": "", "textToSpeech": "", "lang": "fr",
                          "speech": ["Je regarde ça…"], "condition": ""}],
            "speech": [],
        }],
        "priority": 500000,
        "webhookUsed": True,
        "webhookForSlotFilling": False,
        "fallbackIntent": fallback,
        "events": [{"name": e} for e in events],
        "conditionalResponses": [],
        "condition": "",
        "conditionalFollowupEvents": [],
    }
    return intent, [_phrase(s) for s in samples]


def build(url: str, key: str, out: Path) -> Path:
    model = json.loads(MODEL.read_text(encoding="utf-8"))["interactionModel"]["languageModel"]
    files: dict[str, object] = {}
    for item in model["intents"]:
        name = item["name"]
        if name.startswith("AMAZON."):
            continue
        samples = item.get("samples") or []
        has_day = any(s["name"] == "jour" for s in item.get("slots") or [])
        intent, says = _intent(name, samples, [], has_day)
        files[f"intents/{name}.json"] = intent
        files[f"intents/{name}_usersays_fr.json"] = says
    for name, (samples, events) in EXTRA.items():
        intent, says = _intent(name, samples, events, False)
        files[f"intents/{name}.json"] = intent
        files[f"intents/{name}_usersays_fr.json"] = says
    fallback, _ = _intent("Default Fallback Intent", [], [], False, fallback=True)
    files["intents/Default Fallback Intent.json"] = fallback
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    files["agent.json"] = {
        "description": "EC to ggh : ton carnet École Directe (emploi du temps, devoirs, notes…)",
        "language": "fr",
        "shortDescription": "",
        "examples": "",
        "linkToDocs": "",
        "displayName": "EC to ggh",
        "disableInteractionLogs": True,
        "disableStackdriverLogs": True,
        "defaultTimezone": "Europe/Paris",
        "isPrivate": True,
        "mlMinConfidence": 0.3,
        "supportedLanguages": [],
        "enableOnePlatformApi": True,
        "onePlatformApiVersion": "v2",
        "analyzeQueryTextSentiment": False,
        "enabledKnowledgeBaseNames": [],
        "knowledgeServiceConfidenceAdjustment": 0.0,
        "dialogBuilderMode": False,
        "baseActionPackagesUrl": "",
        "enableSpellCorrection": False,
        "webhook": {
            "url": url.rstrip("/") + "/google/webhook",
            "username": "",
            "headers": headers,
            "available": True,
            "useForDomains": False,
            "cloudFunctionsEnabled": False,
            "cloudFunctionsInitialized": False,
        },
    }
    files["package.json"] = {"version": "1.0.0"}
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in sorted(files.items()):
            archive.writestr(path, json.dumps(content, ensure_ascii=False, indent=2))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="https://VOTRE_DOMAINE", help="adresse publique du serveur")
    parser.add_argument("--key", default="", help="clé Google du compte (affichée une fois sur le site)")
    parser.add_argument("--out", default="dialogflow-agent/EC-to-ggh.zip")
    args = parser.parse_args()
    path = build(args.url, args.key, ROOT / args.out if not Path(args.out).is_absolute() else Path(args.out))
    print(f"Agent Dialogflow écrit dans {path}")
    if not args.key:
        print("Pensez à ajouter l'en-tête Authorization: Bearer <clé Google> dans Fulfillment › Webhook.")


if __name__ == "__main__":
    main()
