"""Die Webseite des Mehrspieler-Servers: Live-Statistik im Look des Spiels.

Wer die Adresse des Servers im Browser öffnet, sieht diese Seite. Sie benutzt dieselbe
16-Farben-Palette und dieselbe 5x7-Pixel-Schrift wie das Spiel (die Zeichen kommen aus
shared/pixel_glyphs.py und werden im Browser als kleine Rechtecke gezeichnet).

Die Zahlen sind live: Ein kleines Skript fragt jede Sekunde /api/stats ab. Zu sehen sind
laufende Kämpfe (Lebens- und Ausdauerbalken, Runde, Uhr), Turnierbäume und ein Verlauf der
letzten Kämpfe mit Statistik (anklicken klappt die Zahlen auf).
Die Seite ist eine einzige Datei ohne fremde Bibliotheken oder Schriften.
"""

from __future__ import annotations

import json

from shared import config, palette
from shared.pixel_glyphs import GLYPHS


def _hex(color: tuple[int, int, int]) -> str:
    return "#%02x%02x%02x" % color


COLORS = {name.lower().replace("_", "-"): _hex(getattr(palette, name)) for name in (
    "BLACK", "NIGHT", "PURPLE", "SLATE", "WHITE", "RED", "DARK_RED", "ORANGE", "YELLOW",
    "GREEN", "BLUE", "DARK_BLUE", "GREY", "BROWN")}

PAGE = r"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ – Mehrspieler-Server</title>
<style>
  :root { __CSS_COLORS__ }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh; background: var(--night); color: var(--white);
    font-family: "Courier New", monospace; text-transform: uppercase; letter-spacing: 1px;
    /* Scheinwerfer-Raster wie in der Halle des Spiels */
    background-image:
      linear-gradient(45deg, var(--purple) 25%, transparent 25%, transparent 75%, var(--purple) 75%),
      linear-gradient(45deg, var(--purple) 25%, transparent 25%, transparent 75%, var(--purple) 75%);
    background-size: 8px 8px; background-position: 0 0, 4px 4px;
  }
  .hall { background: linear-gradient(var(--night) 0, rgba(30,24,52,.94) 40%, var(--night) 100%); min-height: 100vh; }
  .wrap { max-width: 980px; margin: 0 auto; padding: 28px 16px 40px; }
  header { text-align: center; }
  .title svg { filter: drop-shadow(5px 5px 0 var(--dark-red)); }
  .px { display: inline-flex; flex-wrap: wrap; gap: 0 var(--gap, 8px); justify-content: inherit; vertical-align: middle; }
  .px svg { display: block; margin: 2px 0; filter: drop-shadow(var(--shadow, 2px) var(--shadow, 2px) 0 var(--black)); }
  .sub { margin-top: 14px; color: var(--white); }
  .status { margin-top: 12px; display: inline-flex; align-items: center; gap: 10px; color: var(--green); }
  .status.off { color: var(--red); }
  .lamp { width: 12px; height: 12px; background: currentColor; animation: blink 1s steps(2) infinite; }
  @keyframes blink { 50% { opacity: .25; } }
  /* Ringseile */
  .ropes { margin: 26px 0 22px; position: relative; height: 34px; }
  .ropes i { position: absolute; left: 14px; right: 14px; height: 2px; background: var(--white); }
  .ropes i:nth-child(1) { top: 4px; } .ropes i:nth-child(2) { top: 16px; background: var(--red); }
  .ropes i:nth-child(3) { top: 28px; }
  .ropes b { position: absolute; top: -4px; width: 10px; height: 42px; background: var(--grey); border: 2px solid var(--black); }
  .ropes b:nth-of-type(1) { left: 0; box-shadow: inset 0 -22px 0 var(--blue); }
  .ropes b:nth-of-type(2) { right: 0; box-shadow: inset 0 -22px 0 var(--red); }
  h2 { margin: 26px 0 12px; font-size: inherit; font-weight: normal; color: var(--yellow); }
  .tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
  .panel { background: var(--black); border: 4px solid var(--yellow); outline: 2px solid var(--purple);
           outline-offset: -8px; padding: 16px 14px; }
  .tile { text-align: center; }
  .tile .value { min-height: 46px; display: flex; justify-content: center; align-items: center; color: var(--white); }
  .tile .label { margin-top: 8px; color: var(--grey); display: flex; justify-content: center; }
  .panel.quiet { border-color: var(--slate); }
  .scroll { overflow-x: auto; }   /* schmale Bildschirme: nur die Tabelle scrollt, nicht die Seite */
  table { width: 100%; border-collapse: collapse; }
  th, td { padding: 9px 12px 9px 0; text-align: left; white-space: nowrap; }
  th { color: var(--grey); border-bottom: 2px solid var(--slate); }
  td { border-bottom: 2px solid var(--night); }
  .empty { color: var(--grey); padding: 8px 0; }
  .how { color: var(--grey); line-height: 2; }
  .download { display: flex; flex-wrap: wrap; align-items: center; gap: 18px; }
  .download-info { line-height: 2; }
  .button { display: inline-block; padding: 14px 18px; background: var(--yellow); text-decoration: none;
            border: 4px solid var(--black); box-shadow: 4px 4px 0 var(--dark-red); }
  .button:hover, .button:focus-visible { background: var(--white); outline: none; }
  .button:active { transform: translate(2px, 2px); box-shadow: 2px 2px 0 var(--dark-red); }
  .button .px svg { filter: none; }
  .how strong { color: var(--white); font-weight: normal; }
  footer { margin-top: 30px; color: var(--slate); text-align: center; }
  /* Live-Kämpfe */
  .live-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; }
  .live-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .fighter { display: grid; grid-template-columns: 12px 1fr; gap: 4px 10px; align-items: center; margin-top: 12px; }
  .swatch { width: 12px; height: 34px; border: 2px solid var(--black); outline: 1px solid var(--slate); }
  .fighter-name { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .bar { height: 12px; background: var(--night); border: 2px solid var(--black); position: relative; margin-top: 4px; }
  .bar.small { height: 7px; }
  .bar > i { position: absolute; left: 0; top: 0; bottom: 0; background: var(--red); transition: width .4s steps(6); }
  .bar.small > i { background: var(--yellow); }
  .watchers { margin-top: 10px; color: var(--grey); }
  /* Turnierbaum */
  .bracket { display: flex; gap: 16px; overflow-x: auto; padding-bottom: 4px; }
  .bracket .col-wrap { display: flex; flex-direction: column; min-width: 180px; }
  .bracket .col { flex: 1; display: flex; flex-direction: column; justify-content: space-around; gap: 10px; }
  .bracket .col-title { color: var(--grey); margin-bottom: 4px; }
  .fixture { border: 2px solid var(--slate); background: var(--black); padding: 6px 8px; }
  .fixture.live { border-color: var(--yellow); }
  .fixture .slot { display: flex; align-items: center; gap: 6px; min-height: 22px; }
  .fixture .slot i { width: 4px; height: 14px; display: inline-block; }
  .tournament + .tournament { margin-top: 12px; }
  .t-head { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
  /* Verlauf */
  .history tr.row { cursor: pointer; }
  .history tr.row:hover td, .history tr.row:focus-visible td { background: var(--night); outline: none; }
  .history tr.details td { padding: 4px 0 16px; border-bottom: 2px solid var(--slate); }
  .stats { display: grid; grid-template-columns: repeat(3, auto); gap: 6px 22px; justify-content: start; }
  .vs { display: inline-flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  @media (prefers-reduced-motion: reduce) { .lamp { animation: none; } }
</style>
</head>
<body><div class="hall"><div class="wrap">
<header>
  <div class="title"><span class="px" data-scale="9" data-color="yellow" style="--gap:36px;--shadow:0px">__TITLE__</span></div>
  <div class="sub"><span class="px" data-scale="3">Mehrspieler-Server</span></div>
  <div class="status" id="status"><span class="lamp"></span><span class="px" data-scale="2" id="status-text">Verbinde ...</span></div>
</header>
<div class="ropes" aria-hidden="true"><i></i><i></i><i></i><b></b><b></b></div>

<h2><span class="px" data-scale="3" data-color="yellow">Jetzt gerade</span></h2>
<div class="tiles">
  <div class="panel tile"><div class="value"><span class="px" data-scale="6" id="players_online">-</span></div>
    <div class="label"><span class="px" data-scale="2">Spieler online</span></div></div>
  <div class="panel tile"><div class="value"><span class="px" data-scale="6" id="matches_running">-</span></div>
    <div class="label"><span class="px" data-scale="2">Laufende Kämpfe</span></div></div>
  <div class="panel tile"><div class="value"><span class="px" data-scale="6" id="duels">-</span></div>
    <div class="label"><span class="px" data-scale="2">Duell-Partys</span></div></div>
  <div class="panel tile"><div class="value"><span class="px" data-scale="6" id="tournaments">-</span></div>
    <div class="label"><span class="px" data-scale="2">Turniere</span></div></div>
</div>

<h2><span class="px" data-scale="3" data-color="yellow">Live-Kämpfe</span></h2>
<div class="live-grid" id="live"></div>
<div class="panel quiet empty" id="live-empty"><span class="px" data-scale="2">Gerade läuft kein Kampf. Sobald ein Duell oder Turnier beginnt, siehst du es hier live.</span></div>

<div id="tournaments-area" hidden>
<h2><span class="px" data-scale="3" data-color="yellow">Turniere</span></h2>
<div id="tournaments-live"></div>
</div>

<h2><span class="px" data-scale="3" data-color="yellow">Öffentliche Partys</span></h2>
<div class="panel">
  <div class="scroll"><table id="rooms" hidden>
    <thead><tr>
      <th><span class="px" data-scale="2">Art</span></th>
      <th><span class="px" data-scale="2">Von</span></th>
      <th><span class="px" data-scale="2">Spieler</span></th>
      <th><span class="px" data-scale="2">Code</span></th>
    </tr></thead>
    <tbody id="rooms-body"></tbody>
  </table></div>
  <div class="empty" id="rooms-empty"><span class="px" data-scale="2">Gerade wartet keine öffentliche Party. Erstelle eine im Spiel!</span></div>
</div>

<h2><span class="px" data-scale="3" data-color="yellow">Verlauf</span></h2>
<div class="panel quiet">
  <div class="scroll"><table class="history" id="history" hidden>
    <thead><tr>
      <th><span class="px" data-scale="2">Zeit</span></th>
      <th><span class="px" data-scale="2">Art</span></th>
      <th><span class="px" data-scale="2">Kampf</span></th>
      <th><span class="px" data-scale="2">Sieger</span></th>
      <th><span class="px" data-scale="2">Wie</span></th>
      <th><span class="px" data-scale="2">Dauer</span></th>
    </tr></thead>
    <tbody id="history-body"></tbody>
  </table></div>
  <div class="empty" id="history-empty"><span class="px" data-scale="2">Noch keine Kämpfe seit dem Start des Servers.</span></div>
  <div class="empty" id="history-hint" hidden><span class="px" data-scale="2" data-color="slate">Kampf anklicken: Statistik der beiden Boxer</span></div>
</div>
<div id="tournament-history-area" hidden>
<h2><span class="px" data-scale="3" data-color="yellow">Beendete Turniere</span></h2>
<div id="tournament-history"></div>
</div>

<h2><span class="px" data-scale="3" data-color="yellow">Seit dem Start des Servers</span></h2>
<div class="tiles">
  <div class="panel quiet tile"><div class="value"><span class="px" data-scale="5" id="matches_played">-</span></div>
    <div class="label"><span class="px" data-scale="2">Kämpfe</span></div></div>
  <div class="panel quiet tile"><div class="value"><span class="px" data-scale="5" id="ko_rate">-</span></div>
    <div class="label"><span class="px" data-scale="2">Davon durch K.O.</span></div></div>
  <div class="panel quiet tile"><div class="value"><span class="px" data-scale="5" id="tournaments_finished">-</span></div>
    <div class="label"><span class="px" data-scale="2">Turniere beendet</span></div></div>
  <div class="panel quiet tile"><div class="value"><span class="px" data-scale="5" id="peak_players">-</span></div>
    <div class="label"><span class="px" data-scale="2">Rekord: Spieler gleichzeitig</span></div></div>
  <div class="panel quiet tile"><div class="value"><span class="px" data-scale="5" id="uptime">-</span></div>
    <div class="label"><span class="px" data-scale="2">Laufzeit</span></div></div>
</div>

<div id="download-area" hidden>
<h2><span class="px" data-scale="3" data-color="yellow">Spiel herunterladen</span></h2>
<div class="panel download">
  <a class="button" href="/download" id="download-link">
    <span class="px" data-scale="3" data-color="black">Herunterladen</span>
  </a>
  <div class="download-info">
    <div><span class="px" data-scale="2" id="download-version">Version</span></div>
    <div><span class="px" data-scale="2" data-color="grey" id="download-size">Windows</span></div>
    <div><span class="px" data-scale="2" data-color="grey">Einfach starten - Python wird nicht gebraucht.</span></div>
  </div>
</div>
</div>

<h2><span class="px" data-scale="3" data-color="yellow">So spielst du mit</span></h2>
<div class="panel quiet how">
  <div><span class="px" data-scale="2">0. Spiel herunterladen (oben) und starten</span></div>
  <div><span class="px" data-scale="2">1. Im Spiel: Einstellungen - Server</span></div>
  <div><span class="px" data-scale="2" data-color="white" id="address">2. Adresse eintragen</span></div>
  <div><span class="px" data-scale="2">3. Party erstellen oder einer öffentlichen Party beitreten</span></div>
</div>
<footer><span class="px" data-scale="2" data-color="slate">__TITLE__ - Informatik-Projekt 2026</span></footer>
</div></div>

<script>
const GLYPHS = __GLYPHS__;
const COLORS = __COLORS__;
const NS = "http://www.w3.org/2000/svg";

// Zeichnet ein Wort mit der Pixel-Schrift des Spiels (jeder Pixel ist ein kleines Rechteck).
function wordSvg(word, scale, color) {
  const width = word.length * 6 - 1;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 " + width + " 7");
  svg.setAttribute("width", width * scale);
  svg.setAttribute("height", 7 * scale);
  svg.setAttribute("shape-rendering", "crispEdges");
  svg.setAttribute("aria-hidden", "true");
  let path = "";
  [...word].forEach((char, index) => {
    const rows = GLYPHS[char] || GLYPHS["?"];
    rows.forEach((row, y) => { [...row].forEach((pixel, x) => {
      if (pixel === "#") path += "M" + (index * 6 + x) + " " + y + "h1v1h-1z";
    }); });
  });
  const shape = document.createElementNS(NS, "path");
  shape.setAttribute("d", path);
  shape.setAttribute("fill", color);
  svg.appendChild(shape);
  return svg;
}

function setText(element, text) {
  text = String(text).toUpperCase();
  if (element.dataset.shown === text) return;
  element.dataset.shown = text;
  const scale = Number(element.dataset.scale || 2);
  const color = COLORS[element.dataset.color] || "currentColor";
  element.setAttribute("aria-label", text);
  element.setAttribute("role", "img");
  element.style.setProperty("--gap", element.style.getPropertyValue("--gap") || (scale * 4) + "px");
  if (!element.style.getPropertyValue("--shadow")) element.style.setProperty("--shadow", Math.max(1, Math.round(scale / 2)) + "px");
  element.replaceChildren(...text.split(/\s+/).filter(Boolean).map(word => wordSvg(word, scale, color)));
}

function cell(text, color) {
  const td = document.createElement("td");
  const span = document.createElement("span");
  span.className = "px"; span.dataset.scale = "2";
  if (color) span.dataset.color = color;
  td.appendChild(span); setText(span, text);
  return td;
}

function uptime(seconds) {
  if (seconds < 60) return seconds + " s";
  if (seconds < 3600) return Math.floor(seconds / 60) + " min";
  if (seconds < 86400) return Math.floor(seconds / 3600) + " h " + Math.floor(seconds % 3600 / 60) + " min";
  return Math.floor(seconds / 86400) + " T " + Math.floor(seconds % 86400 / 3600) + " h";
}

// Spielerfarben aus dem Spiel -> Farben der Seite (shared/player_colors.py)
const PLAYER = {blau: "blue", rot: "red", gruen: "green", gelb: "yellow", orange: "orange", weiss: "white",
                grau: "grey", braun: "brown"};
const REASONS = {KO: "K.O.", PUNKTE: "Punkte", AUFGABE: "Aufgabe", "DOPPEL-KO": "Doppel-K.O."};
const PHASES = {INTRO: "Gleich geht es los", ROUND_BREAK: "Rundenpause", MATCH_OVER: "Vorbei"};

function el(tag, className) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  return element;
}

function px(text, scale, color) {
  const span = el("span", "px");
  span.dataset.scale = String(scale || 2);
  if (color) span.dataset.color = color;
  setText(span, text);
  return span;
}

function clock(seconds) {
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

function title(match) {
  if (match.mode === "tournament") return "Turnier " + match.code + (match.round_name ? " - " + match.round_name : "");
  return "Duell " + match.code;
}

// --------------------------------------------------------------- Live-Kämpfe
const liveCards = new Map();

function liveCard(match) {
  const card = el("div", "panel live-card");
  const head = el("div", "live-head");
  const name = px(title(match), 2, "yellow");
  const time = px("", 2, "white");
  head.append(name, time);
  card.append(head);
  const fighters = [0, 1].map(index => {
    const row = el("div", "fighter");
    const swatch = el("div", "swatch");
    const right = el("div");
    const top = el("div", "fighter-name");
    const label = px(match.names[index], 2, PLAYER[match.colors[index]] || "white");
    const hits = px("", 2, "grey");
    top.append(label, hits);
    const hp = el("div", "bar"); const hpFill = el("i"); hp.append(hpFill);
    const stamina = el("div", "bar small"); const staminaFill = el("i"); stamina.append(staminaFill);
    right.append(top, hp, stamina);
    row.append(swatch, right);
    card.append(row);
    return {swatch, hits, hpFill, staminaFill};
  });
  const watchers = px("", 2, "grey");
  const footer = el("div", "watchers"); footer.append(watchers);
  card.append(footer);
  return {card, time, fighters, watchers};
}

function updateCard(view, match) {
  const phase = PHASES[match.phase];
  setText(view.time, "Runde " + match.round + "/" + match.rounds + "   " + (phase || clock(match.seconds_left)));
  view.fighters.forEach((fighter, index) => {
    fighter.swatch.style.background = COLORS[PLAYER[match.colors[index]]] || COLORS.white;
    setText(fighter.hits, match.hits[index] + " Treffer");
    fighter.hpFill.style.width = Math.max(0, 100 * match.hp[index] / match.max_hp) + "%";
    fighter.staminaFill.style.width = Math.max(0, 100 * match.stamina[index] / match.max_stamina) + "%";
  });
  setText(view.watchers, match.spectators ? match.spectators + " im Spiel schauen zu" : "Live");
}

function showLive(matches) {
  const box = document.getElementById("live");
  const keys = matches.map(m => m.code + "|" + m.names.join("|") + "|" + m.round_name);
  for (const key of [...liveCards.keys()]) if (!keys.includes(key)) liveCards.delete(key);
  matches.forEach((match, index) => {
    if (!liveCards.has(keys[index])) liveCards.set(keys[index], liveCard(match));
    updateCard(liveCards.get(keys[index]), match);
  });
  const cards = keys.map(key => liveCards.get(key).card);
  if (cards.some((card, index) => box.children[index] !== card) || box.children.length !== cards.length) {
    box.replaceChildren(...cards);
  }
  document.getElementById("live-empty").hidden = matches.length > 0;
}

// --------------------------------------------------------------- Turnierbaum
function bracket(tournament) {
  const wrap = el("div", "bracket");
  const colors = tournament.colors || {};
  const names = {1: "Finale", 2: "Halbfinale", 4: "Viertelfinale"};
  (tournament.rounds || []).forEach((fixtures, round) => {
    const outer = el("div", "col-wrap");
    const heading = el("div", "col-title");
    heading.append(px(names[fixtures.length] || "Runde " + (round + 1), 2, "grey"));
    const column = el("div", "col");
    outer.append(heading, column);
    fixtures.forEach(fixture => {
      const box = el("div", "fixture" + (fixture.live ? " live" : ""));
      ["a", "b"].forEach(key => {
        const slot = el("div", "slot");
        const name = fixture[key];
        const mark = el("i");
        mark.style.background = name && colors[name] ? COLORS[PLAYER[colors[name]]] : "transparent";
        let color = name ? (PLAYER[colors[name]] || "white") : "slate";
        if (fixture.decided && fixture.winner && fixture.winner !== key) color = "slate";
        const text = name || (fixture.decided ? "Freilos" : "?");
        slot.append(mark, px(text + (fixture.decided && fixture.winner === key ? " *" : ""), 2, color));
        box.append(slot);
      });
      const note = fixture.live ? "Läuft" : (fixture.note && fixture.note !== "FREILOS" ? fixture.note : "");
      if (note) box.append(px(note, 1, fixture.live ? "yellow" : "grey"));
      column.append(box);
    });
    wrap.append(outer);
  });
  return wrap;
}

function tournamentPanel(tournament, finished) {
  const panel = el("div", "panel tournament" + (finished ? " quiet" : ""));
  const head = el("div", "t-head");
  const state = tournament.state === "finished"
    ? "Sieger: " + (tournament.champion || "-") : "Läuft - " + tournament.players.length + " Spieler";
  head.append(px("Turnier " + tournament.code + (tournament.time ? " - " + tournament.time : ""), 2, "yellow"),
              px(state, 2, tournament.state === "finished" ? (PLAYER[(tournament.colors || {})[tournament.champion]] || "green") : "green"));
  panel.append(head, bracket(tournament));
  return panel;
}

let lastTournaments = "";
function showTournaments(live, done) {
  const text = JSON.stringify([live, done]);
  if (text === lastTournaments) return;
  lastTournaments = text;
  document.getElementById("tournaments-live").replaceChildren(...live.map(t => tournamentPanel(t, false)));
  document.getElementById("tournaments-area").hidden = live.length === 0;
  document.getElementById("tournament-history").replaceChildren(...done.map(t => tournamentPanel(t, true)));
  document.getElementById("tournament-history-area").hidden = done.length === 0;
}

// --------------------------------------------------------------- Verlauf
const opened = new Set();
let lastHistory = "";

function statsTable(entry) {
  const grid = el("div", "stats");
  grid.append(px("", 2), px(entry.names[0], 2, PLAYER[entry.colors[0]]), px(entry.names[1], 2, PLAYER[entry.colors[1]]));
  const rows = [["Treffer", "landed"], ["Schläge", "thrown"], ["Trefferquote", "accuracy", "%"],
                ["Schaden", "damage"], ["Konter", "counters"], ["Geblockt", "blocks"],
                ["Ausgewichen", "dodges"], ["Leben am Ende", "hp"]];
  rows.forEach(([label, key, unit]) => {
    grid.append(px(label, 2, "grey"),
                px(entry.stats[0][key] + (unit || ""), 2, "white"),
                px(entry.stats[1][key] + (unit || ""), 2, "white"));
  });
  return grid;
}

function showHistory(history) {
  const text = JSON.stringify(history);
  if (text === lastHistory) return;
  lastHistory = text;
  const body = document.getElementById("history-body");
  const rows = [];
  history.forEach(entry => {
    const key = [entry.time, entry.code, entry.names.join("|"), entry.seconds].join("|");
    const row = el("tr", "row");
    row.tabIndex = 0;
    const fight = el("td");
    const vs = el("span", "vs");
    vs.append(px(entry.names[0], 2, PLAYER[entry.colors[0]]), px("gegen", 2, "grey"),
              px(entry.names[1], 2, PLAYER[entry.colors[1]]));
    fight.append(vs);
    const winner = entry.winner === null || entry.winner === undefined ? "Unentschieden" : entry.names[entry.winner];
    const winnerColor = entry.winner === null || entry.winner === undefined ? "grey" : PLAYER[entry.colors[entry.winner]];
    row.append(cell(entry.time, "grey"),
               cell(entry.mode === "tournament" ? (entry.round_name || "Turnier") : "Duell",
                    entry.mode === "tournament" ? "orange" : "blue"),
               fight, cell(winner, winnerColor), cell(REASONS[entry.reason] || entry.reason),
               cell(clock(entry.seconds)));
    const details = el("tr", "details");
    const td = el("td"); td.colSpan = 6; td.append(statsTable(entry)); details.append(td);
    details.hidden = !opened.has(key);
    const toggle = () => {
      details.hidden = !details.hidden;
      if (details.hidden) opened.delete(key); else opened.add(key);
    };
    row.addEventListener("click", toggle);
    row.addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggle(); } });
    rows.push(row, details);
  });
  body.replaceChildren(...rows);
  document.getElementById("history").hidden = history.length === 0;
  document.getElementById("history-empty").hidden = history.length > 0;
  document.getElementById("history-hint").hidden = history.length === 0;
}

function show(stats) {
  for (const key of ["players_online", "matches_running", "duels", "tournaments", "matches_played",
                     "tournaments_finished", "peak_players"]) {
    setText(document.getElementById(key), stats[key]);
  }
  const rate = stats.matches_played ? Math.round(100 * stats.knockouts / stats.matches_played) + "%" : "-";
  setText(document.getElementById("ko_rate"), rate);
  setText(document.getElementById("uptime"), uptime(stats.uptime_seconds));
  const body = document.getElementById("rooms-body");
  body.replaceChildren(...stats.public_rooms.map(room => {
    const row = document.createElement("tr");
    row.append(cell(room.mode === "tournament" ? "Turnier" : "Duell", room.mode === "tournament" ? "orange" : "blue"),
               cell(room.host), cell(room.players + "/" + room.size), cell(room.code, "yellow"));
    return row;
  }));
  document.getElementById("rooms").hidden = stats.public_rooms.length === 0;
  document.getElementById("rooms-empty").hidden = stats.public_rooms.length > 0;
  showLive(stats.live_matches || []);
  showTournaments(stats.live_tournaments || [], stats.tournament_history || []);
  showHistory(stats.history || []);
}

function setStatus(online) {
  document.getElementById("status").className = online ? "status" : "status off";
  setText(document.getElementById("status-text"), online ? "Server ist online" : "Keine Verbindung zum Server");
}

async function refresh() {
  try {
    const response = await fetch("/api/stats", {cache: "no-store"});
    show(await response.json());
    setStatus(true);
  } catch (error) {
    setStatus(false);
  }
}

document.querySelectorAll(".px").forEach(element => setText(element, element.textContent));
setText(document.getElementById("address"), "2. Adresse eintragen: " + location.host);
async function loadDownload() {
  try {
    const info = await (await fetch("/api/version", {cache: "no-store"})).json();
    if (!info.download) return;
    setText(document.getElementById("download-version"), "Version " + info.download.version);
    const megabytes = (info.download.size / 1024 / 1024).toFixed(1).replace(".", ",");
    setText(document.getElementById("download-size"), "Windows - " + megabytes + " MB");
    document.getElementById("download-area").hidden = false;
  } catch (error) { /* ohne Download-Angebot einfach nichts anzeigen */ }
}

refresh();
loadDownload();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""


def render_page() -> str:
    """Setzt Farben, Titel und Pixel-Zeichen in die Seite ein."""
    css_colors = " ".join(f"--{name}: {value};" for name, value in COLORS.items())
    return (PAGE.replace("__CSS_COLORS__", css_colors)
            .replace("__TITLE__", config.GAME_TITLE)
            .replace("__GLYPHS__", json.dumps(GLYPHS, ensure_ascii=False))
            .replace("__COLORS__", json.dumps(COLORS)))
