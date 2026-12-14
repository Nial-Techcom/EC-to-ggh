# EC-to-ggh — Installation et maintenance du serveur

> **Branche de documentation.** Le code à jour et la description du projet
> sont sur [`main`](https://github.com/Nial-Techcom/EC-to-ggh/tree/main) :
> c'est **toujours `main` que le serveur doit suivre**. La configuration
> côté Google (clé, agent Dialogflow, app, raccourcis) est sur la branche
> [`configuration-google-skill`](https://github.com/Nial-Techcom/EC-to-ggh/tree/configuration-google-skill),
> l'audit complet sur [`audit-system`](https://github.com/Nial-Techcom/EC-to-ggh/tree/audit-system).

Exemple utilisé dans ce guide : domaine `ec-to-ggh.mondomaine.fr`, serveur
`192.168.1.156`, Zoraxy sur une autre machine, dépôt cloné dans
`/opt/ec-to-ggh`. Remplace par tes valeurs.

## Sommaire

1. [Vue d'ensemble](#1-vue-densemble)
2. [Prérequis](#2-prérequis)
3. [Réseau : box et DNS](#3-réseau--box-et-dns)
4. [Installer le serveur](#4-installer-le-serveur)
5. [Configurer Zoraxy](#5-configurer-zoraxy)
6. [Vérifier](#6-vérifier)
7. [Mettre à jour](#7-mettre-à-jour)
8. [Changer de nom de domaine](#8-changer-de-nom-de-domaine)
9. [Changer d'IP ou de machine](#9-changer-dip-ou-de-machine)
10. [Sauvegarder et restaurer](#10-sauvegarder-et-restaurer)
11. [Changer les secrets](#11-changer-les-secrets)
12. [Référence du fichier `.env`](#12-référence-du-fichier-env)
13. [Journaux et dépannage](#13-journaux-et-dépannage)

---

## 1. Vue d'ensemble

Le serveur fait tourner trois conteneurs Docker :

| Service | Port interne | Rôle |
| --- | --- | --- |
| `web` | 8000 | Site : comptes, École Directe, clé Google, simulateur. |
| `oauth` | 8001 | Portes d'entrée Google (`/google/webhook`, `/google/ask`) et, en option, Alexa (`/alexa`, `/oauth/*`). |
| `router` **ou** `caddy` | 8443 / 8080, ou 80 / 443 | Répartit les chemins entre `web` et `oauth`. |

Deux modes, au choix, enregistrés dans `.env` (`COMPOSE_PROFILES`) :

| Mode | Quand l'utiliser | HTTPS public assuré par |
| --- | --- | --- |
| **`router`** (recommandé chez soi) | Un reverse proxy (Zoraxy, Nginx Proxy Manager…) occupe déjà les ports 80/443. | Le proxy existant. Le routeur interne écoute en HTTPS sur 8443 (certificat interne) et en HTTP sur 8080. |
| **`caddy`** | Le serveur est seul derrière la box, ou c'est un VPS. | Caddy intégré, qui obtient lui-même le certificat Let's Encrypt. |

```
Dialogflow · app · raccourci · navigateur ──HTTPS 443──▶ box ──▶ Zoraxy (Let's Encrypt)
                                                                   │ HTTPS interne, chemin intact
                                                                   ▼
                                                 routeur :8443 (EC-to-ggh)
                                   ├─ /google/*, /oauth/*, /alexa ─▶ oauth :8001
                                   └─ tout le reste ───────────────▶ web   :8000
```

Les données (base SQLite) sont dans le volume Docker `ec-to-ggh_ec_to_alexa_data`
(le nom interne du volume est hérité d'EC-to-Alexa, il ne faut pas le changer).
Les secrets sont dans `.env` (jamais dans Git).

## 2. Prérequis

- Une machine **Debian 12/13 ou Ubuntu** allumée en permanence (VM, conteneur
  LXC Proxmox, Raspberry Pi 64 bits ou VPS), avec un accès `root` ou `sudo`.
  - **Conteneur LXC Proxmox** : activer les options **nesting** et
    **keyctl** du conteneur (Options → Features), nécessaires à Docker.
- Un **nom de domaine** dont tu gères le DNS (Cloudflare ou autre).
  Dialogflow n'appelle qu'un webhook **HTTPS avec un certificat valide**.
- Une **IPv4 publique** avec les ports 80 et 443 disponibles. Chez Free,
  vérifier que l'IPv4 n'est pas « partagée » (voir §3).
- Un **compte Google** pour Dialogflow (guide de la branche
  `configuration-google-skill`). Aucun compte Amazon n'est nécessaire.

## 3. Réseau : box et DNS

### Ports à rediriger sur la box

**Seulement TCP 80 et TCP 443, vers la machine du reverse proxy.**

| Port public | Destination | Rôle |
| --- | --- | --- |
| TCP 443 | IP locale de Zoraxy (ou du serveur en mode `caddy`), port 443 | Webhook Dialogflow, `/google/ask`, site. |
| TCP 80 | même IP, port 80 | Obtention et renouvellement Let's Encrypt, redirection vers HTTPS. |

Ne redirige **jamais** 8000, 8001, 8080, 8443 ni le port d'administration de
Zoraxy.

**Freebox** : Freebox OS → Paramètres de la Freebox → mode avancé →
**Gestion des ports** → Ajouter une redirection (TCP, port 443 → IP de
Zoraxy:443, puis 80 → IP de Zoraxy:80).
- **IPv4 partagée** : si la plage de ports de l'abonnement exclut 80/443,
  demande une **IPv4 full-stack** dans l'espace abonné Free, puis redémarre la
  Freebox.
- Le port HTTPS de l'**accès à distance** de Freebox OS ne doit pas être 443.
- Donne une **IP fixe** (bail DHCP statique) à Zoraxy et au serveur.

### DNS (Cloudflare)

| Type | Nom | Contenu | Proxy |
| --- | --- | --- | --- |
| A | `ec-to-ggh` | IP publique de la box | **DNS only** (nuage gris) |

Si tu proxifies (nuage orange), règle SSL/TLS sur **Full (strict)** et
vérifie qu'aucune règle WAF / « Bot Fight Mode » ne bloque les serveurs de
Google (le webhook Dialogflow vient de Google Cloud). Pas d'enregistrement
`AAAA` tant que le 443 n'est pas ouvert en IPv6 vers le proxy.

## 4. Installer le serveur

### 4.1 Récupérer le code (branche `main`)

```bash
apt update && apt install -y git
git clone https://github.com/Nial-Techcom/EC-to-ggh.git /opt/ec-to-ggh
cd /opt/ec-to-ggh
cp .env.example .env
```

### 4.2 Adapter `.env` avant la première installation

Seulement en mode `router`, selon l'emplacement du proxy :

| Le proxy (Zoraxy) est… | À mettre dans `.env` | Cible à donner au proxy |
| --- | --- | --- |
| sur **une autre machine** | `EXPOSE_ADDR=192.168.1.156` (IP du serveur) | `192.168.1.156:8443` (TLS) |
| sur **la même machine** | `WEB_PORT=18000` (Zoraxy occupe déjà 8000) | `127.0.0.1:8443` (TLS) |

### 4.3 Lancer l'installation

```bash
COMPOSE_PROFILES=router ./install.sh        # ou COMPOSE_PROFILES=caddy
```

Le script installe Docker si besoin, génère les secrets, crée le certificat
interne du routeur (`router-tls/`), construit les images, lance les tests et
démarre les services. Il ne pose qu'une question : le **nom de domaine**
(`ec-to-ggh.mondomaine.fr`). Les questions Alexa n'apparaissent qu'avec
`WITH_ALEXA=1 ./install.sh` (optionnel).

À la fin, le script affiche la règle à créer dans le proxy et le bloc
**« Google (Dialogflow) »** : adresse du site, commande pour générer l'agent,
URL de `/google/ask`. La suite se passe dans le guide
`configuration-google-skill`.

## 5. Configurer Zoraxy

1. **Certificat** : TLS / SSL certificates → ACME → certificat Let's Encrypt
   pour `ec-to-ggh.mondomaine.fr`, avec renouvellement automatique.
2. **Règle** : Create Proxy Rule →
   - type **Host**, domaine `ec-to-ggh.mondomaine.fr` ;
   - cible `192.168.1.156:8443` ;
   - **Require TLS** : activé, **Skip Verification** : activé (certificat
     interne auto-signé) ;
   - **Destinations → Health-check URI** : `/healthz` ;
   - **aucun répertoire virtuel** : Zoraxy retire le préfixe d'un répertoire
     virtuel (`/google/webhook` arriverait en `/webhook`), le routeur interne
     répartit lui-même les chemins.
3. **Status → Advance Settings → Minimum TLS Version : TLS v1.2.**
4. **Sécurité de la règle** : pas d'authentification (Basic Auth, SSO), pas de
   captcha, pas de filtrage par pays ni de blocage des hébergeurs sur ce
   domaine : le webhook Dialogflow vient des serveurs de Google.
5. **Journaux d'accès** : si Zoraxy enregistre les URL complètes, les appels
   `/google/ask?key=…` y laissent la clé Google. Préfère l'en-tête
   `Authorization: Bearer` (voir le guide Google) ou désactive ces journaux.

En mode `caddy`, cette étape n'existe pas : Caddy obtient le certificat tout
seul dès que le DNS et les ports 80/443 pointent vers le serveur.

## 6. Vérifier

Sur le serveur :

```bash
cd /opt/ec-to-ggh
docker compose ps                                     # web, oauth, router : running
curl -sk https://192.168.1.156:8443/healthz           # {"status":"ok"}
```

Depuis l'extérieur (téléphone en 4G ou autre réseau) :

```bash
curl -s https://ec-to-ggh.mondomaine.fr/healthz
# {"status":"ok"}                         → proxy, certificat et routeur OK
curl -s "https://ec-to-ggh.mondomaine.fr/google/ask?q=aide"
# {"error": "invalid_key"}                → /google arrive au service oauth (refus normal : pas de clé)
```

Puis, sur le site : créer un compte, connecter École Directe, poser une
question dans « Essayer sans enceinte », créer la clé Google et refaire :

```bash
curl -s "https://ec-to-ggh.mondomaine.fr/google/ask?format=text&q=aide" -H "Authorization: Bearer ecggh_XXXX"
# Tu peux me demander : …
```

## 7. Mettre à jour

### Mise à jour courante

```bash
cd /opt/ec-to-ggh
./update.sh
```

Le script :

1. **sauvegarde la base** dans `backups/` (copie SQLite cohérente, les 10
   dernières sont gardées) ;
2. récupère la dernière version de `main` (`git pull --ff-only`) ;
3. signale les **nouvelles variables** de `.env.example` absentes de ton
   `.env`. Relance alors `./install.sh` pour les renseigner ;
4. reconstruit les images et **lance les tests**. En cas d'échec, il
   s'arrête et les services en place continuent de tourner ;
5. redémarre les services.

Les données, `.env`, les clés Google et le certificat interne sont conservés.

### Installer une version précise (release)

Les versions publiées sont listées dans
[Releases](https://github.com/Nial-Techcom/EC-to-ggh/releases) :

```bash
cd /opt/ec-to-ggh
git fetch --tags
git checkout v1.1.0
docker compose up -d --build
git checkout main                      # pour reprendre les mises à jour ensuite
```

### Quand relancer `install.sh`

- `update.sh` signale de nouvelles variables ;
- tu changes le domaine, le mode (`router`/`caddy`), l'IP ou les ports ;
- tu actives Alexa en plus (`WITH_ALEXA=1 ./install.sh`).

`install.sh` est relançable sans risque : il garde toutes les valeurs déjà
présentes.

### Revenir à la version précédente

```bash
cd /opt/ec-to-ggh
git log --oneline -5                   # repérer le commit (ou le tag) précédent
git checkout <commit>
docker compose up -d --build
# si la base a été modifiée par la nouvelle version : restaurer la sauvegarde (§10)
git checkout main
```

## 8. Changer de nom de domaine

1. **DNS** : crée l'enregistrement `A` du nouveau nom (§3). Garde l'ancien
   quelques jours.
2. **Zoraxy** : ajoute une règle pour le nouveau nom (même cible, mêmes
   options, §5) et obtiens son certificat.
3. **Serveur** :
   ```bash
   cd /opt/ec-to-ggh
   sed -i 's#^ECO_TO_ALEXA_PUBLIC_URL=.*#ECO_TO_ALEXA_PUBLIC_URL=https://nouveau.mondomaine.fr#' .env
   rm -rf router-tls                       # le certificat interne sera recréé pour le nouveau nom
   DOMAIN=nouveau.mondomaine.fr COMPOSE_PROFILES=router ./install.sh
   ```
4. **Google** : dans Dialogflow, **Fulfillment → Webhook → URL** :
   `https://nouveau.mondomaine.fr/google/webhook`, **Save**. Mets aussi à
   jour l'adresse dans l'app et les raccourcis. Les clés Google restent
   valables, rien à recréer.
5. **Vérifier** (§6) avec le nouveau nom, puis retire l'ancien nom de Zoraxy
   et du DNS.

## 9. Changer d'IP ou de machine

### Le serveur change d'IP locale

```bash
cd /opt/ec-to-ggh
sed -i 's/^EXPOSE_ADDR=.*/EXPOSE_ADDR=NOUVELLE_IP/' .env
rm -rf router-tls
COMPOSE_PROFILES=router ./install.sh
```

Puis, dans Zoraxy, mets la nouvelle cible `NOUVELLE_IP:8443`.

### L'IP publique de la box change

Mets à jour l'enregistrement `A` du DNS. Rien à changer sur le serveur ni
dans Dialogflow.

### Déplacer l'installation sur une autre machine

1. Sur l'ancienne : `./update.sh` (crée une sauvegarde fraîche), puis copie
   **`.env`** et le dernier fichier de **`backups/`** en lieu sûr.
   ⚠️ Sans le `.env` d'origine (clé `ECO_TO_ALEXA_SECRET_KEY`), les liaisons
   École Directe chiffrées et les réponses de sécurité mémorisées sont
   inutilisables.
2. Sur la nouvelle : §4.1, copie le `.env` sauvegardé à la place de
   `.env.example`, adapte `EXPOSE_ADDR`, lance `COMPOSE_PROFILES=router
   ./install.sh`, puis restaure la base (§10).
3. Dans Zoraxy, change la cible de la règle.

## 10. Sauvegarder et restaurer

### Sauvegarde

`./update.sh` en fait une à chaque mise à jour. Pour une sauvegarde à la
demande, sans arrêter le service :

```bash
cd /opt/ec-to-ggh
mkdir -p backups
docker compose exec -T web python -c "import sqlite3,sys,tempfile; s=sqlite3.connect('/data/ec_to_alexa.sqlite3'); t=tempfile.NamedTemporaryFile(); d=sqlite3.connect(t.name); s.backup(d); d.close(); sys.stdout.buffer.write(open(t.name,'rb').read())" > "backups/ec_to_alexa-$(date +%Y%m%d-%H%M%S).sqlite3"
```

Sauvegarde aussi **`.env`** (il contient la clé de chiffrement) ailleurs que
sur le serveur, de façon sécurisée. Les fichiers de `backups/` contiennent
des données personnelles : garde-les privés.

### Restauration

```bash
cd /opt/ec-to-ggh
docker compose stop web oauth
docker compose run --rm --no-deps --user root -v "$PWD/backups:/restore:ro" web sh -c '
  rm -f /data/ec_to_alexa.sqlite3-wal /data/ec_to_alexa.sqlite3-shm &&
  cp /restore/ec_to_alexa-AAAAMMJJ-HHMMSS.sqlite3 /data/ec_to_alexa.sqlite3 &&
  chown appuser:appuser /data/ec_to_alexa.sqlite3'
docker compose up -d
```

La restauration doit se faire avec le `.env` qui a servi à créer la
sauvegarde (même `ECO_TO_ALEXA_SECRET_KEY`).

## 11. Changer les secrets

| Secret | Comment le changer | Conséquence |
| --- | --- | --- |
| Clé Google d'un élève | Sur le site : « Créer une nouvelle clé » ou « Révoquer l'accès de Google ». | L'ancienne clé est refusée immédiatement (401). Mettre la nouvelle dans Dialogflow / l'app / les raccourcis. |
| `ECO_TO_ALEXA_SECRET_KEY` (clé de chiffrement) | Supprime la ligne, relance `./install.sh`. | **Toutes les liaisons École Directe deviennent illisibles** et les réponses de sécurité mémorisées sont perdues : chaque élève reconnecte École Directe. À ne faire qu'en cas de fuite. |
| `ALEXA_OAUTH_CLIENT_SECRET`, `ALEXA_APP_CLIENT_SECRET` | Seulement si Alexa est activé : voir le guide d'EC-to-Alexa. | — |

Ne colle jamais un secret ni une clé Google dans un ticket, un chat ou un
dépôt Git.

## 12. Référence du fichier `.env`

`install.sh` le remplit. Ne le commite jamais.

| Variable | Rôle |
| --- | --- |
| `DOMAIN` | Domaine public (certificat Caddy, URL affichées, certificat interne). |
| `COMPOSE_PROFILES` | `router` (derrière un proxy) ou `caddy` (HTTPS intégré). |
| `ECO_TO_ALEXA_SECRET_KEY` | Clé Fernet de chiffrement des liaisons École Directe (et clé HMAC des réponses QCM). |
| `ECO_TO_ALEXA_DB` | Chemin de la base dans le conteneur (`/data/ec_to_alexa.sqlite3`). |
| `ECO_TO_ALEXA_SECURE_COOKIES` | `1` en HTTPS (défaut). `0` seulement pour un test local en HTTP. |
| `ECO_TO_ALEXA_PUBLIC_URL` | URL publique du site : utilisée pour afficher les adresses Google sur le tableau de bord. |
| `ECO_TO_ALEXA_TIMEZONE` | Fuseau pour « aujourd'hui » et « demain » (`Europe/Paris`). |
| `EXPOSE_ADDR` | Adresse d'écoute des ports sur l'hôte (`127.0.0.1`, ou l'IP du serveur si le proxy est ailleurs). |
| `WEB_PORT`, `OAUTH_PORT`, `ROUTER_PORT`, `ROUTER_TLS_PORT` | Ports sur l'hôte (8000, 8001, 8080, 8443). |
| `ECO_TO_ALEXA_TRUSTED_PROXIES` | Proxys autorisés à transmettre l'IP réelle (réseau Docker par défaut). |
| `ALEXA_*` | Optionnel, seulement si Alexa est activé. Vide = serveur Google uniquement (l'étape Alexa du site est masquée). |

Les noms `ECO_TO_ALEXA_*` sont gardés pour rester compatibles avec
EC-to-Alexa (même code, même base).

## 13. Journaux et dépannage

```bash
cd /opt/ec-to-ggh
docker compose ps
docker compose logs --tail=50 oauth | grep ec-to-ggh      # requêtes Google acceptées/refusées
docker compose logs --tail=50 web router
```

Le service `oauth` écrit une ligne `[ec-to-ggh] …` pour chaque requête
Google (acceptée avec l'intent compris, ou refusée), sans clé ni donnée
scolaire.

| Symptôme | Cause probable et solution |
| --- | --- |
| `401 {"error": "invalid_key"}` | Clé Google absente, fausse, remplacée ou révoquée. Recrée-la sur le site. |
| `404` sur `/google/ask`, `/google/webhook` ou `/google/app` | Le proxy ne les envoie pas au service `oauth` : répertoire virtuel dans Zoraxy, ou ancien `Caddyfile`. Une seule règle d'hôte vers le routeur. |
| Dialogflow répond « Je regarde ça… » et **aucune** ligne `/google/webhook` dans les journaux | La requête n'arrive pas : webhook désactivé dans Dialogflow, mauvaise URL, certificat invalide, ou filtrage (captcha, pays, hébergeurs) sur le domaine. |
| Ligne `/google/webhook refusée : clé absente ou inconnue` | L'en-tête `Authorization: Bearer ecggh_…` manque ou est faux dans **Fulfillment → Webhook**. |
| Dialogflow : « Webhook call failed. Error: DEADLINE_EXCEEDED » | École Directe a mis plus de 5 s à répondre. Réessaie ; si c'est fréquent, vérifie la connexion du serveur. |
| Page Zoraxy 521 / 502 | Zoraxy ne joint pas le serveur : `EXPOSE_ADDR` resté à `127.0.0.1` alors que Zoraxy est ailleurs, mauvaise cible, ou « Require TLS » vers le port HTTP 8080 (utilise 8443). |
| « Trop de redirections » (308) | Le Caddy HTTPS intégré tourne derrière Zoraxy : relance `COMPOSE_PROFILES=router ./install.sh`. |
| Conflit sur le port 8000 | Zoraxy sur la même machine : `WEB_PORT=18000` dans `.env`, puis `./install.sh`. |
| Conteneurs en boucle : « Fernet key must be 32 url-safe base64-encoded bytes » | Clé tronquée dans `.env`. Si aucune liaison n'existe encore : supprime la ligne `ECO_TO_ALEXA_SECRET_KEY=` et relance `./install.sh`. |
| « École Directe pose une question de sécurité que je ne connais pas encore » | Normal la première fois pour chaque question : sur le site, bouton « Répondre à la question de sécurité ». La réponse est ensuite mémorisée (hachée) et remplie automatiquement. |
| « Je n'arrive pas à joindre École Directe » | École Directe indisponible ou trop lente, ou mot de passe École Directe changé : déconnecter puis reconnecter École Directe sur le site. |
| Le bouton « Créer ma clé Google » n'apparaît pas | École Directe n'est pas encore connecté (étape 2 du tableau de bord). |
