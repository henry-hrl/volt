"""Die Webseite des Mehrspieler-Servers: Live-Statistik im Look des Spiels.

Wer die Adresse des Servers im Browser öffnet, sieht diese Seite. Sie benutzt dieselbe
16-Farben-Palette und dieselbe 5x7-Pixel-Schrift wie das Spiel (die Zeichen kommen aus
shared/pixel_glyphs.py und werden im Browser als kleine Rechtecke gezeichnet).

Aufbau:
  * Hintergrund: das Publikum aus der Halle des Spiels (Pixel-Köpfe, Scheinwerfer, Blitzlichter);
    laufen Kämpfe, wird es unruhiger.
  * Kopfzeile: Titel, Server-Status, Laufzeit und ein kleiner Download-Knopf.
  * Anzeigetafel: Spieler online, laufende Kämpfe, Partys, Turniere – mit Mini-Verläufen –
    und darunter die Aktivität der letzten Stunde als Linie (mit Hover).
  * Live-Kämpfe (Lebens-/Ausdauerbalken), Turnierbäume, öffentliche Partys.
  * Verlauf: wie Kämpfe enden und wer am meisten gewinnt (Balken), die letzten Kämpfe
    (anklicken: Statistik beider Boxer als Gegenüberstellung) und beendete Turniere.

Alles ist live: Ein kleines Skript fragt jede Sekunde /api/stats ab.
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


def favicon_svg() -> str:
    """Das Symbol des Spielfensters (roter Boxhandschuh, client/main.py) als SVG-Favicon."""
    c = {name: _hex(getattr(palette, name)) for name in ("BLACK", "RED", "WHITE")}
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" shape-rendering="crispEdges">'
            f'<circle cx="16" cy="14" r="12" fill="{c["BLACK"]}"/>'
            f'<circle cx="16" cy="14" r="10" fill="{c["RED"]}"/>'
            f'<rect x="8" y="22" width="16" height="9" fill="{c["BLACK"]}"/>'
            f'<rect x="10" y="23" width="12" height="6" fill="{c["WHITE"]}"/>'
            f'<circle cx="12" cy="9" r="2" fill="{c["WHITE"]}"/></svg>')


PAGE = r"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ – Mehrspieler-Server</title>
<link rel="icon" type="image/svg+xml" href="/favicon.svg">
<style>
  :root { __CSS_COLORS__ }
  * { box-sizing: border-box; }
  html, body { margin: 0; }
  body { min-height: 100vh; background: var(--night); color: var(--white);
         font-family: "Courier New", monospace; text-transform: uppercase; letter-spacing: 1px; }
  /* Das Publikum der Halle als Hintergrund (Canvas, pixelig hochskaliert) */
  #crowd { position: fixed; inset: 0; width: 100vw; height: 100vh; image-rendering: pixelated; z-index: 0; }
  .wrap { position: relative; z-index: 1; max-width: 1080px; margin: 0 auto; padding: 20px 16px 36px;
          display: flex; flex-direction: column; gap: 16px; }
  .px { display: inline-flex; flex-wrap: wrap; gap: 0 var(--gap, 8px); justify-content: inherit; vertical-align: middle; }
  .px svg { display: block; margin: 2px 0; filter: drop-shadow(var(--shadow, 2px) var(--shadow, 2px) 0 var(--black)); }

  /* Boxen */
  .panel { background: var(--black); border: 4px solid var(--yellow); outline: 2px solid var(--purple);
           outline-offset: -8px; padding: 18px 18px; box-shadow: 6px 6px 0 rgba(14,10,22,.75); }
  .panel.quiet { border-color: var(--slate); }
  .panel-head { display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
                margin-bottom: 14px; }
  .muted { color: var(--grey); }
  .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(320px, 100%), 1fr)); gap: 16px; }
  .grid-2 > * { min-width: 0; }

  /* Kopfzeile */
  .topbar { display: flex; justify-content: space-between; align-items: center; gap: 16px; flex-wrap: wrap; }
  .brand { display: flex; align-items: center; gap: 16px; }
  .brand img { width: 56px; height: 56px; image-rendering: pixelated; }
  .brand .title svg { filter: drop-shadow(4px 4px 0 var(--dark-red)); }
  .meta { display: flex; flex-direction: column; align-items: flex-end; gap: 8px; }
  .status { display: inline-flex; align-items: center; gap: 8px; color: var(--green); }
  .status.off { color: var(--red); }
  .lamp { width: 10px; height: 10px; background: currentColor; animation: blink 1s steps(2) infinite; }
  @keyframes blink { 50% { opacity: .25; } }
  .mini-button { display: inline-flex; align-items: center; gap: 8px; padding: 7px 10px; background: var(--yellow);
                 border: 3px solid var(--black); box-shadow: 3px 3px 0 var(--dark-red); text-decoration: none; }
  .mini-button:hover, .mini-button:focus-visible { background: var(--white); outline: none; }
  .mini-button:active { transform: translate(2px, 2px); box-shadow: 1px 1px 0 var(--dark-red); }
  .mini-button .px svg { filter: none; }

  /* Anzeigetafel */
  .tiles { display: grid; grid-template-columns: repeat(4, 1fr); gap: 2px; background: var(--purple);
           border: 2px solid var(--purple); }
  .stat { background: var(--black); padding: 14px 14px 12px; display: flex; flex-direction: column; gap: 8px; min-width: 0; }
  .stat .value { min-height: 48px; display: flex; align-items: center; }
  .spark { width: 100%; height: 26px; display: block; }
  @media (max-width: 760px) { .tiles { grid-template-columns: repeat(2, 1fr); } }
  .chart-wrap { margin-top: 16px; }
  .chart { position: relative; height: 170px; }
  .chart > svg { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
  .axis { position: absolute; color: var(--grey); }
  .empty { color: var(--grey); padding: 8px 0; }
  #tooltip { position: fixed; z-index: 5; pointer-events: none; background: var(--black); border: 2px solid var(--yellow);
             padding: 6px 8px; display: none; }

  /* Live-Kämpfe */
  .live-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(300px, 100%), 1fr)); gap: 12px; }
  .live-card { border: 2px solid var(--slate); padding: 12px; background: var(--black); }
  .live-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; flex-wrap: wrap; }
  .fighter { display: grid; grid-template-columns: 12px 1fr; gap: 4px 10px; align-items: center; margin-top: 12px; }
  .swatch { width: 12px; height: 34px; border: 2px solid var(--black); outline: 1px solid var(--slate); }
  .dot { display: inline-block; width: 10px; height: 10px; border: 1px solid var(--black); outline: 1px solid var(--slate); }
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
  .tournament + .tournament { margin-top: 16px; padding-top: 16px; border-top: 2px solid var(--purple); }
  .t-head { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }

  /* Balken-Listen (wie Kämpfe enden, Siegerliste) */
  .ranked { display: flex; flex-direction: column; gap: 10px; }
  .rank-row { display: grid; grid-template-columns: minmax(90px, 150px) 1fr auto; gap: 12px; align-items: center; }
  .rank-name { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .track { height: 14px; background: var(--night); position: relative; }
  .track > i { position: absolute; left: 0; top: 0; bottom: 0; background: var(--yellow); border-radius: 0 4px 4px 0;
               transition: width .4s steps(6); }
  .rank-row:hover .track > i { background: var(--white); }
  @media (max-width: 520px) { .rank-row { grid-template-columns: 1fr auto; } .rank-row .track { grid-column: 1 / -1; grid-row: 2; } }

  /* Verlauf */
  .chips { display: flex; flex-wrap: wrap; gap: 8px; }
  .chip { border: 2px solid var(--slate); padding: 5px 8px; display: inline-flex; gap: 8px; align-items: center; }
  .scroll { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; }
  th, td { padding: 9px 12px 9px 0; text-align: left; white-space: nowrap; }
  th { color: var(--grey); border-bottom: 2px solid var(--slate); }
  td { border-bottom: 2px solid var(--night); }
  .history tr.row { cursor: pointer; }
  .history tr.row:hover td, .history tr.row:focus-visible td { background: var(--night); outline: none; }
  .history tr.details td { padding: 10px 0 18px; border-bottom: 2px solid var(--slate); white-space: normal; }
  .vs { display: inline-flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  /* Gegenüberstellung: links Boxer A (Balken wächst nach links), rechts Boxer B */
  .duel-stats { display: flex; flex-direction: column; gap: 7px; max-width: 760px; }
  .stat-row { display: grid; grid-template-columns: 48px 1fr 190px 1fr 48px; gap: 10px; align-items: center;
              grid-template-areas: "a barA label barB b"; }
  .stat-row .label { grid-area: label; justify-content: center; display: flex; }
  .stat-row .num { display: flex; align-items: center; gap: 6px; min-width: 0; }
  .stat-row .num.a { grid-area: a; justify-content: flex-end; }
  .stat-row .num.b { grid-area: b; }
  .stat-row .left-bar { grid-area: barA; height: 10px; justify-self: end; }
  .stat-row .right-bar { grid-area: barB; height: 10px; justify-self: start; }
  .stat-row.names { grid-template-areas: "a a label b b"; }
  @media (max-width: 600px) {
    .stat-row { grid-template-columns: 40px 1fr 1fr 40px; grid-template-areas: "label label label label" "a barA barB b"; gap: 4px 8px; }
    .stat-row.names { grid-template-areas: "a a b b"; }
  }
  footer { text-align: center; color: var(--slate); padding-top: 4px; }
  @media (prefers-reduced-motion: reduce) { .lamp { animation: none; } .bar > i, .track > i { transition: none; } }
</style>
</head>
<body>
<canvas id="crowd" aria-hidden="true"></canvas>
<div id="tooltip" role="tooltip"></div>
<div class="wrap">

<header class="panel topbar">
  <div class="brand">
    <img src="/favicon.svg" alt="">
    <div>
      <div class="title"><span class="px" data-scale="6" data-color="yellow" style="--gap:24px;--shadow:0px">__TITLE__</span></div>
      <div><span class="px" data-scale="2" data-color="grey">Mehrspieler-Server</span></div>
    </div>
  </div>
  <div class="meta">
    <div class="status" id="status"><span class="lamp"></span><span class="px" data-scale="2" id="status-text">Verbinde ...</span></div>
    <div><span class="px" data-scale="2" data-color="grey" id="uptime">Online seit -</span></div>
    <div><span class="px" data-scale="2" data-color="grey" id="timing">Takt -</span></div>
    <a class="mini-button" href="/download" id="download-link" hidden>
      <span class="px" data-scale="2" data-color="black">Spiel laden</span>
      <span class="px" data-scale="2" data-color="black" id="download-info">Windows</span>
    </a>
  </div>
</header>

<section class="panel" aria-labelledby="board-title">
  <div class="panel-head"><span class="px" data-scale="3" data-color="yellow" id="board-title">Jetzt gerade</span></div>
  <div class="tiles">
    <div class="stat"><span class="px" data-scale="2" data-color="grey">Spieler online</span>
      <div class="value"><span class="px" data-scale="7" id="players_online">-</span></div>
      <svg class="spark" id="spark-players" aria-hidden="true"></svg></div>
    <div class="stat"><span class="px" data-scale="2" data-color="grey">Laufende Kämpfe</span>
      <div class="value"><span class="px" data-scale="7" id="matches_running">-</span></div>
      <svg class="spark" id="spark-fights" aria-hidden="true"></svg></div>
    <div class="stat"><span class="px" data-scale="2" data-color="grey">Duell-Partys</span>
      <div class="value"><span class="px" data-scale="7" id="duels">-</span></div>
      <span class="px" data-scale="2" data-color="grey" id="duels-sub">-</span></div>
    <div class="stat"><span class="px" data-scale="2" data-color="grey">Turniere</span>
      <div class="value"><span class="px" data-scale="7" id="tournaments">-</span></div>
      <span class="px" data-scale="2" data-color="grey" id="tournaments-sub">-</span></div>
  </div>
  <div class="chart-wrap">
    <div class="panel-head"><span class="px" data-scale="2" data-color="white">Spieler online - letzte Stunde</span></div>
    <div class="chart" id="activity"></div>
    <div class="empty" id="activity-empty" hidden><span class="px" data-scale="2">Noch keine Daten.</span></div>
  </div>
</section>

<section class="panel">
  <div class="panel-head"><span class="px" data-scale="3" data-color="yellow">Live-Kämpfe</span></div>
  <div class="live-grid" id="live"></div>
  <div class="empty" id="live-empty"><span class="px" data-scale="2">Gerade läuft kein Kampf.</span></div>
</section>

<section class="panel" id="tournaments-area" hidden>
  <div class="panel-head"><span class="px" data-scale="3" data-color="yellow">Turniere</span></div>
  <div id="tournaments-live"></div>
</section>

<section class="panel quiet" id="champion-area" hidden>
  <div class="panel-head"><span class="px" data-scale="3" data-color="yellow">Champion lernt mit</span>
    <div class="chips" id="champion-chips"></div></div>
  <div class="ranked" id="champion-sources"></div>
</section>

<section class="panel quiet">
    <div class="panel-head"><span class="px" data-scale="3" data-color="yellow">Öffentliche Partys</span></div>
    <div class="scroll"><table id="rooms" hidden>
      <thead><tr>
        <th><span class="px" data-scale="2">Art</span></th>
        <th><span class="px" data-scale="2">Von</span></th>
        <th><span class="px" data-scale="2">Spieler</span></th>
        <th><span class="px" data-scale="2">Code</span></th>
      </tr></thead>
      <tbody id="rooms-body"></tbody>
    </table></div>
    <div class="empty" id="rooms-empty"><span class="px" data-scale="2">Gerade wartet keine öffentliche Party.</span></div>
</section>

<section class="panel">
  <div class="panel-head"><span class="px" data-scale="3" data-color="yellow">Verlauf</span>
    <div class="chips" id="chips"></div></div>
  <div class="grid-2">
    <div>
      <div class="panel-head"><span class="px" data-scale="2" data-color="white">So enden die Kämpfe</span></div>
      <div class="ranked" id="outcomes"></div>
    </div>
    <div>
      <div class="panel-head"><span class="px" data-scale="2" data-color="white">Meiste Siege</span></div>
      <div class="ranked" id="leaders"></div>
    </div>
  </div>
  <div class="panel-head" style="margin-top:22px"><span class="px" data-scale="2" data-color="white">Letzte Kämpfe</span></div>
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
  <div class="empty" id="history-empty"><span class="px" data-scale="2">Noch keine Kämpfe.</span></div>
</section>

<section class="panel quiet" id="tournament-history-area" hidden>
  <div class="panel-head"><span class="px" data-scale="3" data-color="yellow">Beendete Turniere</span></div>
  <div id="tournament-history"></div>
</section>

<footer><span class="px" data-scale="2" data-color="slate">__TITLE__ - Informatik-Projekt 2026</span></footer>
</div>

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

// Spielerfarben aus dem Spiel -> Farben der Seite (shared/player_colors.py)
const PLAYER = {blau: "blue", rot: "red", gruen: "green", gelb: "yellow", orange: "orange", weiss: "white",
                grau: "grey", braun: "brown"};
const REASONS = {KO: "K.O.", PUNKTE: "Punkte", AUFGABE: "Aufgabe", "DOPPEL-KO": "Doppel-K.O."};
const PHASES = {INTRO: "Gleich geht es los", ROUND_BREAK: "Rundenpause", MATCH_OVER: "Vorbei"};
let excitement = 0.15;          // wie unruhig das Publikum ist (mehr bei laufenden Kämpfen)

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

function cell(text, color) {
  const td = el("td");
  td.append(px(text, 2, color));
  return td;
}

function swatch(color, cls) {
  const box = el("i", cls || "dot");
  box.style.background = COLORS[PLAYER[color]] || COLORS.white;
  return box;
}

function uptime(seconds) {
  if (seconds < 60) return seconds + " s";
  if (seconds < 3600) return Math.floor(seconds / 60) + " min";
  if (seconds < 86400) return Math.floor(seconds / 3600) + " h " + Math.floor(seconds % 3600 / 60) + " min";
  return Math.floor(seconds / 86400) + " T " + Math.floor(seconds % 86400 / 3600) + " h";
}

function clock(seconds) {
  return Math.floor(seconds / 60) + ":" + String(seconds % 60).padStart(2, "0");
}

function title(match) {
  if (match.mode === "tournament") return "Turnier " + match.code + (match.round_name ? " - " + match.round_name : "");
  return "Duell " + match.code;
}

// --------------------------------------------------------------- Tooltip
const tooltip = document.getElementById("tooltip");
function showTip(event, lines) {
  tooltip.replaceChildren(...lines.map(([text, color]) => { const d = el("div"); d.append(px(text, 2, color || "white")); return d; }));
  tooltip.style.display = "block";
  const x = Math.min(event.clientX + 14, innerWidth - tooltip.offsetWidth - 8);
  const y = Math.max(8, event.clientY - tooltip.offsetHeight - 12);
  tooltip.style.left = x + "px"; tooltip.style.top = y + "px";
}
function hideTip() { tooltip.style.display = "none"; }
function hoverTip(element, lines) {
  element.addEventListener("mousemove", event => showTip(event, lines()));
  element.addEventListener("mouseleave", hideTip);
}

// --------------------------------------------------------------- Publikum (Hintergrund)
// Wie in der Halle des Spiels (client/render/ring.py): Reihen aus Köpfen und Schultern in drei
// Tönen, zwei Scheinwerferkegel im Schachbrett-Raster, ab und zu ein Blitzlicht.
const crowd = document.getElementById("crowd");
const ctx = crowd.getContext("2d");
const PIXEL = 4;
let people = [], hall = null, flashes = [], frame = 0;
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

function seeded(seed) { return () => (seed = (seed * 16807) % 2147483647) / 2147483647; }

function buildCrowd() {
  const w = Math.max(80, Math.ceil(innerWidth / PIXEL)), h = Math.max(60, Math.ceil(innerHeight / PIXEL));
  crowd.width = w; crowd.height = h;
  hall = document.createElement("canvas"); hall.width = w; hall.height = h;
  const g = hall.getContext("2d");
  g.fillStyle = COLORS.night; g.fillRect(0, 0, w, h);
  g.fillStyle = COLORS.purple;
  for (const apex of [w * 0.22, w * 0.78]) {          // Scheinwerferkegel
    const spread = w * 0.2, bottom = h * 0.62;
    for (let y = 0; y < bottom; y++) {
      const half = spread * y / bottom;
      for (let x = Math.ceil(apex - half); x < apex + half; x++) if ((x + y) % 2 === 0) g.fillRect(x, y, 1, 1);
    }
  }
  const random = seeded(7);
  people = [];
  const tones = [COLORS.slate, COLORS.purple, COLORS.black];
  let row = 0;
  for (let base = Math.round(h * 0.42); base < h + 24; base += 12, row++) {
    let x = Math.floor(random() * 7);
    while (x < w + 8) {
      people.push({x, y: base + Math.floor(random() * 5) - 2, color: tones[row % 3], r: 3 + Math.floor(random() * 3), row});
      x += 9 + Math.floor(random() * 5);
    }
  }
}

function drawCrowd() {
  try { paintCrowd(); } catch (error) { /* der Hintergrund darf nie die Daten blockieren */ }
}

function paintCrowd() {
  if (!hall || !hall.width) return;
  ctx.drawImage(hall, 0, 0);
  for (const p of people) {
    let jump = 0;
    if (!still && (p.x + p.row * 5) % 3 === 0) jump = Math.floor(Math.abs(Math.sin(frame * 0.4 + p.x)) * 3 * excitement);
    const y = p.y - jump;
    ctx.fillStyle = p.color;
    ctx.fillRect(p.x - p.r - 1, y + p.r, p.r * 2 + 3, 20);          // Schultern
    for (let dy = -p.r; dy <= p.r; dy++) {                          // Kopf (Pixel-Kreis)
      const dx = Math.floor(Math.sqrt(p.r * p.r - dy * dy));
      ctx.fillRect(p.x - dx, y + dy, dx * 2 + 1, 1);
    }
  }
  if (!still && Math.random() < 0.05 + 0.4 * excitement) {
    flashes.push({x: Math.floor(Math.random() * crowd.width), y: Math.floor(crowd.height * (0.4 + Math.random() * 0.5)), life: 3});
  }
  for (const f of flashes) {
    ctx.fillStyle = COLORS.white; ctx.fillRect(f.x, f.y, 1, 1);
    if (f.life > 1) { ctx.fillStyle = COLORS.yellow; ctx.fillRect(f.x - 1, f.y, 3, 1); ctx.fillRect(f.x, f.y - 1, 1, 3); ctx.fillStyle = COLORS.white; ctx.fillRect(f.x, f.y, 1, 1); }
    f.life--;
  }
  flashes = flashes.filter(f => f.life > 0);
  frame++;
}

// --------------------------------------------------------------- Grafiken
function spark(svg, values, color) {
  const w = svg.clientWidth || 200, h = svg.clientHeight || 26;
  svg.setAttribute("viewBox", "0 0 " + w + " " + h);
  svg.replaceChildren();
  if (values.length < 2) return;
  const max = Math.max(1, ...values);
  const pts = values.map((v, i) => [i * (w - 6) / (values.length - 1) + 1, h - 3 - v / max * (h - 8)]);
  const line = document.createElementNS(NS, "polyline");
  line.setAttribute("points", pts.map(p => p.join(",")).join(" "));
  line.setAttribute("fill", "none"); line.setAttribute("stroke", color); line.setAttribute("stroke-width", "2");
  line.setAttribute("stroke-linejoin", "round");
  const last = pts[pts.length - 1];
  const dot = document.createElementNS(NS, "circle");
  dot.setAttribute("cx", last[0]); dot.setAttribute("cy", last[1]); dot.setAttribute("r", "3");
  dot.setAttribute("fill", color); dot.setAttribute("stroke", COLORS.black); dot.setAttribute("stroke-width", "2");
  svg.append(line, dot);
}

let timeline = [], lastChart = "";
function niceMax(value) { return value <= 4 ? 4 : value <= 10 ? 10 : Math.ceil(value / 5) * 5; }

// Aktivität der letzten Stunde: eine Linie (Spieler online), Fläche darunter, Hover mit Fadenkreuz.
function activityChart() {
  const box = document.getElementById("activity");
  const empty = timeline.length < 2;
  document.getElementById("activity-empty").hidden = !empty;
  box.hidden = empty;
  if (empty) return;
  const w = box.clientWidth, h = box.clientHeight, left = 34, bottom = 22, top = 8, right = 10;
  const max = niceMax(Math.max(...timeline.map(p => p.players)));
  const x = i => left + i * (w - left - right) / (timeline.length - 1);
  const y = v => top + (1 - v / max) * (h - top - bottom);
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 " + w + " " + h);
  const add = (tag, attrs) => { const n = document.createElementNS(NS, tag); for (const k in attrs) n.setAttribute(k, attrs[k]); svg.append(n); return n; };
  for (const v of [0, max / 2, max]) add("line", {x1: left, x2: w - right, y1: y(v), y2: y(v), stroke: COLORS.purple, "stroke-width": 1});
  const pts = timeline.map((p, i) => x(i) + "," + y(p.players));
  add("polygon", {points: x(0) + "," + y(0) + " " + pts.join(" ") + " " + x(timeline.length - 1) + "," + y(0), fill: COLORS.yellow, "fill-opacity": .14});
  add("polyline", {points: pts.join(" "), fill: "none", stroke: COLORS.yellow, "stroke-width": 2, "stroke-linejoin": "round"});
  const last = timeline.length - 1;
  add("circle", {cx: x(last), cy: y(timeline[last].players), r: 4, fill: COLORS.yellow, stroke: COLORS.black, "stroke-width": 2});
  const cross = add("line", {y1: top, y2: h - bottom, stroke: COLORS.grey, "stroke-width": 1, visibility: "hidden"});
  const marker = add("circle", {r: 4, fill: COLORS.white, stroke: COLORS.black, "stroke-width": 2, visibility: "hidden"});
  const hit = add("rect", {x: left, y: 0, width: w - left - right, height: h, fill: "transparent"});
  hit.addEventListener("mousemove", event => {
    const rect = box.getBoundingClientRect();
    const i = Math.max(0, Math.min(last, Math.round((event.clientX - rect.left - left) / (w - left - right) * last)));
    const p = timeline[i];
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
    marker.setAttribute("cx", x(i)); marker.setAttribute("cy", y(p.players)); marker.setAttribute("visibility", "visible");
    showTip(event, [[p.time, "grey"], [p.players + " Spieler online"], [p.fights + (p.fights === 1 ? " Kampf" : " Kämpfe") + " live", "grey"]]);
  });
  hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); marker.setAttribute("visibility", "hidden"); hideTip(); });
  const axis = (text, style) => { const a = el("div", "axis"); Object.assign(a.style, style); a.append(px(text, 2, "grey")); return a; };
  box.replaceChildren(svg,
    axis(String(max), {left: "0px", top: (y(max) - 9) + "px"}), axis("0", {left: "0px", top: (y(0) - 9) + "px"}),
    axis(timeline[0].time, {left: left + "px", bottom: "0px"}), axis(timeline[last].time, {right: right + "px", bottom: "0px"}));
}

// Sortierte Balken in EINER Farbe (Teil vom Ganzen / Rangliste) – Werte stehen daneben.
function rankedBars(container, rows, emptyText) {
  if (!rows.length) { container.replaceChildren(px(emptyText, 2, "grey")); return; }
  const max = Math.max(1, ...rows.map(r => r.value));
  container.replaceChildren(...rows.map(r => {
    const row = el("div", "rank-row");
    const name = el("div", "rank-name");
    if (r.color) name.append(swatch(r.color));
    name.append(px(r.label, 2, "white"));
    const track = el("div", "track"); const fill = el("i"); fill.style.width = (100 * r.value / max) + "%"; track.append(fill);
    row.append(name, track, px(r.text, 2, "grey"));
    hoverTip(row, () => r.tip);
    return row;
  }));
}

function showOutcomes(outcomes) {
  const total = Object.values(outcomes).reduce((a, b) => a + b, 0);
  const rows = Object.entries(outcomes).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]).map(([key, n]) => {
    const share = Math.round(100 * n / total);
    return {label: REASONS[key] || key, value: n, text: n + " - " + share + "%",
            tip: [[REASONS[key] || key, "yellow"], [n + " von " + total + " Kämpfen"], [share + "%", "grey"]]};
  });
  rankedBars(document.getElementById("outcomes"), rows, "Noch keine Kämpfe");
}

function showLeaders(leaders) {
  rankedBars(document.getElementById("leaders"), leaders.map((l, i) => ({
    label: (i + 1) + ". " + l.name, color: l.color, value: l.wins,
    text: l.wins + (l.wins === 1 ? " Sieg" : " Siege"),
    tip: [[l.name, "yellow"], [l.wins + " Siege in " + l.fights + " Kämpfen"],
          [Math.round(100 * l.wins / l.fights) + "% gewonnen", "grey"]]})), "Noch niemand hat gewonnen");
}

// --------------------------------------------------------------- Live-Kämpfe
const liveCards = new Map();

function liveCard(match) {
  const card = el("div", "live-card");
  const head = el("div", "live-head");
  const time = px("", 2, "white");
  head.append(px(title(match), 2, "yellow"), time);
  card.append(head);
  const fighters = [0, 1].map(index => {
    const row = el("div", "fighter");
    const box = el("div", "swatch");
    const right = el("div");
    const top = el("div", "fighter-name");
    const hits = px("", 2, "grey");
    top.append(px(match.names[index], 2, PLAYER[match.colors[index]] || "white"), hits);
    const hp = el("div", "bar"); const hpFill = el("i"); hp.append(hpFill);
    const stamina = el("div", "bar small"); const staminaFill = el("i"); stamina.append(staminaFill);
    right.append(top, hp, stamina);
    row.append(box, right);
    card.append(row);
    return {box, hits, hpFill, staminaFill};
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
    fighter.box.style.background = COLORS[PLAYER[match.colors[index]]] || COLORS.white;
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
  const names = {1: "Finale", 2: "Halbfinale", 4: "Viertelfinale", 8: "Achtelfinale"};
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

function tournamentPanel(tournament) {
  const panel = el("div", "tournament");
  const head = el("div", "t-head");
  const finished = tournament.state === "finished";
  const state = finished ? "Sieger: " + (tournament.champion || "-") : "Läuft - " + tournament.players.length + " Spieler";
  head.append(px("Turnier " + tournament.code + (tournament.time ? " - " + tournament.time : ""), 2, "yellow"),
              px(state, 2, finished ? (PLAYER[(tournament.colors || {})[tournament.champion]] || "green") : "green"));
  panel.append(head, bracket(tournament));
  return panel;
}

let lastTournaments = "";
function showTournaments(live, done) {
  const text = JSON.stringify([live, done]);
  if (text === lastTournaments) return;
  lastTournaments = text;
  document.getElementById("tournaments-live").replaceChildren(...live.map(t => tournamentPanel(t)));
  document.getElementById("tournaments-area").hidden = live.length === 0;
  document.getElementById("tournament-history").replaceChildren(...done.map(t => tournamentPanel(t)));
  document.getElementById("tournament-history-area").hidden = done.length === 0;
}

// --------------------------------------------------------------- Verlauf
const opened = new Set();
let lastHistory = "";

// Gegenüberstellung: Balken von der Mitte nach außen, jeweils in der Spielerfarbe des Boxers.
function duelStats(entry) {
  const grid = el("div", "duel-stats");
  const head = el("div", "stat-row names");
  const nameA = el("div", "num a"); nameA.append(swatch(entry.colors[0]), px(entry.names[0], 2, "white"));
  const nameB = el("div", "num b"); nameB.append(swatch(entry.colors[1]), px(entry.names[1], 2, "white"));
  head.append(nameA, nameB);
  grid.append(head);
  const rows = [["Treffer", "landed"], ["Schläge", "thrown"], ["Trefferquote", "accuracy", "%"],
                ["Schaden", "damage"], ["Konter", "counters"], ["Geblockt", "blocks"],
                ["Ausgewichen", "dodges"], ["Leben am Ende", "hp"]];
  rows.forEach(([label, key, unit]) => {
    const a = entry.stats[0][key], b = entry.stats[1][key], max = Math.max(1, a, b);
    const bar = (value, index, cls) => {
      const d = el("div", cls); d.style.width = (100 * value / max) + "%"; d.style.minWidth = value ? "4px" : "0";
      d.style.background = COLORS[PLAYER[entry.colors[index]]] || COLORS.white;
      d.style.borderRadius = index === 0 ? "4px 0 0 4px" : "0 4px 4px 0";
      return d;
    };
    const left = el("div", "num a"); left.append(px(a + (unit || ""), 2, "white"));
    const right = el("div", "num b"); right.append(px(b + (unit || ""), 2, "white"));
    const name = el("div", "label"); name.append(px(label, 2, "grey"));
    const row = el("div", "stat-row");
    row.append(left, bar(a, 0, "left-bar"), name, bar(b, 1, "right-bar"), right);   // 1 = rechter Boxer
    hoverTip(row, () => [[label, "yellow"], [entry.names[0] + ": " + a + (unit || "")], [entry.names[1] + ": " + b + (unit || "")]]);
    grid.append(row);
  });
  return grid;
}

function showHistory(history) {
  const text = JSON.stringify(history);
  if (text === lastHistory) return;
  lastHistory = text;
  const rows = [];
  history.forEach(entry => {
    const key = [entry.time, entry.code, entry.names.join("|"), entry.seconds].join("|");
    const row = el("tr", "row");
    row.tabIndex = 0;
    const fight = el("td");
    const vs = el("span", "vs");
    vs.append(swatch(entry.colors[0]), px(entry.names[0], 2, PLAYER[entry.colors[0]]), px("gegen", 2, "grey"),
              swatch(entry.colors[1]), px(entry.names[1], 2, PLAYER[entry.colors[1]]));
    fight.append(vs);
    const draw = entry.winner === null || entry.winner === undefined;
    row.append(cell(entry.time, "grey"),
               cell(entry.mode === "tournament" ? (entry.round_name || "Turnier") : "Duell", entry.mode === "tournament" ? "orange" : "blue"),
               fight, cell(draw ? "Unentschieden" : entry.names[entry.winner], draw ? "grey" : PLAYER[entry.colors[entry.winner]]),
               cell(REASONS[entry.reason] || entry.reason), cell(clock(entry.seconds)));
    const details = el("tr", "details");
    const td = el("td"); td.colSpan = 6; td.append(duelStats(entry)); details.append(td);
    details.hidden = !opened.has(key);
    const toggle = () => { details.hidden = !details.hidden; if (details.hidden) opened.delete(key); else opened.add(key); };
    row.addEventListener("click", toggle);
    row.addEventListener("keydown", event => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); toggle(); } });
    rows.push(row, details);
  });
  document.getElementById("history-body").replaceChildren(...rows);
  document.getElementById("history").hidden = history.length === 0;
  document.getElementById("history-empty").hidden = history.length > 0;
}

// Champion-Training: woher die gelernten Kämpfe stammen (einfarbige Balken) + Kennzahlen
let lastChampion = "";
function showChampion(champion) {
  const area = document.getElementById("champion-area");
  if (!champion || !champion.training) { area.hidden = true; return; }
  area.hidden = false;
  const text = JSON.stringify(champion);
  if (text === lastChampion) return;
  lastChampion = text;
  const strength = champion.strength === null || champion.strength === undefined ? "-" : Math.round(100 * champion.strength) + "%";
  const chips = [["V" + (champion.version || 0), "Version"], [champion.learned || 0, "gelernte Kämpfe"],
                 [strength, "Stärke"]];
  if (champion.waiting) chips.push([champion.waiting, "warten"]);
  document.getElementById("champion-chips").replaceChildren(...chips.map(([value, label]) => {
    const c = el("span", "chip"); c.append(px(value, 2, "white"), px(label, 2, "grey")); return c; }));
  const names = {duel: "Duelle", tournament: "Turniere", ki: "Gegen die KI"};
  const sources = champion.sources || {};
  const total = Object.values(sources).reduce((a, b) => a + b, 0);
  const rows = Object.entries(names).map(([key, label]) => ({label, value: sources[key] || 0,
    text: String(sources[key] || 0), tip: [[label, "yellow"], [(sources[key] || 0) + " von " + total + " gelernten Kämpfen"]]}))
    .filter(r => r.value > 0).sort((a, b) => b.value - a.value);
  rankedBars(document.getElementById("champion-sources"), rows, "Noch keine Kämpfe gelernt.");
}

function showChips(stats) {
  const rate = stats.matches_played ? Math.round(100 * stats.knockouts / stats.matches_played) + "%" : "-";
  const chips = [[stats.matches_played, "Kämpfe"], [rate, "K.O.-Quote"], [stats.tournaments_finished, "Turniere"],
                 [stats.peak_players, "Rekord online"]];
  const box = document.getElementById("chips");
  if (box.dataset.shown === JSON.stringify(chips)) return;
  box.dataset.shown = JSON.stringify(chips);
  box.replaceChildren(...chips.map(([value, label]) => { const c = el("span", "chip"); c.append(px(value, 2, "white"), px(label, 2, "grey")); return c; }));
}

// --------------------------------------------------------------- alles zusammen
function show(stats) {
  for (const key of ["players_online", "matches_running", "duels", "tournaments"]) setText(document.getElementById(key), stats[key]);
  const publicDuels = stats.public_rooms.filter(r => r.mode !== "tournament").length;
  setText(document.getElementById("duels-sub"), publicDuels + " öffentlich wartend");
  const running = stats.tournaments_running;
  setText(document.getElementById("tournaments-sub"), running + (running === 1 ? " läuft gerade" : " laufen gerade"));
  setText(document.getElementById("uptime"), "Online seit " + uptime(stats.uptime_seconds));
  // Schafft der Server seinen 60-Hz-Takt? (max. Verspätung eines Ticks in den letzten 10 s)
  const timing = stats.server_timing || {};
  const late = timing.late_max_ms || 0;
  const timingEl = document.getElementById("timing");
  timingEl.dataset.color = late > 50 ? "red" : late > 20 ? "orange" : "green";
  timingEl.dataset.shown = "";
  setText(timingEl, "Takt " + (late > 50 ? "verzögert" : "pünktlich") + " (max " + Math.round(late) + " ms) - CPU "
          + (timing.cpu_percent || 0) + "%");
  timeline = (stats.timeline || []).concat([{time: "Jetzt", players: stats.players_online, fights: stats.matches_running}]);
  spark(document.getElementById("spark-players"), timeline.map(p => p.players), COLORS.yellow);
  spark(document.getElementById("spark-fights"), timeline.map(p => p.fights), COLORS.yellow);
  const chartKey = JSON.stringify(timeline) + innerWidth;
  if (chartKey !== lastChart) { lastChart = chartKey; activityChart(); }   // nur bei neuen Daten neu zeichnen
  const body = document.getElementById("rooms-body");
  body.replaceChildren(...stats.public_rooms.map(room => {
    const row = el("tr");
    row.append(cell(room.mode === "tournament" ? "Turnier" : "Duell", room.mode === "tournament" ? "orange" : "blue"),
               cell(room.host), cell(room.players + "/" + room.size), cell(room.code, "yellow"));
    return row;
  }));
  document.getElementById("rooms").hidden = stats.public_rooms.length === 0;
  document.getElementById("rooms-empty").hidden = stats.public_rooms.length > 0;
  showLive(stats.live_matches || []);
  showTournaments(stats.live_tournaments || [], stats.tournament_history || []);
  showHistory(stats.history || []);
  showOutcomes(stats.outcomes || {});
  showLeaders(stats.leaders || []);
  showChips(stats);
  showChampion(stats.champion);
  excitement = Math.min(1, 0.15 + 0.3 * (stats.live_matches || []).length);
}

function setStatus(online) {
  document.getElementById("status").className = online ? "status" : "status off";
  setText(document.getElementById("status-text"), online ? "Server ist online" : "Keine Verbindung");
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

async function loadDownload() {
  try {
    const info = await (await fetch("/api/version", {cache: "no-store"})).json();
    if (!info.download) return;
    const megabytes = (info.download.size / 1024 / 1024).toFixed(1).replace(".", ",");
    setText(document.getElementById("download-info"), "Windows " + info.download.version + " - " + megabytes + " MB");
    document.getElementById("download-link").hidden = false;
  } catch (error) { /* ohne Download-Angebot einfach nichts anzeigen */ }
}

document.querySelectorAll(".px").forEach(element => setText(element, element.textContent));
refresh();
loadDownload();
setInterval(refresh, 1000);
try { buildCrowd(); } catch (error) { /* ohne Hintergrund geht es auch */ }
drawCrowd();
addEventListener("resize", () => { try { buildCrowd(); } catch (error) {} drawCrowd(); activityChart(); });
if (!still) setInterval(drawCrowd, 110);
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
