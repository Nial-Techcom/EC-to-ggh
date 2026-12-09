# Brancher EC-to-ggh sur Google

À faire **après** l'installation du serveur (`./install.sh`) et une fois sur le
site : compte créé, École Directe connecté, **clé Google créée**
(étape 3 du tableau de bord). La clé ressemble à `ecggh_…`. Elle n'est
affichée qu'une fois : si tu l'as perdue, clique sur « Créer une nouvelle clé ».

Dans les exemples ci-dessous, remplace `https://ecole.mondomaine.fr` par
l'adresse de ton serveur et `ecggh_XXXX` par ta clé.

## 0. Vérifier que le serveur répond

```bash
curl "https://ecole.mondomaine.fr/google/ask?format=text&q=aide&key=ecggh_XXXX"
```

Tu dois lire « Tu peux me demander : … ». Une erreur `401` veut dire que la
clé est fausse ou révoquée. Une erreur `404` veut dire que le reverse proxy
n'envoie pas `/google/*` vers le service `oauth` : utilise les `Caddyfile`
du dépôt, ou ajoute la règle dans Zoraxy/Nginx.

## 1. Agent Dialogflow : la conversation comme sur Alexa

C'est la porte d'entrée qui ressemble le plus à la skill : on ouvre l'agent,
il dit bonjour, puis il répond à chaque question sans refermer la conversation.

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

## 2. App Google Home / app Android perso

Les **Google Home APIs** servent à piloter des appareils de la maison : elles ne
permettent pas d'ajouter une commande vocale à l'assistant. En revanche, ton
app (celle que tu as créée dans la console Google Home Developer) peut
interroger EC-to-ggh et lire la réponse à voix haute. C'est le même principe
que la conversation Alexa : l'app envoie la phrase, le serveur répond.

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

## 3. Raccourcis : une question, une réponse

`GET /google/ask?format=text&q=<question>&key=<clé>` renvoie seulement le texte.

- **Navigateur / favori** :
  `https://ecole.mondomaine.fr/google/ask?format=text&q=mon+emploi+du+temps+demain&key=ecggh_XXXX`
- **Android (Tasker, HTTP Shortcuts…)** : requête GET vers cette URL, puis
  action « Dire » ou notification avec le résultat. HTTP Shortcuts peut ensuite
  être lancé par « Ok Google, ouvre <nom du raccourci> ».
- **iPhone (Raccourcis)** : « Obtenir le contenu de l'URL » puis « Énoncer le texte ».

Une URL qui contient la clé donne accès à tes données : ne la partage pas. Si
elle a fuité, clique sur « Créer une nouvelle clé » sur le site.

## Dépannage

| Symptôme | Cause probable |
| --- | --- |
| `401 invalid_key` | Clé fausse, révoquée ou remplacée. Recrée-la sur le site. |
| `404` sur `/google/...` | Le proxy n'envoie pas `/google/*` au service `oauth`. |
| « Ton compte École Directe n'est pas connecté » | Étape 2 du site à refaire. |
| « question de sécurité que je ne connais pas » | Réponds-y une fois sur le site (bouton dédié). |
| Dialogflow répond « Je regarde ça… » | Le webhook n'est pas activé, ou n'a pas répondu en 5 s. Voir `docker compose logs oauth`. |

Chaque requête Google apparaît dans `docker compose logs oauth` sous la forme
`[ec-to-ggh] /google/webhook acceptée : GetHomeworkIntent`, sans clé ni donnée
scolaire.
