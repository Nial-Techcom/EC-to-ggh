# EC-to-ggh — École Directe sur Google

EC-to-ggh relie un compte **École Directe** à ton **assistant Google**. Tu lui
demandes ton emploi du temps, tes devoirs ou tes notes, et il te répond avec
tes vraies données École Directe.

> « Parler à EC to ggh. »  — « Bienvenue sur ton carnet École Directe. Que veux-tu savoir ? »
> « Mon emploi du temps demain. »
> — « Demain, tu as 3 cours, de 8 heures 10 à 17 heures. À 8 heures 10,
> Pratique professionnelle en salle C305… »

Le projet fonctionne **exactement comme [EC-to-Alexa](https://github.com/Nial-Techcom/EC-to-Alexa)** :
même site pour créer son compte et connecter École Directe, même mémoire des
questions de sécurité (QCM), mêmes phrases, mêmes tests. Seule la porte
d'entrée change : Google au lieu d'Alexa (Alexa reste disponible en option).

## Ce qu'il faut savoir sur Google

Google a arrêté en juin 2023 les « Conversational Actions » (l'équivalent des
skills Alexa sur « Ok Google »). EC-to-ggh propose donc trois portes d'entrée,
toutes branchées sur le même serveur :

| Porte d'entrée | Conversation (« Que veux-tu savoir ? ») | Où |
| --- | --- | --- |
| **Agent Dialogflow** (`/google/webhook`) | oui, comme la skill Alexa | simulateur Dialogflow, intégrations Dialogflow (web, Telegram, téléphonie…) |
| **App Google Home / app Android perso** (`/google/ask`) | oui : l'app envoie la phrase, lit la réponse | ton téléphone, avec la synthèse vocale Android |
| **Raccourci** (`/google/ask?format=text`) | une question par raccourci | routine Google Home, Raccourcis/Tasker, navigateur |

Le guide pas à pas est dans [`docs/GOOGLE.md`](./docs/GOOGLE.md).

## Ce que tu peux demander

| Tu dis | Réponse |
| --- | --- |
| « Parler à EC to ggh », « bonjour » | Un message d'accueil, puis il attend ta question. |
| « mon emploi du temps », « j'ai quoi demain », « j'ai cours lundi » | Les cours du jour demandé, avec l'heure, la matière, la salle et les cours annulés. |
| « mon prochain cours » | La matière, l'heure, la salle et le professeur. |
| « mes devoirs », « mes devoirs pour jeudi » | Le contenu de chaque devoir, par défaut pour le prochain jour de cours. |
| « mes prochaines évaluations », « mes contrôles » | Les contrôles annoncés dans les 14 prochains jours. |
| « mes notes » | Les dernières notes. |
| « mes absences » | Absences, retards et ce qui n'est pas justifié. |
| « mes messages » | Les nouveaux messages, avec l'expéditeur et l'objet. |
| « aide » | La liste des questions possibles. |
| « stop » | « À bientôt. » |

Les dates comprises : aujourd'hui, demain, après-demain, un jour de la
semaine (« jeudi », « lundi prochain »), « le 15/12 », « le 3 janvier ».

## Le site web

Chaque élève utilise le site du serveur (par exemple `https://ec-to-ggh.mondomaine.fr`) :

1. **créer son compte EC-to-ggh** (e-mail et mot de passe propres au service) ;
2. **connecter École Directe** : identifiants vérifiés puis chiffrés ; la
   question de sécurité (QCM) s'affiche sur la page et sa réponse est
   mémorisée **hachée**, pour y répondre seul la fois suivante ;
3. **créer sa clé Google** : elle est affichée une seule fois et identifie
   l'élève auprès du serveur (webhook Dialogflow, app, raccourci). Le tableau
   de bord montre ensuite sa date de création et la dernière demande.

Le site propose aussi « Essayer sans enceinte », « Oublier ces réponses »,
« Révoquer l'accès de Google », l'export JSON et la suppression du compte.

## Installation rapide du serveur

Même installation qu'EC-to-Alexa (Docker, Caddy ou Zoraxy, nom de domaine en HTTPS) :

```bash
git clone https://github.com/Nial-Techcom/EC-to-ggh.git
cd EC-to-ggh
./install.sh            # WITH_ALEXA=1 ./install.sh pour configurer aussi Alexa
```

Mises à jour : `./update.sh` (sauvegarde, `git pull`, tests, redémarrage).

## Données conservées

| Donnée | Forme dans la base |
| --- | --- |
| E-mail du compte EC-to-ggh | en clair (identifiant de connexion) |
| Mot de passe du site | haché (PBKDF2-SHA256, sel aléatoire) |
| Identifiant et mot de passe École Directe, appareil mémorisé (UUID, `cn`/`cv`) | chiffrés (Fernet) |
| Réponses aux questions de sécurité École Directe | hachées (HMAC-SHA256 avec clé secrète) |
| Identifiant élève École Directe | en clair (affiché sur le tableau de bord) |
| Clé Google, jetons de session, codes OAuth, jetons Alexa, jetons CSRF | empreinte SHA-256 seulement |
| Compte Alexa lié (`amzn1.ask.account…`), date de liaison et de dernière demande | en clair |
| Journal d'audit (création de compte, liaisons, QCM rempli automatiquement…) | type d'événement et date, sans contenu |

Les données scolaires (emploi du temps, notes, devoirs, messages) ne sont
**jamais enregistrées** : elles sont lues à la demande auprès d'École Directe.
La clé de chiffrement et de hachage (`ECO_TO_ALEXA_SECRET_KEY`) est dans
`.env`, pas dans la base. Une sauvegarde de la base est faite à chaque mise à
jour (`update.sh`, dossier `backups/`).

## Architecture

```
                  Internet (HTTPS 443)
 Dialogflow · app Google Home · raccourci · navigateur ─▶ reverse proxy (Zoraxy, ou Caddy intégré)
                                  │  certificat Let's Encrypt
                                  ▼
                        routeur interne (Caddy)
                     ┌────────────┴─────────────┐
  /google/*, /oauth/*, /alexa             tout le reste
                     ▼                          ▼
             oauth_server.py            account_server.py
   (webhook Google + Alexa, OAuth)    (site : comptes, École Directe,
                     │                    liaison Amazon, simulateur)
                     └──────── SQLite (volume Docker) ─┘
                                  │
                                  ▼
                        API École Directe
```

| Fichier | Rôle |
| --- | --- |
| `account_server.py` | Site web : comptes, connexion École Directe et QCM, bouton « Lier mon compte Amazon », simulateur, export et suppression. |
| `google_assistant.py` | Couche Google : webhook Dialogflow CX/ES, compréhension des phrases en français (`/google/ask`). |
| `build_dialogflow_agent.py` | Génère l'agent Dialogflow ES (zip à importer) à partir du modèle vocal commun. |
| `docs/GOOGLE.md` | Guide pas à pas : clé Google, Dialogflow, app Google Home, raccourcis. |
| `oauth_server.py` | Liaison de compte OAuth 2.0 (`/oauth/authorize`, `/oauth/token`, `/oauth/revoke`) et webhook de la skill (`/alexa`). |
| `alexa_verify.py` | Vérification de chaque requête Alexa selon les règles d'Amazon. |
| `amazon_link.py` | Liaison lancée depuis le site (Login with Amazon et API Skill Enablement). |
| `application.py` | Stockage SQLite (comptes, jetons, liaisons chiffrées), logique de la skill. |
| `alexa_speech.py` | Construction des phrases lues par Alexa. |
| `ecole_directe.py` | Client de l'API École Directe (QCM, appareil mémorisé). |
| `ui.py` | Gabarit HTML et feuille de style du site (sans JavaScript). |
| `skill-package/` | Manifeste et modèle vocal fr-FR de la skill. |
| `install.sh` | Installation (Docker, secrets, certificat interne, questions sur la skill) ; relançable sans risque. |
| `update.sh` | Mise à jour : sauvegarde de la base, `git pull`, tests, redémarrage. |
| `.env.example` | Modèle de configuration (le vrai `.env` n'est jamais commité). |
| `test_*.py` | Tests automatiques (site, OAuth, vérification Alexa, phrases, client École Directe, sécurité). |
| `CHECKLIST.md` | Suivi des fonctionnalités. |
| `docker-compose.yml`, `Caddyfile`, `Caddyfile.router` | Déploiement Docker : Caddy HTTPS intégré, ou routeur interne derrière un proxy existant. |
| `web.py` | Outil local de test de l'API École Directe (réponses brutes). |

Technologies : Python 3.12 (serveurs HTTP de la bibliothèque standard, sans
framework), SQLite, `cryptography`, `certifi`, `tzdata`, Docker Compose et
Caddy. Le site n'utilise aucun JavaScript.

## Sécurité

- **Identifiants École Directe** : chiffrés (Fernet) avec une clé propre au
  serveur, jamais affichés ni journalisés. L'identifiant élève provient
  uniquement de la réponse d'École Directe, jamais d'un champ de formulaire.
- **Mots de passe du site** : hachés avec PBKDF2-SHA256 (210 000 itérations).
  Les jetons de session, OAuth et Alexa ne sont stockés que sous forme
  d'empreinte.
- **Webhook Alexa** : chaque requête est vérifiée comme l'exige Amazon
  (signature `Signature-256`, certificat `echo-api.amazon.com` remontant à
  une autorité de confiance, horodatage de moins de 150 secondes, identifiant
  de la skill). Il reste fermé tant que la skill n'est pas configurée.
- **Liaison de compte** : codes OAuth à usage unique, secret client
  obligatoire, PKCE pour la liaison depuis le site, `state` lié à la session.
- **Site** : aucun JavaScript, CSP stricte, jeton CSRF sur chaque formulaire,
  cookies `HttpOnly`/`Secure`/`SameSite=Lax`, limitation de débit.
- **Réponses au QCM** : jamais en clair. Question et réponse sont stockées
  en HMAC-SHA256, avec une clé dérivée de `ECO_TO_ALEXA_SECRET_KEY` (absente
  de la base) et liées au compte et à l'identifiant École Directe. Le serveur
  ne fait que reconnaître, parmi les propositions d'École Directe, celle qui a
  déjà été acceptée. Une réponse refusée est oubliée, et l'élève peut tout
  effacer depuis le site (« Oublier ces réponses »).
- **Clé Google** : `ecggh_…` aléatoire (256 bits), affichée une seule fois,
  stockée en empreinte SHA-256, révocable et remplaçable depuis le site.
  Sans clé valide, `/google/*` répond 401.
- **Isolation** : chaque compte ne voit que ses données. Un compte Alexa
  n'est lié qu'à un seul compte EC-to-Alexa.
- **Réseau** : seuls les ports 80 et 443 du proxy sont exposés à Internet.
  Le trajet proxy → serveur peut rester chiffré (routeur HTTPS interne).

## Journaux

Le service `oauth` écrit une ligne `[ec-to-ggh] …` pour chaque requête
Google ou Alexa (acceptée, ou refusée avec la raison) et pour chaque liaison de compte,
sans jeton, mot de passe ni donnée scolaire. Voir le guide
`installation-serveur` pour les lire et pour le dépannage.

## Limites connues

- « Ok Google, parle à EC to ggh » sur une enceinte Google/Nest n'est plus
  possible : Google a fermé les Conversational Actions en 2023. Voir les portes
  d'entrée ci-dessus.
- Une clé Google = un élève : chaque élève importe son propre agent Dialogflow
  (ou met sa clé dans son app / raccourci).
- Français (France) uniquement.
- L'API d'École Directe n'est pas officielle : si École Directe la modifie, il
  peut falloir mettre à jour `ecole_directe.py`.
- Pensé pour un **compte élève** École Directe (un compte parent n'utilise
  que le premier profil renvoyé).
- Dialogflow attend le webhook 5 secondes au plus (Alexa 8) : si École
  Directe est très lente, la réponse est un message d'erreur.

EC-to-ggh n'est affilié ni à École Directe, ni à Google, ni à Amazon. Il ne contourne
aucune protection : chaque réponse au QCM d'École Directe est d'abord donnée
par l'élève, le serveur ne fait que la rejouer quand la même question revient.

## Développement

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt        # Windows : .venv\Scripts\pip
.venv/bin/python -m unittest discover -p "test_*.py"
```

Les tests n'effectuent aucun appel réseau : École Directe et Amazon sont
simulés. Ils sont aussi lancés par `update.sh` avant chaque redémarrage du
serveur. Pour lancer le site en local, mettez `ECO_TO_ALEXA_SECURE_COOKIES=0`
et une clé `ECO_TO_ALEXA_SECRET_KEY` dans `.env`, puis lancez
`python account_server.py` (http://127.0.0.1:8000).

Suivi des fonctionnalités : [`CHECKLIST.md`](./CHECKLIST.md).
