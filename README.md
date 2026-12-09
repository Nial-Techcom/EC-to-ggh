# EC-to-ggh — Audit complet du système

> **Branche de documentation.** Le code audité est sur
> [`main`](https://github.com/Nial-Techcom/EC-to-ggh/tree/main). Installation :
> branche [`installation-serveur`](https://github.com/Nial-Techcom/EC-to-ggh/tree/installation-serveur).
> Configuration Google : branche
> [`configuration-google-skill`](https://github.com/Nial-Techcom/EC-to-ggh/tree/configuration-google-skill).

| | |
| --- | --- |
| Version auditée | `main` @ `78e9ee9` (release **v1.1.0**) |
| Date | 9 décembre 2026 |
| Périmètre | Code Python du dépôt, configuration Docker / Caddy, scripts `install.sh` et `update.sh`, dépendances, portes d'entrée Google (`/google/*`) |
| Hors périmètre | Serveur de production réel, Zoraxy, box, comptes Google/Dialogflow, API École Directe (non officielle) |

## Sommaire

1. [Résumé](#1-résumé)
2. [Méthode](#2-méthode)
3. [Architecture et surfaces d'attaque](#3-architecture-et-surfaces-dattaque)
4. [Données personnelles](#4-données-personnelles)
5. [Contrôles en place](#5-contrôles-en-place)
6. [Constats](#6-constats)
7. [Dépendances](#7-dépendances)
8. [Tests](#8-tests)
9. [Exploitation et sauvegardes](#9-exploitation-et-sauvegardes)
10. [Recommandations](#10-recommandations)
11. [Refaire l'audit](#11-refaire-laudit)

---

## 1. Résumé

| Indicateur | Résultat |
| --- | --- |
| Tests automatiques | **103 / 103** réussis (Linux, Python 3.13 ; Windows PC304-14, Python 3.12) |
| Analyse statique (bandit, hors tests) | **0** problème |
| Dépendances vulnérables (pip-audit) | **7** avis sur `cryptography` 46.0.7 → **corrigé** (passage à `>=50,<52`) |
| Constats | 0 critique · 0 élevé · **2 moyens** · **4 faibles** · 3 informatifs |
| Corrigés pendant l'audit | 3 (dépendance, erreur 500 sur date invalide, préfixe de journal) |

Conclusion : la base héritée d'EC-to-Alexa est solide (chiffrement, hachage,
CSRF, CSP stricte, aucun JavaScript, conteneurs non-root). La couche Google
ajoutée reste dans le même niveau d'exigence : clé aléatoire de 256 bits
stockée hachée, isolation par compte, corps de requête bornés. Les points
restants portent surtout sur l'exploitation (clé dans les URL, limite de
débit commune aux serveurs de Google, délai Dialogflow).

## 2. Méthode

1. Lecture du code de tous les modules (`account_server.py`,
   `oauth_server.py`, `application.py`, `google_assistant.py`,
   `ecole_directe.py`, `alexa_verify.py`, `amazon_link.py`, `ui.py`) et de la
   configuration (`Dockerfile`, `docker-compose.yml`, `Caddyfile*`,
   `install.sh`, `update.sh`, `.env.example`, `.gitignore`).
2. Analyse statique : `bandit -r . -x ./test_*.py`.
3. Audit des dépendances : `pip-audit -r requirements.txt`.
4. Exécution de la suite de tests sur deux systèmes.
5. Essais ciblés sur les entrées Google : clé absente / fausse / révoquée,
   formats Dialogflow ES et CX, dates invalides, phrases libres, corps trop
   gros, mauvais `Content-Type`.

## 3. Architecture et surfaces d'attaque

```
Internet ─HTTPS─▶ proxy (Zoraxy ou Caddy) ─▶ routeur Caddy
                     ├─ /google/*, /oauth/*, /alexa ─▶ oauth_server.py (8001)
                     └─ le reste ────────────────────▶ account_server.py (8000)
                                      │
                               SQLite (volume Docker) ── API École Directe
```

| Entrée | Authentification | Données renvoyées |
| --- | --- | --- |
| `GET/POST /` , `/login`, `/register` | aucune (publique) | formulaires |
| `/dashboard`, `/simulate`, `/google/key`, … | cookie de session + jeton CSRF | données du compte connecté |
| `POST /google/webhook` | clé Google (`Authorization: Bearer`) | réponse scolaire de l'élève de la clé |
| `GET/POST /google/ask` | clé Google (en-tête ou `?key=`) | idem |
| `POST /alexa` | signature Amazon + jeton OAuth (si Alexa activé) | idem |
| `/oauth/*` | secret client OAuth (si Alexa activé) | jetons |
| `/healthz` | aucune | état sans donnée personnelle |

Sans `ALEXA_SKILL_ID`, `/alexa` et l'étape Alexa du site sont fermés.

## 4. Données personnelles

| Donnée | Stockage | Commentaire |
| --- | --- | --- |
| E-mail du compte | clair | identifiant de connexion |
| Mot de passe du site | PBKDF2-SHA256, 210 000 itérations, sel aléatoire | conforme aux recommandations actuelles |
| Identifiants École Directe, appareil mémorisé | chiffrés Fernet (AES-128-CBC + HMAC) | clé dans `.env`, hors base |
| Réponses QCM École Directe | HMAC-SHA256, clé dérivée du secret | jamais en clair |
| **Clé Google** | empreinte SHA-256, une par compte | affichée une fois ; date de création et de dernier usage |
| Sessions, CSRF, jetons OAuth/Alexa | empreinte SHA-256 | expiration en base |
| Identifiant élève École Directe | clair | affiché sur le tableau de bord |
| Journal d'audit | type d'événement + date | `google_key_created`, `google_key_revoked`, … |
| Données scolaires | **jamais stockées** | lues à la demande |

Droits des élèves : export JSON (`/account/export`, inclut l'état de la clé
Google) et suppression du compte (cascade sur toutes les tables, dont
`google_keys`).

## 5. Contrôles en place

| Domaine | Contrôle | Statut |
| --- | --- | --- |
| Authentification site | PBKDF2, limitation 5 essais/min par compte et 30/min par IP | ✅ |
| Sessions | cookies `HttpOnly`, `Secure`, `SameSite=Lax`, 24 h | ✅ |
| CSRF | jeton par session sur chaque formulaire | ✅ |
| Navigateur | aucun JavaScript, CSP `default-src 'none'`, `nosniff`, `Referrer-Policy`, `no-store` | ✅ |
| HTTPS | Let's Encrypt (Caddy/Zoraxy), HSTS 1 an en mode `caddy`, routeur interne TLS | ✅ |
| Clé Google | `secrets.token_urlsafe(32)` (256 bits), préfixe `ecggh_`, longueur bornée, empreinte SHA-256, révocation et rotation immédiates | ✅ |
| Isolation | chaque clé / session ne lit que le compte associé ; le moteur reçoit un `user_id`, jamais un identifiant venant de la requête | ✅ |
| Entrées HTTP | `Content-Length` exact obligatoire, `Content-Type` vérifié, corps ≤ 32 Ko (site) / 128 Ko (webhooks), 64 Ko au proxy, question ≤ 500 caractères | ✅ |
| Robustesse | toute exception renvoie une erreur JSON sans détail ; les regex de compréhension sont linéaires (pas de ReDoS) | ✅ |
| Journaux | une ligne par requête Google/Alexa, sans clé, jeton ni donnée scolaire | ✅ |
| Conteneurs | utilisateur `appuser` non-root, ports liés à `127.0.0.1` par défaut, données dans un volume | ✅ |
| Secrets | `.env` et `dialogflow-agent/` (zip avec clé) ignorés par Git ; secrets générés par `openssl rand` | ✅ |
| Mises à jour | `update.sh` : sauvegarde, `git pull --ff-only`, tests, redémarrage seulement si OK | ✅ |

## 6. Constats

Échelle : **Critique / Élevé / Moyen / Faible / Info**.

| # | Gravité | Constat | Statut |
| --- | --- | --- | --- |
| A1 | Moyen | `cryptography` limitée à `<47` : la version installée (46.0.7) embarque un OpenSSL vulnérable (GHSA-537c-gmf6-5ccf) et un vérificateur X.509 affecté (PYSEC-2026-3552/3553/3554). `alexa_verify.py` vérifie des chaînes de certificats. | **Corrigé** : `cryptography>=50,<52` (commit `78e9ee9`), 103 tests OK avec 51.0.1. |
| A2 | Moyen | `GET /google/ask?key=…` accepte la clé dans l'URL. Elle peut alors finir dans l'historique du navigateur, les favoris ou les journaux d'accès du proxy (Zoraxy). | **Ouvert, accepté** : nécessaire pour les outils sans en-têtes. Documenté : préférer `Authorization: Bearer`, désactiver les journaux d'URL du proxy, régénérer la clé en cas de doute. |
| A3 | Faible | Une date Dialogflow hors limites (année géante) provoquait une erreur 500 (`OverflowError`). Pas de fuite, mais réponse d'erreur au lieu d'un repli. | **Corrigé** (`78e9ee9`) + test de non-régression. |
| A4 | Faible | Limitation de débit par IP (60/min) sur `oauth_server`. Les webhooks Dialogflow de **tous** les élèves arrivent depuis les IP de Google : au-delà d'environ 60 questions/min cumulées, des requêtes légitimes seraient refusées (429). | **Ouvert** : sans impact à l'échelle d'une classe. À revoir si le nombre d'élèves augmente (limite par clé plutôt que par IP). |
| A5 | Faible | Dialogflow ES attend le webhook 5 s, alors que le client École Directe a un délai de 6 s : une réponse lente d'École Directe donne `DEADLINE_EXCEEDED` côté Dialogflow. | **Ouvert** : documenté. Option : délai de 4 s pour les requêtes Google. |
| A6 | Faible | Le webhook Google n'a pas de contrôle d'origine propre à Google (pas de signature comme Alexa) : la clé est le seul secret. | **Accepté** : clé de 256 bits, comparaison par empreinte, révocable. Dialogflow ne signe pas ses webhooks. |
| A7 | Info | Préfixe de journal `[ec-to-alexa]` restant dans `account_server.py`. | **Corrigé** (`78e9ee9`). |
| A8 | Info | Les noms internes (`ECO_TO_ALEXA_*`, `ec_to_alexa.sqlite3`, volume) sont hérités d'EC-to-Alexa. | **Accepté** : garde la compatibilité des sauvegardes et des scripts. |
| A9 | Info | « Ok Google » sur enceinte Google/Nest impossible (arrêt des Conversational Actions, 2023). | Limite de la plateforme, documentée. |

## 7. Dépendances

| Paquet | Contrainte | Version testée | Statut |
| --- | --- | --- | --- |
| `cryptography` | `>=50,<52` | 51.0.1 | aucun avis connu |
| `certifi` | `>=2024.2.2` | dernière | aucun avis connu |
| `tzdata` | `>=2024.1` | dernière | aucun avis connu |
| Image Docker | `python:3.12-slim` | — | reconstruite à chaque `update.sh` |

Aucune autre dépendance : serveurs HTTP de la bibliothèque standard, pas de
framework, pas de JavaScript.

## 8. Tests

| Fichier | Couvre |
| --- | --- |
| `test_google_assistant.py` | compréhension des phrases et des dates, Dialogflow ES/CX, clé Google (hachage, rotation, révocation), refus sans clé (401), `/google/ask` texte et JSON, date invalide |
| `test_account_server.py` | parcours complet du site, QCM, CSRF, clé Google affichée une fois puis révocable, export/suppression, en-têtes de sécurité |
| `test_application.py` | stockage, chiffrement, isolation, OAuth |
| `test_alexa_verify.py`, `test_alexa_speech.py` | vérification Amazon, phrases lues |
| `test_ecole_directe.py` | client École Directe simulé |
| `test_security.py` | lecture bornée des corps, webhook Alexa fermé par défaut |

Aucun test n'appelle le réseau : École Directe, Amazon et Google sont simulés.

## 9. Exploitation et sauvegardes

- Sauvegarde SQLite cohérente à chaque mise à jour (10 conservées), restauration documentée.
- Le `.env` (clé de chiffrement) doit être sauvegardé **à part** : sans lui,
  les liaisons École Directe sont perdues.
- Les fichiers `backups/` et les zip d'agent Dialogflow contiennent des
  données sensibles (respectivement données personnelles et clé Google).
- Journaux : `docker compose logs oauth | grep ec-to-ggh`.

## 10. Recommandations

| Priorité | Action |
| --- | --- |
| 1 | Garder `cryptography` à jour : lancer `pip-audit -r requirements.txt` avant chaque release. |
| 2 | Utiliser l'en-tête `Authorization` partout ; réserver `?key=` aux outils qui n'ont pas d'en-têtes ; ne pas journaliser les URL complètes dans le proxy (A2). |
| 3 | Si plus de ~30 élèves : limiter `/google/*` par clé plutôt que par IP (A4). |
| 4 | Réduire le délai École Directe à 4 s pour les requêtes Google (A5). |
| 5 | Activer HSTS dans Zoraxy en mode `router` (déjà actif en mode `caddy`). |
| 6 | Refaire cet audit à chaque version majeure. |

## 11. Refaire l'audit

Depuis le dépôt (branche `main`) :

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt bandit pip-audit        # Windows : .venv\Scripts\pip
.venv/bin/python -m unittest discover -p "test_*.py"             # 103 tests
.venv/bin/bandit -q -r . -x ./test_*.py,./.venv
.venv/bin/pip-audit -r requirements.txt
```

Vérifications en production (remplacer le domaine et la clé) :

```bash
curl -s https://ec-to-ggh.mondomaine.fr/healthz                                   # {"status":"ok"}
curl -s -o /dev/null -w "%{http_code}\n" "https://ec-to-ggh.mondomaine.fr/google/ask?q=aide"   # 401
curl -sI https://ec-to-ggh.mondomaine.fr/ | grep -i -E "content-security|strict-transport|x-content-type"
```
