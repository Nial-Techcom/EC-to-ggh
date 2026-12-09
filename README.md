# EC-to-ggh — Configuration côté Google (« skill » Google)

> **Branche de documentation.** Le code à jour est sur
> [`main`](https://github.com/Nial-Techcom/EC-to-ggh/tree/main). L'installation
> du serveur est sur la branche
> [`installation-serveur`](https://github.com/Nial-Techcom/EC-to-ggh/tree/installation-serveur),
> l'audit complet sur [`audit-system`](https://github.com/Nial-Techcom/EC-to-ggh/tree/audit-system).

Ce guide est l'équivalent, côté Google, du guide `configuration-alexa-skill`
d'EC-to-Alexa : tout ce qu'il faut régler **chez nous** pour que l'élève
puisse demander « mes cours », « mes notes », « mes devoirs »…

## Sommaire

1. [Ce qui remplace la skill Alexa](#1-ce-qui-remplace-la-skill-alexa)
2. [Prérequis](#2-prérequis)
3. [Créer la clé Google sur le site](#3-créer-la-clé-google-sur-le-site)
4. [Vérifier le serveur](#4-vérifier-le-serveur)
5. [Agent Dialogflow (conversation)](#5-agent-dialogflow-conversation)
6. [Parler à l'agent](#6-parler-à-lagent)
7. [App Google Home / app Android](#7-app-google-home--app-android)
8. [Raccourcis](#8-raccourcis)
9. [Modifier les phrases comprises](#9-modifier-les-phrases-comprises)
10. [Plusieurs élèves](#10-plusieurs-élèves)
11. [Dépannage](#11-dépannage)

---

## 1. Ce qui remplace la skill Alexa

Google a arrêté en juin 2023 les « Conversational Actions » : on ne peut
plus publier l'équivalent d'une skill Alexa sur « Ok Google » ni sur les
enceintes Google/Nest. EC-to-ggh propose donc trois portes d'entrée, toutes
servies par le même moteur que la skill Alexa :

| Alexa | EC-to-ggh | Porte d'entrée |
| --- | --- | --- |
| Skill « Mon Carnet Scolaire » (modèle vocal) | **Agent Dialogflow** généré depuis le même modèle vocal | `POST /google/webhook` |
| Liaison de compte OAuth (Account Linking) | **Clé Google** créée sur le site | en-tête `Authorization: Bearer ecggh_…` |
| Enceinte Echo / app Alexa | Page web Dialogflow, app Android (Google Home), raccourcis | `/google/webhook`, `/google/ask` |

| Côté Alexa (console Amazon) | Côté Google |
| --- | --- |
| Endpoint `https://…/alexa` | Fulfillment → Webhook `https://…/google/webhook` |
| Invocation « mon carnet scolaire » | Agent « EC to ggh » (intent d'accueil `Accueil`) |
| Intents `GetScheduleIntent`, `GetHomeworkIntent`… | Mêmes intents, mêmes phrases d'exemple, même slot `jour` (`@sys.date`) |
| Skill ID, Vendor ID, Client Secret | Rien : seule la clé Google identifie l'élève |

## 2. Prérequis

- Le serveur est installé et répond en HTTPS (branche `installation-serveur`).
- Un **compte Google** (celui qui créera l'agent Dialogflow).
- Python 3 sur la machine où tu génères l'agent (le serveur, ou un PC avec le
  dépôt cloné : `git clone https://github.com/Nial-Techcom/EC-to-ggh.git`).

Dans les exemples : serveur `https://ec-to-ggh.mondomaine.fr`, clé
`ecggh_XXXX`.

## 3. Créer la clé Google sur le site

1. Ouvre `https://ec-to-ggh.mondomaine.fr`, crée ton compte (ou connecte-toi).
2. **Étape 2 – École Directe** : identifiant et mot de passe École Directe.
   Si École Directe pose sa question de sécurité, réponds-y sur la page : la
   réponse est mémorisée (hachée) et réutilisée automatiquement.
3. **Étape 3 – Google** : **Créer ma clé Google**.
4. **Copie la clé immédiatement** (`ecggh_…`) : elle n'est **affichée qu'une
   fois**. Le tableau de bord montre ensuite seulement sa date de création et
   la dernière demande.

Clé perdue ou divulguée : **« Créer une nouvelle clé »** (l'ancienne est
refusée tout de suite) ou **« Révoquer l'accès de Google »**.

## 4. Vérifier le serveur

```bash
curl -s "https://ec-to-ggh.mondomaine.fr/google/ask?format=text&q=aide" -H "Authorization: Bearer ecggh_XXXX"
# Tu peux me demander : mon emploi du temps demain, mon prochain cours, …
curl -s "https://ec-to-ggh.mondomaine.fr/google/ask?format=text&q=mes+devoirs+pour+demain" -H "Authorization: Bearer ecggh_XXXX"
```

Sous Windows (PowerShell) :

```powershell
Invoke-RestMethod "https://ec-to-ggh.mondomaine.fr/google/ask?format=text&q=aide" -Headers @{Authorization="Bearer ecggh_XXXX"}
```

`401` = clé fausse ou révoquée. `404` = le proxy n'envoie pas `/google/*`
au serveur (voir `installation-serveur`, §5).

## 5. Agent Dialogflow (conversation)

C'est la partie qui ressemble le plus à la skill Alexa : on ouvre l'agent,
il dit bonjour, puis répond à chaque question.

### 5.1 Générer l'agent

Depuis le dossier du dépôt (branche `main`) :

```bash
python build_dialogflow_agent.py --url https://ec-to-ggh.mondomaine.fr --key ecggh_XXXX
```

Le fichier `dialogflow-agent/EC-to-ggh.zip` est créé. Il contient ta clé
(dans la configuration du webhook) : ne le partage pas et ne le commite pas
(le dossier est dans `.gitignore`). Sans `--key`, le zip ne contient pas de
clé : il faudra la saisir à l'étape 5.3.

Contenu de l'agent :

| Intent | Phrases d'exemple (extrait) | Paramètre |
| --- | --- | --- |
| `Accueil` (événement `WELCOME`) | « bonjour », « ouvre mon carnet scolaire » | — |
| `GetTodayScheduleIntent` | « mon emploi du temps aujourd'hui » | — |
| `GetTomorrowScheduleIntent` | « j'ai quoi demain » | — |
| `GetScheduleIntent` | « mon emploi du temps {jour} » | `jour` (`@sys.date`) |
| `GetNextClassIntent` | « mon prochain cours » | — |
| `GetHomeworkIntent` | « mes devoirs pour {jour} » | `jour` (`@sys.date`) |
| `GetGradesIntent` | « mes notes » | — |
| `GetAssessmentsIntent` | « mes prochaines évaluations » | — |
| `GetAbsencesIntent` | « mes absences » | — |
| `GetMessagesIntent` | « mes messages » | — |
| `HelpIntent`, `StopIntent` | « aide », « stop » | — |
| `Default Fallback Intent` | (phrase non reconnue) | le serveur essaie de la comprendre seul |

Tous les intents appellent le webhook : les réponses sont toujours calculées
par le serveur avec les vraies données École Directe.

### 5.2 Importer l'agent

1. Va sur <https://dialogflow.cloud.google.com> (Dialogflow **ES**), connecte-toi.
2. **Create agent** : nom `EC-to-ggh`, **Default language : French – fr**,
   **Default time zone : (GMT+1:00) Europe/Paris**, **Create**. Accepte la
   création du projet Google Cloud proposé.
3. ⚙ (à côté du nom de l'agent) → **Export and Import** → **RESTORE FROM ZIP**
   → choisis `EC-to-ggh.zip` → tape `RESTORE` → **Restore**.
4. Attends la fin de l'entraînement (« Agent training completed »).

### 5.3 Vérifier le webhook

**Fulfillment** (menu de gauche) :

| Champ | Valeur |
| --- | --- |
| Webhook | **Enabled** |
| URL | `https://ec-to-ggh.mondomaine.fr/google/webhook` |
| Basic auth | vide |
| Headers | clé `Authorization`, valeur `Bearer ecggh_XXXX` |
| Domains | Disable webhook for all domains |

**Save**.

### 5.4 Tester

À droite, **Try it now** :

1. `bonjour` → « Bienvenue sur ton carnet École Directe. Que veux-tu savoir ? »
2. `mes devoirs pour demain` → la liste des devoirs.
3. `mes notes`, `mon prochain cours`, `stop`.

**DIAGNOSTIC INFO** montre la requête et la réponse du webhook. Côté
serveur : `docker compose logs --tail=20 oauth | grep google` affiche
`[ec-to-ggh] /google/webhook acceptée : GetHomeworkIntent`.

### 5.5 Dialogflow CX (optionnel)

Le même webhook accepte le format CX. Dans l'agent CX : **Manage → Webhooks
→ Create**, URL `https://ec-to-ggh.mondomaine.fr/google/webhook`, en-tête
`Authorization: Bearer ecggh_XXXX`. Dans chaque route, appelle le webhook
avec un **tag** : `accueil`, `emploi_du_temps`, `demain`, `prochain_cours`,
`devoirs`, `evaluations`, `notes`, `absences`, `messages`, `aide`, `stop`.
Un paramètre de session `jour` (`@sys.date`) est pris en compte. Sans tag,
le serveur comprend la phrase de l'utilisateur.

## 6. Parler à l'agent

- **Integrations → Web Demo** → **Enable** : une page web avec micro
  (Chrome). Mets-la en favori ou sur l'écran d'accueil du téléphone. Ne la
  partage pas : elle répond avec **ton** École Directe.
- **Integrations → Telegram / Messenger / Dialogflow Phone Gateway** : selon
  tes besoins.
- L'intégration « Google Assistant » de Dialogflow ne fonctionne plus (arrêt
  des Conversational Actions).

## 7. App Google Home / app Android

L'API Google Home (console Google Home Developer) pilote des appareils ; elle
ne permet pas d'ajouter une commande vocale à l'assistant. Ton app peut en
revanche faire la dictée, interroger EC-to-ggh et lire la réponse, comme une
conversation Alexa.

```
POST https://ec-to-ggh.mondomaine.fr/google/ask
Authorization: Bearer ecggh_XXXX
Content-Type: application/json

{"q": "mes devoirs pour jeudi"}
```

Réponse :

```json
{"question": "mes devoirs pour jeudi", "intent": "GetHomeworkIntent",
 "text": "Pour jeudi, tu as 2 devoirs. …", "fin": true}
```

`fin` = `false` quand l'assistant attend une autre question (accueil, aide,
phrase non comprise) : relance alors la dictée.

```kotlin
// 1. Dictée Android
val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
    .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fr-FR")
dictation.launch(intent)

// 2. Question au serveur (hors du thread principal)
suspend fun ask(question: String): JSONObject = withContext(Dispatchers.IO) {
    val url = URL("https://ec-to-ggh.mondomaine.fr/google/ask")
    (url.openConnection() as HttpURLConnection).run {
        requestMethod = "POST"
        doOutput = true
        setRequestProperty("Authorization", "Bearer " + BuildConfig.EC_GGH_KEY)
        setRequestProperty("Content-Type", "application/json")
        outputStream.write(JSONObject().put("q", question).toString().toByteArray())
        JSONObject(inputStream.bufferedReader().readText())
    }
}

// 3. Lecture à voix haute
val answer = ask(question)
tts.speak(answer.getString("text"), TextToSpeech.QUEUE_FLUSH, null, "ec-to-ggh")
if (!answer.getBoolean("fin")) dictation.launch(intent)
```

La clé ne va pas dans le code source : `local.properties` → `BuildConfig`,
ou saisie au premier lancement et stockage chiffré (EncryptedSharedPreferences).

## 8. Raccourcis

`GET /google/ask?format=text&q=<question>` renvoie seulement le texte.

| Outil | Réglage |
| --- | --- |
| **HTTP Shortcuts** (Android) | GET `https://ec-to-ggh.mondomaine.fr/google/ask?format=text&q=mes+devoirs+pour+demain`, en-tête `Authorization: Bearer ecggh_XXXX`, réponse « lire à voix haute ». Lancer : « Ok Google, ouvre HTTP Shortcuts ». |
| **Tasker** | Action HTTP Request (même URL et en-tête), puis Say `%http_data`. |
| **Raccourcis** (iPhone) | « Obtenir le contenu de l'URL » (en-tête `Authorization`), puis « Énoncer le texte ». |
| Navigateur | `…/google/ask?format=text&q=mes+notes&key=ecggh_XXXX` (la clé est alors dans l'URL : favoris et historique). |

Préfère toujours l'en-tête `Authorization` au paramètre `key=` : une URL
avec clé peut se retrouver dans un historique ou un journal.

## 9. Modifier les phrases comprises

Les phrases viennent de `skill-package/interactionModels/custom/fr-FR.json`
(le modèle vocal partagé avec Alexa).

1. Ajoute des phrases dans `samples` de l'intent voulu (`{jour}` pour une
   date), sur `main`, puis commit et push.
2. Régénère l'agent (§5.1) et réimporte-le avec **IMPORT FROM ZIP**
   (fusion) ou **RESTORE FROM ZIP** (remplacement).

Les phrases libres (`/google/ask`, intent de repli) sont comprises par
`google_assistant.py` (`understand`) : mots-clés et dates en français.

## 10. Plusieurs élèves

Une clé = un compte EC-to-ggh = un École Directe.

- **Dialogflow** : la clé est dans l'en-tête du webhook, donc **un agent par
  élève** (chacun importe son zip, avec sa clé, dans son compte Google).
- **App / raccourcis** : chaque élève met sa propre clé.

## 11. Dépannage

| Symptôme | Cause et solution |
| --- | --- |
| « Je regarde ça… » dans Dialogflow | Le webhook n'a pas répondu : Fulfillment désactivé, mauvaise URL, ou intent sans « Enable webhook call ». Regarde **DIAGNOSTIC INFO**. |
| `Webhook call failed. Error: UNAUTHENTICATED` / 401 | En-tête `Authorization` manquant ou faux, ou clé régénérée sur le site. |
| `Webhook call failed. Error: NOT_FOUND` / 404 | URL du webhook fausse (`/google/webhook`), ou le proxy n'envoie pas `/google/*`. |
| `DEADLINE_EXCEEDED` | École Directe a mis plus de 5 s : réessaie. |
| « Ton compte École Directe n'est pas connecté » | Refaire l'étape 2 du site. |
| « question de sécurité que je ne connais pas encore » | Sur le site : « Répondre à la question de sécurité » (une seule fois par question). |
| « Je n'ai pas compris » | Phrase hors modèle : ajoute-la (§9) ou reformule (« mes devoirs pour lundi »). |
| La date n'est pas prise en compte | L'intent n'a pas de paramètre `jour` : utilise `GetScheduleIntent` / `GetHomeworkIntent`, ou dis la date explicitement (« jeudi », « le 15/12 »). |
