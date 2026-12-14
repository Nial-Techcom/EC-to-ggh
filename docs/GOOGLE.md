# Brancher EC-to-ggh sur Google

À faire **après** l'installation du serveur (`./install.sh`) et une fois sur le
site : compte créé, École Directe connecté, **clé Google créée**
(étape 3 du tableau de bord). La clé ressemble à `ecggh_…`. Elle n'est
affichée qu'une fois : si tu l'as perdue, clique sur « Créer une nouvelle clé ».

Dans les exemples ci-dessous, remplace `https://ecole.mondomaine.fr` par
l'adresse de ton serveur et `ecggh_XXXX` par ta clé.

## Ce qui marche aujourd'hui chez Google (décembre 2026)

| Où | Comment | Marche ? |
| --- | --- | --- |
| **Téléphone Android** (Assistant ou Gemini) | « Ok Google, ouvre Mon carnet » → l'app vocale EC-to-ggh s'ouvre, on touche le micro et on parle (§1). | Oui |
| **iPhone** | Icône sur l'écran d'accueil, ou « Dis Siri, … » avec un Raccourci (§4). | Oui |
| **Enceinte Google Home / Nest**, téléphone | « Ok Google, active mes devoirs » : scène maison connectée, réponse en notification ntfy (§5). | Oui, en mode test |
| « Ok Google, **parler à** EC to ggh » | Les *Conversational Actions* (Actions on Google, agent Dialogflow relié à l'Assistant) sont **arrêtées depuis le 13 juin 2023**. | Non |

L'agent Dialogflow (§2) fonctionne encore, mais seulement dans ses propres
intégrations (page Web Demo, Dialogflow Messenger, Telegram…), plus dans
l'Assistant.

## 0. Vérifier que le serveur répond

```bash
curl "https://ecole.mondomaine.fr/google/ask?format=text&q=aide&key=ecggh_XXXX"
```

Tu dois lire « Tu peux me demander : … ». Une erreur `401` veut dire que la
clé est fausse ou révoquée. Une erreur `404` veut dire que le reverse proxy
n'envoie pas `/google/ask`, `/google/webhook` et `/google/app` vers le service `oauth` : utilise les `Caddyfile`
du dépôt, ou ajoute la règle dans Zoraxy/Nginx.

## 1. App vocale sur le téléphone (recommandé)

Le serveur sert une petite application web installable à l'adresse
`https://ecole.mondomaine.fr/google/app`. Elle :

- écoute ta question (dictée du téléphone, en français) ;
- l'envoie à `/google/ask` avec ta clé ;
- lit la réponse à voix haute ;
- rouvre le micro tout seul quand le serveur attend une autre question
  (accueil, aide, phrase pas comprise), comme une conversation Alexa.

### Installer

1. Sur le site (ouvert **sur le téléphone**), étape « Google », clique sur
   **Créer ma clé Google**, puis sur **Ouvrir l'app vocale avec ma clé**.
   La clé est passée après le `#` du lien : elle n'est jamais envoyée au
   serveur ni écrite dans les journaux, et elle est retirée de la barre
   d'adresse. Elle reste dans le téléphone.
   (Autre possibilité : ouvrir `/google/app` et coller la clé.)
2. **Android (Chrome)** : menu ⋮ › **Ajouter à l'écran d'accueil** ›
   **Installer**. **iPhone (Safari)** : bouton Partager › **Sur l'écran
   d'accueil**.
3. Autorise le micro la première fois.

### Utiliser

- « **Ok Google, ouvre Mon carnet** » (Assistant ou Gemini sur Android), ou
  l'icône. Touche le micro : « mes devoirs pour demain ».
- **Appui long sur l'icône** (Android) : raccourcis directs « Mes devoirs pour
  demain », « Mon emploi du temps demain », « Mon prochain cours », « Mes notes ».
  Ils posent la question dès l'ouverture.
- Pas de micro ? Écris la question, ou touche une des suggestions.

Le nom de l'icône (« Mon carnet ») se change dans `.env` avec
`ECO_TO_GGH_APP_NAME`, puis `docker compose up -d`. Choisis un nom court et
facile à prononcer : c'est celui que tu dis après « Ok Google, ouvre ». Si
l'app était déjà installée, réinstalle-la pour prendre le nouveau nom.

**Conversation :** « Ok Google, ouvre Mon carnet » ouvre l'app et **le micro
s'ouvre tout seul** : pose ta question, l'app répond à voix haute puis écoute
la suivante. « Merci », « c'est tout », « stop » ou quelques secondes de silence
terminent la conversation. (Case « Écouter dès l'ouverture » en bas de l'app
pour couper ce mode.) Si le téléphone bloque la voix ou le micro sans geste de
ta part, l'app affiche « Touche l'écran pour entendre la réponse » ou « Touche
le micro pour parler ». La dictée a besoin d'HTTPS (sauf `http://127.0.0.1`).

## 2. Agent Dialogflow (Web Demo, Messenger, Telegram)

L'agent répond comme la skill Alexa (accueil, puis questions sans refermer la
conversation), mais **plus dans l'Assistant Google** : Google a coupé ce lien
en juin 2023. Il reste utile pour une page web avec micro, un chat, ou
Telegram.

1. Génère l'agent, avec ta clé, sur le serveur ou sur ton PC :

   ```bash
   python build_dialogflow_agent.py --url https://ecole.mondomaine.fr --key ecggh_XXXX
   ```

   Le fichier `dialogflow-agent/EC-to-ggh.zip` est créé. Il contient ta clé :
   ne le partage pas et ne le commite pas (le dossier est dans `.gitignore`).
2. Va sur <https://dialogflow.cloud.google.com>, connecte-toi avec ton compte
   Google, puis **Create agent** : nom `EC-to-ggh`, langue **French – fr**,
   fuseau **Europe/Paris**.
3. Engrenage ⚙ à côté du nom de l'agent › **Export and Import** ›
   **RESTORE FROM ZIP**, choisis `EC-to-ggh.zip`, tape `RESTORE`.
4. **Fulfillment** : le webhook doit être **Enabled**, avec l'URL
   `https://ecole.mondomaine.fr/google/webhook` et l'en-tête
   `Authorization` = `Bearer ecggh_XXXX`. Clique sur **Save**.
5. Teste à droite, dans « Try it now » : `bonjour`, puis `mes devoirs pour demain`.

Pour parler à l'agent :

- **Integrations › Web Demo** : une page web avec micro (Chrome), à mettre en
  favori sur le téléphone ;
- **Integrations › Telegram / Messenger / téléphonie** : selon tes besoins.

Les intents de l'agent viennent du même modèle vocal que la skill Alexa
(`skill-package/interactionModels/custom/fr-FR.json`). Si une phrase n'est pas
reconnue par Dialogflow, l'intent de repli l'envoie quand même au serveur, qui
essaie de la comprendre seul.

### Dialogflow CX

Le même webhook accepte aussi le format CX. Dans ton agent CX, crée un
webhook vers `https://ecole.mondomaine.fr/google/webhook` avec l'en-tête
`Authorization: Bearer ecggh_XXXX`, puis dans chaque route appelle le webhook
avec l'un de ces **tags** : `accueil`, `emploi_du_temps`, `demain`,
`prochain_cours`, `devoirs`, `evaluations`, `notes`, `absences`, `messages`,
`aide`, `stop`. Un paramètre de session `jour` (`@sys.date`) est pris en
compte. Sans tag, le serveur comprend la phrase de l'utilisateur.

## 3. Ton app Android à toi (Kotlin)

L'app vocale du §1 suffit dans la plupart des cas. Si tu veux une vraie app
Android (Play Store, widget…), elle fait la même chose : elle envoie la phrase,
le serveur répond. Les **Google Home APIs** servent seulement à piloter des
appareils de la maison : elles ne permettent pas d'ajouter une commande vocale.

```
POST https://ecole.mondomaine.fr/google/ask
Authorization: Bearer ecggh_XXXX
Content-Type: application/json

{"q": "mes devoirs pour jeudi"}
```

Réponse :

```json
{"question": "mes devoirs pour jeudi", "intent": "GetHomeworkIntent",
 "text": "Pour jeudi, tu as 2 devoirs. …", "fin": true}
```

`fin` vaut `false` quand l'assistant attend une autre question (accueil, aide,
phrase non comprise).

Exemple en Kotlin (reconnaissance vocale → serveur → synthèse vocale) :

```kotlin
// 1. Lancer la dictée Android
val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
    .putExtra(RecognizerIntent.EXTRA_LANGUAGE, "fr-FR")
dictation.launch(intent)

// 2. Envoyer la phrase reconnue à EC-to-ggh (hors du thread principal)
suspend fun ask(question: String): String = withContext(Dispatchers.IO) {
    val url = URL("https://ecole.mondomaine.fr/google/ask")
    (url.openConnection() as HttpURLConnection).run {
        requestMethod = "POST"
        doOutput = true
        setRequestProperty("Authorization", "Bearer " + BuildConfig.EC_GGH_KEY)
        setRequestProperty("Content-Type", "application/json")
        outputStream.write(JSONObject().put("q", question).toString().toByteArray())
        JSONObject(inputStream.bufferedReader().readText()).getString("text")
    }
}

// 3. Lire la réponse
tts.speak(ask(question), TextToSpeech.QUEUE_FLUSH, null, "ec-to-ggh")
```

Garde la clé hors du code source (par exemple dans `local.properties`, puis
`BuildConfig`).

## 4. Raccourcis : une question, une réponse

`GET /google/ask?format=text&q=<question>&key=<clé>` renvoie seulement le texte.

- **Navigateur / favori** :
  `https://ecole.mondomaine.fr/google/ask?format=text&q=mon+emploi+du+temps+demain&key=ecggh_XXXX`
- **Android (Tasker, HTTP Shortcuts…)** : requête GET vers cette URL, puis
  action « Dire » ou notification avec le résultat. HTTP Shortcuts peut ensuite
  être lancé par « Ok Google, ouvre <nom du raccourci> ».
- **iPhone (Raccourcis)** : « Obtenir le contenu de l'URL » puis « Énoncer le texte ».

Une URL qui contient la clé donne accès à tes données : ne la partage pas. Si
elle a fuité, clique sur « Créer une nouvelle clé » sur le site.

## 5. Google Home « maison connectée » : « Ok Google, active mes devoirs »

Une enceinte Google ne peut plus appeler un service tiers par la voix, et
Gemini n'ouvre pas encore d'extension aux développeurs. Par contre, les
**intégrations maison connectée (cloud-to-cloud)** marchent toujours, y compris
**en mode test, sans publication**, pour ton compte Google. EC-to-ggh s'y
déclare comme un ensemble de **scènes** :

- « Ok Google, active mes devoirs »
- « Ok Google, active mon emploi du temps demain »
- « Ok Google, active mon emploi du temps »
- « Ok Google, active mon prochain cours »
- « Ok Google, active mes notes » / « mes évaluations » / « mes messages » / « mes absences »

Ça marche sur le téléphone (Assistant ou Gemini), sur une enceinte ou un écran
Nest. **Google répond seulement « D'accord »** : la vraie réponse arrive quelques
secondes plus tard **en notification** dans l'app gratuite **ntfy**. Sur
Android, « Ok Google, lis mes notifications » peut ensuite la lire à voix haute.

Limites : une phrase fixe par question (pas de « pour lundi »), et les
notifications passent par le serveur ntfy (par défaut `ntfy.sh`, public mais
avec un nom de canal aléatoire et secret ; tu peux héberger ton propre ntfy et
le mettre dans `NTFY_SERVER`).

**Il faut une adresse HTTPS fixe** (ton vrai serveur) : Google enregistre les
adresses ci-dessous. Avec un tunnel temporaire dont l'adresse change, il faut
les recopier à chaque changement.

### 5.1 Créer le projet (console Google Home Developer)

1. <https://console.home.google.com> › **Create project** (nom : `Mon carnet`).
   Note l'**ID du projet** (ex. `mon-carnet-1a2b3`).
2. **Add cloud-to-cloud integration** › **Setup & configuration** :
   - **Integration name** : `Mon carnet` ;
   - **Device type** : **Scene** ;
   - **App icon** : `docs/assets/icone-google-home-144.png`, renommée
     `<ID du projet>.png`.

### 5.2 Régler le serveur

Dans `.env` (puis `docker compose up -d`) :

```bash
GOOGLE_HOME_PROJECT_ID=mon-carnet-1a2b3
GOOGLE_HOME_CLIENT_ID=ec-to-ggh-$(python3 -c "import secrets; print(secrets.token_urlsafe(18))")
GOOGLE_HOME_CLIENT_SECRET=$(python3 -c "import secrets; print(secrets.token_urlsafe(32))")
```

(Remplace les `$(…)` par leur résultat.) `docker compose logs oauth` doit
afficher `Google Home : /google/home/* actif`.

### 5.3 Remplir la console

Toujours dans **Setup & configuration** :

| Champ | Valeur |
| --- | --- |
| OAuth Client ID | `GOOGLE_HOME_CLIENT_ID` de `.env` |
| Client secret | `GOOGLE_HOME_CLIENT_SECRET` de `.env` |
| Authorization URL | `https://ecole.mondomaine.fr/google/home/authorize` |
| Token URL | `https://ecole.mondomaine.fr/google/home/token` |
| Cloud fulfillment URL | `https://ecole.mondomaine.fr/google/home/fulfillment` |
| Scopes | rien |
| Local fulfillment, Report state | non |

Enregistre (**Save**). L'intégration reste en **brouillon/test** : pas besoin de
la publier pour l'utiliser avec le compte Google de la console (ajoute tes
potes comme membres du projet pour qu'ils la voient aussi).

### 5.4 Relier ton compte et recevoir les réponses

1. Sur le site, étape **Google Home** : installe **ntfy** sur le téléphone,
   **+**, et abonne-toi au canal affiché (`ecggh-…`). Touche **Envoyer une
   notification de test** : elle doit arriver.
2. App **Google Home** › **+** › **Appareil** › **Fonctionne avec Google Home** ›
   cherche **[test] Mon carnet** › connecte-toi avec ton compte EC-to-ggh.
3. Les scènes apparaissent. Dis « **Ok Google, active mes devoirs** ».

Si Google dit « D'accord » mais rien n'arrive : regarde `docker compose logs
oauth` (`scène devoirs envoyée en notification`, ou l'erreur), et vérifie
l'abonnement ntfy. Pour arrêter : bouton **Délier Google Home** sur le site,
et suppression de « Mon carnet » dans l'app Google Home.

## 6. Tester en conditions réelles, sans le vrai serveur

Pour essayer sur un vrai téléphone depuis un PC (§1, et §5 avec
`GOOGLE_HOME_PROJECT_ID=<id du projet>` devant la commande : le script affiche
alors les valeurs à recopier dans la console), avec une adresse HTTPS
temporaire (la dictée et l'installation exigent HTTPS) :

```bash
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cloudflared tunnel --url http://127.0.0.1:8080     # note l'adresse https://xxxx.trycloudflare.com
ECO_TO_ALEXA_PUBLIC_URL=https://xxxx.trycloudflare.com .venv/bin/python dev_server.py
```

(Windows : `.venv\Scripts\python dev_server.py`, et
`set ECO_TO_ALEXA_PUBLIC_URL=…` avant.) `cloudflared` est l'outil officiel de
Cloudflare ; le « quick tunnel » ne demande pas de compte. L'adresse change à
chaque lancement : il faudra recréer la clé (pour avoir le bon lien) et
réinstaller l'app.

Si `cloudflared` reste sur `Failed to dial … QUIC` ou « HTTP/2 connection is
blocked » (erreur 1033 dans le navigateur), le réseau bloque le port 7844
(réseau d'école, certains Wi-Fi). Plan B sans rien installer, par SSH :

```bash
ssh -R 80:127.0.0.1:8080 nokey@localhost.run      # note l'adresse https://xxxx.lhr.life
```

puis lance `dev_server.py` avec cette adresse dans `ECO_TO_ALEXA_PUBLIC_URL`.
L'offre gratuite est lente et l'adresse change de temps en temps.

Sur le téléphone, ouvre l'adresse `https://xxxx.trycloudflare.com` :

1. crée un compte, connecte École Directe (étape 2), réponds au QCM si besoin ;
2. étape 3 : **Créer ma clé Google** › **Ouvrir l'app vocale avec ma clé** ;
3. installe l'app (§1), ferme Chrome ;
4. « Ok Google, ouvre Mon carnet » › micro › « mes devoirs pour demain ».

À vérifier :

| Test | Attendu |
| --- | --- |
| « mon emploi du temps demain » | Les cours de demain, lus à voix haute. |
| « aide » | La liste des questions, puis le micro se rouvre tout seul. |
| « mes devoirs pour lundi » | Les devoirs du bon lundi. |
| Appui long sur l'icône › « Mes notes » | Réponse sans toucher le micro. |
| « Créer une nouvelle clé » sur le site, puis une question dans l'app | « Cette clé n'est plus valable » ; l'app redemande une clé. |
| Mode avion | « Le serveur ne répond pas » (pas de plantage). |

`dev_server.py` garde la base de test dans `dev-data/` (ignoré par Git) :
supprime ce dossier pour repartir de zéro. Coupe le tunnel (Ctrl+C) dès la fin
du test : tant qu'il tourne, ton site de test est accessible depuis Internet.

## Dépannage

| Symptôme | Cause probable |
| --- | --- |
| `401 invalid_key` | Clé fausse, révoquée ou remplacée. Recrée-la sur le site. |
| `404` sur `/google/ask`, `/google/webhook` ou `/google/app` | Le proxy ne les envoie pas au service `oauth`. |
| `{"error": "not_found"}` en cliquant sur « Créer ma clé Google » | Le proxy envoie `/google/key` au service `oauth` : il doit aller au site (`web`). Reprends les `Caddyfile` du dépôt. |
| L'app ne propose pas « Installer » | Page ouverte en `http://` (il faut HTTPS), ou navigateur autre que Chrome/Safari. |
| « Autorise le micro pour ce site » | Cadenas de la barre d'adresse › Autorisations › Micro. Sur l'app installée : Paramètres Android › Applis › Mon carnet › Autorisations. |
| L'app parle mais ne rouvre pas le micro | Normal après une réponse complète : touche le micro pour la question suivante. |
| « Ton compte École Directe n'est pas connecté » | Étape 2 du site à refaire. |
| « question de sécurité que je ne connais pas » | Réponds-y une fois sur le site (bouton dédié). |
| Dialogflow répond « Je regarde ça… » | Le webhook n'est pas activé, ou n'a pas répondu en 5 s. Voir `docker compose logs oauth`. |

Chaque requête Google apparaît dans `docker compose logs oauth` sous la forme
`[ec-to-ggh] /google/webhook acceptée : GetHomeworkIntent`, sans clé ni donnée
scolaire.
