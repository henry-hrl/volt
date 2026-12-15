"""Die Admin-Seite (/admin) im Browser – Logik und Schutz stehen in server/admin.py.

Eine einzige HTML-Datei ohne fremde Bibliotheken, in den Farben des Spiels:
  * Anmelden mit dem Admin-Passwort (bleibt nur in diesem Browser-Tab gespeichert)
  * SPIELER: alle Konten mit Suche – Kronen setzen, Krone geben/nehmen, Spind bearbeiten,
    sperren/entsperren, löschen
  * LIVE: wer gerade verbunden ist (rauswerfen) und alle Partys/Turniere (schließen);
    aktualisiert sich alle 3 Sekunden von selbst
Alle Texte vom Server werden als Text eingesetzt (textContent), nie als HTML.
"""

from __future__ import annotations

from server.website import COLORS
from shared import config

PAGE = r"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Admin – __TITLE__</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<style>
  :root { __CSS_COLORS__ }
  * { box-sizing: border-box; }
  body { margin: 0; min-height: 100vh; background: var(--night); color: var(--white);
         font: 15px/1.45 ui-monospace, "Cascadia Mono", Consolas, monospace; }
  header { display: flex; align-items: center; gap: 16px; padding: 14px 22px; background: var(--black);
           border-bottom: 3px solid var(--purple); flex-wrap: wrap; }
  h1 { margin: 0; font-size: 22px; color: var(--yellow); letter-spacing: 2px; }
  header .spacer { flex: 1; }
  main { max-width: 1180px; margin: 0 auto; padding: 20px; }
  .panel { background: var(--black); border: 2px solid var(--purple); padding: 16px; margin-bottom: 18px; }
  h2 { margin: 0 0 12px; font-size: 16px; color: var(--yellow); letter-spacing: 1px; }
  button, input, select { font: inherit; color: var(--white); background: var(--night);
           border: 2px solid var(--slate); padding: 4px 10px; }
  button { cursor: pointer; }
  button:hover, button:focus-visible { border-color: var(--yellow); color: var(--yellow); outline: none; }
  button.danger:hover { border-color: var(--red); color: var(--red); }
  button.tab { border-width: 0 0 3px; background: none; padding: 6px 4px; color: var(--grey); }
  button.tab.active { color: var(--yellow); border-color: var(--yellow); }
  input:focus, select:focus { border-color: var(--yellow); outline: none; }
  input[type=number] { width: 86px; }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: left; color: var(--grey); font-weight: normal; border-bottom: 2px solid var(--slate);
       padding: 6px 8px; white-space: nowrap; }
  td { padding: 6px 8px; border-bottom: 1px solid var(--night); vertical-align: middle; }
  tr:hover td { background: #ffffff08; }
  .muted { color: var(--grey); }
  .tag { display: inline-block; padding: 0 6px; margin-right: 4px; border: 1px solid currentColor; font-size: 12px; }
  .on { color: var(--green); } .off { color: var(--slate); } .bad { color: var(--red); } .gold { color: var(--yellow); }
  .row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
  .actions { display: flex; gap: 6px; flex-wrap: wrap; }
  #login { max-width: 380px; margin: 12vh auto 0; }
  #login input { width: 100%; margin: 6px 0 12px; }
  #message { position: fixed; right: 18px; bottom: 18px; padding: 10px 14px; background: var(--black);
             border: 2px solid var(--green); display: none; max-width: 420px; }
  #message.error { border-color: var(--red); color: var(--red); }
  .count { color: var(--grey); font-size: 13px; margin-left: 8px; }
  dialog { background: var(--black); color: var(--white); border: 2px solid var(--yellow); padding: 18px; max-width: 460px; }
  dialog::backdrop { background: #000a; }
  .items { display: grid; grid-template-columns: 1fr auto; gap: 6px 14px; margin: 12px 0; }
  .scroll { overflow-x: auto; }
  #players table { min-width: 940px; }
  td .row, .actions { flex-wrap: nowrap; }
  td { white-space: nowrap; }
</style>
</head>
<body>
<header>
  <h1>ADMIN</h1><span class="muted">__TITLE__ – Mehrspieler-Server</span>
  <span class="spacer"></span>
  <nav id="tabs" hidden class="row">
    <button class="tab active" data-tab="players">SPIELER</button>
    <button class="tab" data-tab="live">LIVE</button>
    <a href="/" class="muted" style="margin-left:12px">Statistik-Seite</a>
    <button id="logout" style="margin-left:12px">Abmelden</button>
  </nav>
</header>

<main>
  <section id="login" class="panel">
    <h2>ANMELDEN</h2>
    <form id="login-form">
      <label for="password" class="muted">Admin-Passwort</label>
      <input id="password" type="password" autocomplete="current-password" autofocus>
      <button type="submit">Anmelden</button>
      <p id="login-error" class="bad"></p>
    </form>
  </section>

  <section id="players" class="panel" hidden>
    <div class="row" style="margin-bottom:12px">
      <h2 style="margin:0">SPIELER<span class="count" id="player-count"></span></h2>
      <span class="spacer" style="flex:1"></span>
      <input id="search" type="search" placeholder="Name suchen ...">
      <button id="reload">Neu laden</button>
    </div>
    <div class="scroll"><table>
      <thead><tr><th>Name</th><th>Status</th><th>Kronen</th><th>Krone</th><th>Siege</th>
        <th>Turniere</th><th>Spind</th><th>Erstellt</th><th></th></tr></thead>
      <tbody id="player-rows"></tbody>
    </table></div>
  </section>

  <section id="live" hidden>
    <div class="panel">
      <h2>VERBUNDEN<span class="count" id="online-count"></span></h2>
      <div class="scroll"><table>
        <thead><tr><th>#</th><th>Name</th><th>Konto</th><th>Wo</th><th></th></tr></thead>
        <tbody id="online-rows"></tbody>
      </table></div>
    </div>
    <div class="panel">
      <h2>PARTYS UND TURNIERE<span class="count" id="room-count"></span></h2>
      <div class="scroll"><table>
        <thead><tr><th>Code</th><th>Art</th><th>Status</th><th>Spieler</th><th>Seit</th><th></th></tr></thead>
        <tbody id="room-rows"></tbody>
      </table></div>
    </div>
  </section>
</main>

<dialog id="locker">
  <h2 id="locker-title">SPIND</h2>
  <div class="items" id="locker-items"></div>
  <button id="locker-close">Fertig</button>
</dialog>
<div id="message"></div>

<script>
"use strict";
let password = sessionStorage.getItem("admin") || "";
let accounts = [], items = [], liveTimer = null;

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (key === "class") node.className = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  return node;
}

function say(text, error = false) {
  const box = document.getElementById("message");
  box.textContent = text;
  box.className = error ? "error" : "";
  box.style.display = "block";
  clearTimeout(say.timer);
  say.timer = setTimeout(() => box.style.display = "none", 3500);
}

async function api(path, params = {}) {
  const query = new URLSearchParams(params).toString();
  const response = await fetch("/api/admin/" + path + (query ? "?" + query : ""),
                               {headers: {"X-Admin-Passwort": encodeURIComponent(password)}, cache: "no-store"});
  let data = {};
  try { data = await response.json(); } catch (error) {}
  if (response.status === 401 || response.status === 429 || response.status === 503) {
    showLogin(data.error || "Bitte anmelden");
    throw new Error(data.error || "Nicht angemeldet");
  }
  if (!response.ok) throw new Error(data.error || "Fehler " + response.status);
  return data;
}

async function action(params, done) {
  try {
    const result = await api("aktion", params);
    if (done) say(done);
    return result;
  } catch (error) {
    say(error.message, true);
    return null;
  }
}

// ------------------------------------------------------------------ Anmelden
function showLogin(error = "") {
  password = "";
  sessionStorage.removeItem("admin");
  clearInterval(liveTimer);
  document.getElementById("login").hidden = false;
  document.getElementById("tabs").hidden = true;
  document.getElementById("players").hidden = true;
  document.getElementById("live").hidden = true;
  document.getElementById("login-error").textContent = error;
}

async function start() {
  try {
    await loadPlayers();
  } catch (error) { return; }
  sessionStorage.setItem("admin", password);
  document.getElementById("login").hidden = true;
  document.getElementById("tabs").hidden = false;
  showTab("players");
}

document.getElementById("login-form").addEventListener("submit", event => {
  event.preventDefault();
  password = document.getElementById("password").value;
  document.getElementById("password").value = "";
  start();
});
document.getElementById("logout").addEventListener("click", () => showLogin());

function showTab(name) {
  for (const button of document.querySelectorAll(".tab")) button.classList.toggle("active", button.dataset.tab === name);
  document.getElementById("players").hidden = name !== "players";
  document.getElementById("live").hidden = name !== "live";
  clearInterval(liveTimer);
  if (name === "live") { loadLive(); liveTimer = setInterval(loadLive, 3000); }
  else loadPlayers().catch(() => {});
}
for (const button of document.querySelectorAll(".tab")) button.addEventListener("click", () => showTab(button.dataset.tab));

// ------------------------------------------------------------------ Spieler
async function loadPlayers() {
  const data = await api("spieler");
  accounts = data.accounts;
  items = data.items;
  drawPlayers();
}

function drawPlayers() {
  const filter = document.getElementById("search").value.trim().toUpperCase();
  const shown = accounts.filter(a => a.name.includes(filter));
  document.getElementById("player-count").textContent = shown.length + " von " + accounts.length;
  const rows = shown.map(account => {
    const crowns = el("input", {type: "number", min: "0", value: account.crowns, "aria-label": "Kronen"});
    const save = el("button", {onclick: () => change(account, "kronen", crowns.value, "Kronen gespeichert")}, "OK");
    crowns.addEventListener("keydown", e => { if (e.key === "Enter") save.click(); });
    const crown = el("button", {onclick: () => change(account, "krone", account.crown ? "0" : "1",
                                                      account.crown ? "Krone weggenommen" : "Krone gegeben")},
                     account.crown ? "Nehmen" : "Geben");
    const status = el("td");
    if (account.online) status.append(el("span", {class: "tag on"}, "online"));
    if (account.banned) status.append(el("span", {class: "tag bad"}, "gesperrt"));
    if (!account.online && !account.banned) status.append(el("span", {class: "off"}, "-"));
    const ban = el("button", {class: account.banned ? "" : "danger",
                              onclick: () => change(account, "sperren", account.banned ? "0" : "1",
                                                    account.banned ? "Entsperrt" : "Gesperrt")},
                   account.banned ? "Entsperren" : "Sperren");
    const remove = el("button", {class: "danger", onclick: () => removeAccount(account)}, "Löschen");
    const locker = el("button", {onclick: () => openLocker(account)}, account.owned.length + " / " + items.length);
    return el("tr", {},
      el("td", {}, el("strong", {class: account.crown ? "gold" : ""}, account.name)),
      status,
      el("td", {}, el("div", {class: "row"}, crowns, save)),
      el("td", {}, el("div", {class: "row"}, el("span", {class: account.crown ? "gold" : "off"}, account.crown ? "JA" : "-"), crown)),
      el("td", {}, account.wins),
      el("td", {}, account.tournaments),
      el("td", {}, locker),
      el("td", {class: "muted"}, (account.created || "").replace("T", " ").slice(0, 16)),
      el("td", {}, el("div", {class: "actions"}, ban, remove)));
  });
  const body = document.getElementById("player-rows");
  body.replaceChildren(...rows);
  if (!rows.length) body.append(el("tr", {}, el("td", {colspan: "9", class: "muted"},
                                    accounts.length ? "Kein Spieler passt zur Suche." : "Noch keine Spieler.")));
}

async function change(account, what, value, done) {
  const result = await action({tun: what, name: account.name, wert: value}, account.name + ": " + done);
  if (result && result.account) {
    Object.assign(account, result.account);
    drawPlayers();
    if (document.getElementById("locker").open) openLocker(account);
  }
}

async function removeAccount(account) {
  if (!confirm("Konto " + account.name + " wirklich löschen?\nKronen und Spind sind dann weg. Das lässt sich nicht rückgängig machen.")) return;
  if (await action({tun: "loeschen", name: account.name}, account.name + " gelöscht")) {
    accounts = accounts.filter(a => a !== account);
    drawPlayers();
  }
}

function openLocker(account) {
  document.getElementById("locker-title").textContent = "SPIND VON " + account.name;
  const list = document.getElementById("locker-items");
  list.replaceChildren(...items.flatMap(item => {
    const owned = account.owned.includes(item.key);
    return [el("span", {class: owned ? "on" : "muted"}, item.label + " (" + item.price + " Kronen)"),
            el("button", {onclick: () => change(account, owned ? "nehmen" : "geben", item.key,
                                               (owned ? "weggenommen: " : "gegeben: ") + item.label)},
               owned ? "Nehmen" : "Geben")];
  }));
  const dialog = document.getElementById("locker");
  if (!dialog.open) dialog.showModal();
}
document.getElementById("locker-close").addEventListener("click", () => document.getElementById("locker").close());
document.getElementById("search").addEventListener("input", drawPlayers);
document.getElementById("reload").addEventListener("click", () => loadPlayers().then(() => say("Neu geladen")).catch(() => {}));

// ------------------------------------------------------------------ Live
const MODES = {duel: "Duell", tournament: "Turnier"};
function age(seconds) {
  return seconds < 60 ? seconds + " s" : seconds < 3600 ? Math.floor(seconds / 60) + " min" : Math.floor(seconds / 3600) + " h";
}

async function loadLive() {
  let data;
  try { data = await api("live"); } catch (error) { return; }
  document.getElementById("online-count").textContent = data.online.length + " online, " + data.matches_running + " Kämpfe";
  const online = data.online.map(player => {
    const where = player.room ? (MODES[player.mode] || "") + " " + player.room + (player.fighting ? " – kämpft" : player.watching ? " – schaut zu" : "") : "Menü";
    return el("tr", {},
      el("td", {class: "muted"}, player.id),
      el("td", {}, player.name),
      el("td", {}, el("span", {class: player.account ? "on" : "off"}, player.account ? "ja" : "Gast")),
      el("td", {}, where),
      el("td", {}, el("button", {class: "danger", onclick: async () => {
        if (confirm(player.name + " vom Server werfen?") && await action({tun: "rauswerfen", id: player.id}, player.name + " rausgeworfen")) loadLive();
      }}, "Rauswerfen")));
  });
  document.getElementById("online-rows").replaceChildren(...(online.length ? online :
    [el("tr", {}, el("td", {colspan: "5", class: "muted"}, "Gerade ist niemand verbunden."))]));
  document.getElementById("room-count").textContent = data.rooms.length;
  const rooms = data.rooms.map(room => el("tr", {},
    el("td", {class: "gold"}, room.code),
    el("td", {}, (MODES[room.mode] || room.mode) + (room.public ? " · öffentlich" : " · privat") + (room.powerups ? " · Power-ups" : "")),
    el("td", {}, room.state),
    el("td", {}, room.players.length + "/" + room.size + "  " + room.players.join(", ")),
    el("td", {class: "muted"}, age(room.age)),
    el("td", {}, el("button", {class: "danger", onclick: async () => {
      if (confirm((MODES[room.mode] || "Party") + " " + room.code + " schließen? Alle Spieler darin fliegen raus.") &&
          await action({tun: "schliessen", code: room.code}, room.code + " geschlossen")) loadLive();
    }}, "Schließen"))));
  document.getElementById("room-rows").replaceChildren(...(rooms.length ? rooms :
    [el("tr", {}, el("td", {colspan: "6", class: "muted"}, "Keine offenen Partys."))]));
}

if (password) start(); else showLogin();
</script>
</body>
</html>
"""


def render_page() -> str:
    colors = " ".join(f"--{name}: {value};" for name, value in COLORS.items())
    return PAGE.replace("__TITLE__", config.GAME_TITLE).replace("__CSS_COLORS__", colors)
