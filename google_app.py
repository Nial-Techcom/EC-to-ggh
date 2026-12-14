"""App vocale EC-to-ggh : une petite web app installable (PWA) pour Android et iPhone.

Depuis l'arrêt des « Conversational Actions » de Google (juin 2023), un agent
Dialogflow ne peut plus être appelé par « Ok Google, parler à … ». Cette app
prend le relais sur le téléphone :

* « Ok Google, ouvre EC to ggh » (ou l'icône sur l'écran d'accueil) lance l'app ;
* on touche le micro et on parle : la dictée du navigateur (fr-FR) transcrit,
  la phrase part vers ``/google/ask`` et la réponse est lue à voix haute ;
* tant que le serveur attend une autre question (``fin`` à ``false``), le micro
  se rouvre tout seul, comme une conversation Alexa.

La clé Google reste dans le téléphone (``localStorage``). Elle arrive par le
fragment ``#key=…`` du lien affiché sur le site, qui n'est jamais envoyé au
serveur ni écrit dans les journaux, puis elle est retirée de la barre d'adresse.

Tout est servi par ``oauth_server.py`` sous ``/google/app``, à la même origine
que ``/google/ask`` : aucun proxy à modifier (``/google/*`` va déjà au service
``oauth``).
"""

from __future__ import annotations

import json
import os

APP_PATH = "/google/app"


def app_name() -> str:
    """Nom de l'icône, celui qu'on dit après « Ok Google, ouvre … ».

    Un nom court et facile à prononcer marche mieux que « EC to ggh ».
    """
    return (os.getenv("ECO_TO_GGH_APP_NAME") or "Mon carnet").strip()[:30]

HTML = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#29483b">
<meta name="referrer" content="no-referrer">
<title>EC to ggh</title>
<link rel="manifest" href="/google/app/manifest.webmanifest">
<link rel="icon" href="/google/app/icon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/google/app/icon-192.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="EC to ggh">
<link rel="stylesheet" href="/google/app/app.css">
</head>
<body>
<main>
  <header>
    <p class="brand">EC to ggh</p>
    <h1>Pose ta question</h1>
  </header>

  <section id="setup" hidden>
    <p>Colle ici ta <strong>clé Google</strong> (elle commence par <code>ecggh_</code>).
    Tu la crées sur le site, étape « Google ». Elle reste dans ce téléphone.</p>
    <form id="setup-form">
      <input id="setup-key" autocomplete="off" autocapitalize="off" spellcheck="false"
             placeholder="ecggh_…" required>
      <button type="submit">Enregistrer</button>
    </form>
  </section>

  <section id="talk" hidden>
    <button id="mic" class="mic" type="button" aria-label="Parler">
      <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 15a3 3 0 0 0 3-3V6a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3Zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V22h2v-3.08A7 7 0 0 0 19 12h-2Z"/></svg>
    </button>
    <p id="state" class="state" role="status">Touche le micro et parle.</p>

    <div id="log" class="log" aria-live="polite"></div>

    <form id="text-form" class="text-form">
      <input id="text" placeholder="…ou écris ta question" autocomplete="off" enterkeyhint="send">
      <button type="submit">Envoyer</button>
    </form>

    <div class="chips">
      <button type="button" data-q="mon emploi du temps demain">Demain</button>
      <button type="button" data-q="mon prochain cours">Prochain cours</button>
      <button type="button" data-q="mes devoirs pour demain">Devoirs</button>
      <button type="button" data-q="mes notes">Notes</button>
      <button type="button" data-q="mes prochaines évaluations">Évaluations</button>
      <button type="button" data-q="mes messages">Messages</button>
    </div>

    <p class="foot">
      <label class="toggle"><input id="auto" type="checkbox"> Écouter dès l'ouverture et continuer la conversation</label><br>
      <button id="forget" class="link" type="button">Oublier la clé sur ce téléphone</button>
    </p>
  </section>
</main>
<script src="/google/app/app.js"></script>
</body>
</html>
"""

CSS = """
:root { --ink:#17221d; --muted:#5d6a62; --line:#d7dfd9; --paper:#f5f7f2; --green:#29483b; --accent:#d96b3b; --accent-dark:#a74420; }
* { box-sizing:border-box; }
html,body { margin:0; background:var(--paper); color:var(--ink); font:16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width:560px; margin:0 auto; padding:max(20px, env(safe-area-inset-top)) 20px 40px; }
header { padding:8px 0 16px; }
.brand { margin:0; color:var(--accent); font-weight:700; font-size:12px; letter-spacing:.14em; text-transform:uppercase; }
h1 { margin:4px 0 0; font:400 30px/1.1 Georgia, serif; }
input { width:100%; padding:12px; border:1px solid var(--line); border-radius:10px; font:inherit; background:#fff; }
button { padding:12px 16px; border:0; border-radius:10px; background:var(--green); color:#fff; font:600 15px system-ui, sans-serif; cursor:pointer; }
button:disabled { opacity:.6; }
#setup-form { display:grid; gap:10px; }
.mic { display:grid; place-items:center; width:132px; height:132px; margin:18px auto 8px; border-radius:50%; background:var(--accent); box-shadow:0 12px 34px rgba(167,68,32,.35); }
.mic svg { width:56px; height:56px; fill:#fff; }
.mic.listening { background:var(--accent-dark); animation:pulse 1.2s ease-in-out infinite; }
@keyframes pulse { 50% { box-shadow:0 0 0 18px rgba(217,107,59,.18); } }
.state { min-height:1.5em; margin:0 0 14px; text-align:center; color:var(--muted); }
.log { display:grid; gap:10px; margin-bottom:14px; }
.bubble { padding:12px 14px; border-radius:14px; white-space:pre-wrap; }
.me { justify-self:end; max-width:85%; background:#e3ebe5; }
.bot { background:#fff; border:1px solid var(--line); }
.bot.error { background:#fff0eb; color:#8e321c; border-color:#f1c7b8; }
.text-form { display:grid; grid-template-columns:1fr auto; gap:8px; }
.chips { display:flex; flex-wrap:wrap; gap:8px; margin-top:14px; }
.chips button { padding:8px 12px; background:#fff; color:var(--green); border:1px solid var(--line); font-weight:500; }
.foot { margin-top:28px; text-align:center; }
.toggle { display:inline-flex; gap:8px; align-items:center; color:var(--muted); font-size:14px; margin-bottom:8px; }
.toggle input { width:auto; }
.link { background:none; color:var(--muted); text-decoration:underline; font-weight:400; padding:4px; }
"""

JS = r"""
(() => {
  "use strict";
  const KEY = "ec-to-ggh-key";
  const $ = (id) => document.getElementById(id);
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const AUTO = "ec-to-ggh-auto";
  let busy = false;
  let listening = false;
  // Mode conversation : après chaque réponse, le micro se rouvre jusqu'à
  // « stop », « merci c'est tout » ou un silence.
  const auto = () => localStorage.getItem(AUTO) !== "0";

  // 1. Clé : fragment #key=… (jamais envoyé au serveur), puis localStorage.
  const hash = new URLSearchParams(location.hash.slice(1));
  if (hash.get("key")) {
    localStorage.setItem(KEY, hash.get("key").trim());
    history.replaceState(null, "", location.pathname + location.search);
  }
  const key = () => localStorage.getItem(KEY) || "";

  function show() {
    $("setup").hidden = !!key();
    $("talk").hidden = !key();
  }

  function bubble(text, cls) {
    const div = document.createElement("div");
    div.className = "bubble " + cls;
    div.textContent = text;
    $("log").appendChild(div);
    div.scrollIntoView({ behavior: "smooth", block: "end" });
  }

  function setState(text) { $("state").textContent = text; }

  // 2. Synthèse vocale française. Renvoie false si le navigateur a refusé de
  // parler (lecture sans geste de l'utilisateur bloquée) : on propose alors
  // de toucher l'écran pour entendre la réponse.
  function speak(text) {
    return new Promise((resolve) => {
      if (!("speechSynthesis" in window)) return resolve(false);
      speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = "fr-FR";
      const fr = speechSynthesis.getVoices().find((v) => v.lang && v.lang.startsWith("fr"));
      if (fr) u.voice = fr;
      let started = false;
      u.onstart = () => { started = true; };
      u.onend = () => resolve(true);
      u.onerror = (e) => resolve(e.error === "interrupted" || e.error === "canceled");
      speechSynthesis.speak(u);
      setTimeout(() => { if (!started && !speechSynthesis.speaking) { speechSynthesis.cancel(); resolve(false); } }, 2500);
    });
  }

  function speakAfterTap(text, then) {
    setState("Touche l'écran pour entendre la réponse.");
    const once = async () => {
      document.removeEventListener("click", once, true);
      setState("");
      await speak(text);
      then();
    };
    document.addEventListener("click", once, true);
  }

  // 3. Question au serveur.
  async function ask(question) {
    if (busy || !question.trim()) return;
    busy = true;
    bubble(question, "me");
    setState("Je regarde École Directe…");
    try {
      const res = await fetch("/google/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Authorization": "Bearer " + key() },
        body: JSON.stringify({ q: question }),
        cache: "no-store",
      });
      if (res.status === 401) {
        bubble("Cette clé n'est plus valable. Crée une nouvelle clé sur le site et rouvre le lien.", "bot error");
        localStorage.removeItem(KEY);
        show();
        return;
      }
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      bubble(data.text, "bot");
      setState("");
      const next = () => {
        const more = data.intent !== "StopIntent" && Recognition && (data.fin === false || auto());
        if (more) listen(true);
        else setState("Touche le micro pour une autre question.");
      };
      if (await speak(data.text)) next();
      else speakAfterTap(data.text, next);
    } catch (err) {
      bubble("Le serveur ne répond pas. Vérifie ta connexion puis réessaie.", "bot error");
      setState("");
    } finally {
      busy = false;
    }
  }

  // 4. Dictée (Chrome Android, Safari iOS 14.5+, Edge).
  // followUp : micro rouvert après une réponse ; un silence termine alors la
  // conversation sans message d'erreur.
  function listen(followUp = false) {
    if (!Recognition) {
      setState("La dictée n'est pas disponible dans ce navigateur : écris ta question.");
      $("text").focus();
      return;
    }
    if (listening) return;
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    const rec = new Recognition();
    rec.lang = "fr-FR";
    rec.interimResults = true;
    rec.maxAlternatives = 1;
    let finalText = "";
    rec.onstart = () => { listening = true; $("mic").classList.add("listening"); setState("Je t'écoute…"); };
    rec.onresult = (e) => {
      const parts = Array.from(e.results).map((r) => r[0].transcript);
      finalText = parts.join(" ");
      setState("« " + finalText + " »");
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed" || e.error === "service-not-allowed")
        setState(followUp || document.visibilityState !== "visible"
          ? "Touche le micro pour parler."
          : "Autorise le micro pour ce site (cadenas de la barre d'adresse).");
      else if (e.error === "no-speech" || e.error === "aborted")
        setState(followUp ? "À bientôt ! Touche le micro pour reparler." : "Je n'ai rien entendu. Touche le micro pour réessayer.");
      else setState("Dictée interrompue (" + e.error + ").");
    };
    rec.onend = () => {
      listening = false;
      $("mic").classList.remove("listening");
      if (finalText.trim()) ask(finalText.trim());
    };
    try { rec.start(); } catch (_) { /* déjà démarrée */ }
  }

  // 5. Branchements.
  $("setup-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const value = $("setup-key").value.trim();
    if (!value) return;
    localStorage.setItem(KEY, value);
    $("setup-key").value = "";
    show();
  });
  $("mic").addEventListener("click", () => listen(false));
  $("auto").checked = auto();
  $("auto").addEventListener("change", () => localStorage.setItem(AUTO, $("auto").checked ? "1" : "0"));
  $("text-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const q = $("text").value;
    $("text").value = "";
    ask(q);
  });
  document.querySelectorAll("[data-q]").forEach((b) => b.addEventListener("click", () => ask(b.dataset.q)));
  $("forget").addEventListener("click", () => { localStorage.removeItem(KEY); show(); });
  if ("speechSynthesis" in window) speechSynthesis.getVoices();

  show();

  // Raccourcis de l'icône (appui long) : /google/app?q=… pose la question tout de suite.
  const q = new URLSearchParams(location.search).get("q");
  if (q && key()) {
    history.replaceState(null, "", location.pathname);
    ask(q);
  } else if (key() && auto()) {
    // « Ok Google, ouvre Mon carnet » : on écoute tout de suite.
    setTimeout(() => listen(false), 300);
  }
  // L'app était déjà ouverte en arrière-plan : « ouvre Mon carnet » la ramène
  // au premier plan, on rouvre alors le micro.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && key() && auto() && !busy && !listening) listen(false);
  });

  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/google/app/sw.js", { scope: "/google/app" }).catch(() => {});
})();
"""

# Le service worker ne met en cache que la coquille de l'app : jamais les
# réponses de /google/ask (données scolaires).
SW = """
const CACHE = "ec-to-ggh-app-v2";
const SHELL = ["/google/app", "/google/app/app.css", "/google/app/app.js", "/google/app/icon.svg"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL))); self.skipWaiting(); });
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))));
  self.clients.claim();
});
self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== location.origin || !SHELL.includes(url.pathname)) return;
  e.respondWith(fetch(e.request).then((res) => {
    const copy = res.clone();
    caches.open(CACHE).then((c) => c.put(url.pathname, copy));
    return res;
  }).catch(() => caches.match(url.pathname)));
});
"""

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
<rect width="512" height="512" rx="0" fill="#29483b"/>
<circle cx="256" cy="256" r="150" fill="#d96b3b"/>
<path fill="#fff" d="M256 300a44 44 0 0 0 44-44v-88a44 44 0 0 0-88 0v88a44 44 0 0 0 44 44Zm74-44a74 74 0 0 1-148 0h-28a102 102 0 0 0 88 101v35h28v-35a102 102 0 0 0 88-101h-28Z"/>
</svg>
"""


def manifest(name: str | None = None) -> dict[str, object]:
    name = name or app_name()
    shortcuts = [
        ("Mes devoirs pour demain", "mes devoirs pour demain"),
        ("Mon emploi du temps demain", "mon emploi du temps demain"),
        ("Mon prochain cours", "mon prochain cours"),
        ("Mes notes", "mes notes"),
    ]
    return {
        "name": name,
        "short_name": name,
        "description": "Tes devoirs, ton emploi du temps et tes notes École Directe, à la voix.",
        "lang": "fr-FR",
        "id": APP_PATH,
        "start_url": APP_PATH,
        "scope": APP_PATH,
        "display": "standalone",
        "background_color": "#f5f7f2",
        "theme_color": "#29483b",
        "icons": [
            {"src": f"{APP_PATH}/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any maskable"},
            {"src": f"{APP_PATH}/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": f"{APP_PATH}/icon-512.png", "sizes": "512x512", "type": "image/png"},
        ],
        "shortcuts": [
            {"name": label, "url": f"{APP_PATH}?q={q.replace(' ', '+')}"} for label, q in shortcuts
        ],
    }


def _png(size: int) -> bytes:
    """Icône PNG unie (fond vert, disque orange) générée sans dépendance."""
    import struct
    import zlib

    green, orange, white = (0x29, 0x48, 0x3B), (0xD9, 0x6B, 0x3B), (0xFF, 0xFF, 0xFF)
    c = size / 2
    r_disc, r_dot = size * 0.30, size * 0.09
    rows = []
    for y in range(size):
        row = bytearray([0])
        for x in range(size):
            d2 = (x - c + 0.5) ** 2 + (y - c + 0.5) ** 2
            row += bytes(white if d2 <= r_dot ** 2 else orange if d2 <= r_disc ** 2 else green)
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def _esc(text: str) -> str:
    import html

    return html.escape(text, quote=True)


_PNG_CACHE: dict[int, bytes] = {}


def png(size: int) -> bytes:
    if size not in _PNG_CACHE:
        _PNG_CACHE[size] = _png(size)
    return _PNG_CACHE[size]


def asset(path: str) -> tuple[str, bytes] | None:
    """(type MIME, contenu) pour un chemin de l'app, ou None."""
    if path in {APP_PATH, APP_PATH + "/"}:
        html = HTML.replace("<title>EC to ggh</title>", f"<title>{_esc(app_name())}</title>").replace(
            'content="EC to ggh"', f'content="{_esc(app_name())}"'
        )
        return "text/html", html.encode("utf-8")
    files = {
        f"{APP_PATH}/app.css": ("text/css", CSS),
        f"{APP_PATH}/app.js": ("application/javascript", JS),
        f"{APP_PATH}/sw.js": ("application/javascript", SW),
        f"{APP_PATH}/icon.svg": ("image/svg+xml", ICON_SVG),
    }
    if path in files:
        mime, text = files[path]
        return mime, text.encode("utf-8")
    if path == f"{APP_PATH}/manifest.webmanifest":
        return "application/manifest+json", json.dumps(manifest(), ensure_ascii=False).encode("utf-8")
    if path == f"{APP_PATH}/icon-192.png":
        return "image/png", png(192)
    if path == f"{APP_PATH}/icon-512.png":
        return "image/png", png(512)
    return None


# CSP de l'app : scripts et styles servis par le serveur, appels à /google/ask
# seulement, micro autorisé pour cette origine.
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)
