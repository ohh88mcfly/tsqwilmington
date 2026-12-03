#!/usr/bin/env python3
"""
Build the Trolley Square outline tool: a single self-contained HTML file Stephy can
open straight from disk (no server, no internet needed except map tiles).

It lets him draw the exact boundary of the area that matters, shows the 32 existing
venues live so he can see what his outline includes, and prints the coordinates to
paste back.

Run:  python3 tools/build-outline-tool.py
Out:  tools/outline-area.html
"""
import json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
venues = json.loads((ROOT / "venues.json").read_text())
leaflet_css = (ROOT / "vendor" / "leaflet.css").read_text()
leaflet_js = (ROOT / "vendor" / "leaflet.js").read_text()
dots = [{"n": v["name"], "a": v["lat"], "o": v["lon"]} for v in venues]

HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=5">
<meta name="robots" content="noindex,nofollow">   <!-- dev tool, keep out of search -->
<title>Trolley Square — outline the area</title>
<style>__LEAFLET_CSS__
  :root{--ink:#141418;--ink2:#585862;--line:#E4E4E8;--brand:#1B3A5B;--accent:#B45309}
  *{box-sizing:border-box}
  html,body{margin:0;height:100%;font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;color:var(--ink)}
  #wrap{display:flex;flex-direction:column;height:100%}
  header{padding:12px 16px;border-bottom:1px solid var(--line);background:#fff;z-index:1000}
  h1{margin:0 0 3px;font-size:16px;letter-spacing:-.01em}
  .sub{color:var(--ink2);font-size:13.5px}
  .sub b{color:var(--ink)}
  #map{flex:1;min-height:220px;background:#F1F1F3}
  #bar{padding:11px 16px;border-top:1px solid var(--line);background:#fff;
       display:flex;flex-wrap:wrap;gap:8px;align-items:center;z-index:1000}
  button{font:inherit;font-size:15px;padding:12px 16px;min-height:44px;border:1px solid var(--line);
         background:#fff;color:var(--ink);border-radius:9px;cursor:pointer;-webkit-tap-highlight-color:transparent}
  button:hover{background:#FAFAFB}
  button.p{background:var(--brand);border-color:var(--brand);color:#fff}
  button.p:hover{background:#15304a}
  button:disabled{opacity:.4;cursor:default}
  #stat{font-size:13.5px;color:var(--ink2);margin-left:auto}
  @media (max-width:560px){
    header{padding:10px 12px}
    h1{font-size:15px}
    .sub{font-size:12.5px}
    #bar{gap:7px;padding:10px 12px}
    #bar button{flex:1 1 calc(50% - 4px);padding:12px 8px;font-size:14.5px}
    #stat{flex:1 1 100%;margin:2px 0 0;text-align:center}
    textarea{height:150px}
  }
  #stat b{color:var(--ink)}
  #out{display:none;padding:0 16px 16px;background:#fff}
  #out.on{display:block}
  textarea{width:100%;height:112px;font:12.5px/1.5 ui-monospace,SFMono-Regular,Menlo,monospace;
           padding:10px;border:1px solid var(--line);border-radius:8px;resize:vertical;color:var(--ink)}
  /* 13px dot, but a 34px invisible hit area so a thumb can grab a corner */
  .vd{background:#fff;border:2px solid #fff;border-radius:50%;width:13px;height:13px;
      box-shadow:0 1px 4px rgba(0,0,0,.4);cursor:pointer;position:relative}
  .vd::after{content:'';position:absolute;left:-11px;top:-11px;width:34px;height:34px}
  .vd.first{background:var(--accent)}
  .vlabel{background:rgba(255,255,255,.92);border:0;box-shadow:0 1px 3px rgba(0,0,0,.25);
          font:600 11px/1.3 -apple-system,sans-serif;color:var(--ink);padding:2px 5px;border-radius:4px}
  .hint{background:rgba(20,20,24,.88);color:#fff;border:0;font:12px/1.4 -apple-system,sans-serif;padding:5px 8px;border-radius:5px}
  .leaflet-popup-content{font-size:13px;margin:9px 12px}
</style>
</head>
<body>
<div id="wrap">
  <header>
    <h1>Trolley Square — outline the area to cover</h1>
    <div class="sub">Tap the map to drop corners. Tap the <b>orange</b> first corner (or <b>Finish shape</b>) to close it. Blue dots are the 32 current venues — <b>tap one for its name</b>.</div>
  </header>
  <div id="map"></div>
  <div id="bar">
    <button id="finish" class="p" disabled>Finish shape</button>
    <button id="undo" disabled>Undo last corner</button>
    <button id="clear" disabled>Start over</button>
    <button id="copy" class="p" disabled>Copy coordinates</button>
    <span id="stat">0 corners</span>
  </div>
  <div id="out">
    <p style="font-size:13.5px;color:var(--ink2);margin:4px 0 8px">
      Paste this back into the chat — it is the boundary plus the venues it contains.</p>
    <textarea id="ta" readonly spellcheck="false"></textarea>
  </div>
</div>
<script>__LEAFLET_JS__</script>
<script>
var VENUES = __VENUES__;
var HOME = [39.7555, -75.5655];

var map = L.map('map', { zoomControl: true, attributionControl: true }).setView(HOME, 16);
// open showing every venue, so nothing relevant starts off-screen (they span ~3km)
var all = L.latLngBounds(VENUES.map(function (v) { return [v.a, v.o]; }));
map.fitBounds(all, { padding: [40, 40] });
L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {
  maxZoom: 19, attribution: 'Tiles &copy; Esri &mdash; Source: Esri, HERE, Garmin, &copy; OpenStreetMap contributors'
}).addTo(map);

// existing venues, so he can see what a boundary would include
VENUES.forEach(function (v) {
  L.circleMarker([v.a, v.o], { radius: 5, color: '#fff', weight: 2, fillColor: '#1B3A5B', fillOpacity: 1 })
    .bindTooltip(v.n, { direction: 'top', className: 'vlabel', offset: [0, -6] })
    .addTo(map);
});

var pts = [], markers = [], poly = null, closedShape = false;

function redraw() {
  if (poly) { map.removeLayer(poly); poly = null; }
  if (pts.length >= 2) {
    var style = closedShape ? { color: '#B45309', weight: 2.5, fillColor: '#B45309', fillOpacity: .18 }
                       : { color: '#B45309', weight: 2, dashArray: '5,5', fill: false };
    poly = L.polygon(pts, style).addTo(map);
  }
  markers.forEach(function (m, i) { m.setIcon(L.divIcon({
    className: '', html: '<div class="vd' + (i === 0 ? ' first' : '') + '"></div>',
    iconSize: [13, 13], iconAnchor: [6.5, 6.5] })); });
  document.getElementById('stat').innerHTML = closedShape
    ? '<b>' + pts.length + '</b> corners &middot; <b>' + inside().length + '</b> of ' + VENUES.length + ' venues inside'
    : '<b>' + pts.length + '</b> corner' + (pts.length === 1 ? '' : 's');
  document.getElementById('finish').disabled = pts.length < 3 || closedShape;
  document.getElementById('undo').disabled = !pts.length || closedShape;
  document.getElementById('clear').disabled = !pts.length;
  document.getElementById('copy').disabled = !closedShape;
}

function inside() {
  if (!closedShape) return [];
  return VENUES.filter(function (v) { return pip(v.a, v.o, pts); });
}
// ray casting
function pip(y, x, p) {
  var c = false;
  for (var i = 0, j = p.length - 1; i < p.length; j = i++) {
    var yi = p[i][0], xi = p[i][1], yj = p[j][0], xj = p[j][1];
    if (((yi > y) !== (yj > y)) && (x < (xj - xi) * (y - yi) / (yj - yi) + xi)) c = !c;
  }
  return c;
}
function bbox() {
  var ys = pts.map(function (p) { return p[0]; }), xs = pts.map(function (p) { return p[1]; });
  return { north: Math.max.apply(null, ys), south: Math.min.apply(null, ys),
           west: Math.min.apply(null, xs), east: Math.max.apply(null, xs) };
}
function area() {
  var R = 6371000, t = 0;
  for (var i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    t += (pts[j][1] * Math.PI / 180 - pts[i][1] * Math.PI / 180) *
         (2 + Math.sin(pts[i][0] * Math.PI / 180) + Math.sin(pts[j][0] * Math.PI / 180));
  }
  return Math.abs(t * R * R / 2);
}

map.on('click', function (e) {
  if (closedShape) return;
  pts.push([e.latlng.lat, e.latlng.lng]);
  var m = L.marker(e.latlng, { draggable: true, icon: L.divIcon({
    className: '', html: '<div class="vd' + (pts.length === 1 ? ' first' : '') + '"></div>',
    iconSize: [13, 13], iconAnchor: [6.5, 6.5] }) }).addTo(map);
  var idx = pts.length - 1;
  m.on('drag', function (ev) { pts[idx] = [ev.latlng.lat, ev.latlng.lng]; redraw(); });
  m.on('click', function (ev) { L.DomEvent.stopPropagation(ev); if (idx === 0 && pts.length >= 3) closeIt(); });
  markers.push(m);
  redraw();
});
function closeIt() { closedShape = true; redraw(); build(); }
function build() {
  var b = bbox(), ins = inside();
  var data = {
    area: 'Trolley Square — outlined by Stephy',
    polygon: pts.map(function (p) { return [+p[0].toFixed(6), +p[1].toFixed(6)]; }),
    bbox: { north: +b.north.toFixed(6), south: +b.south.toFixed(6),
            west: +b.west.toFixed(6), east: +b.east.toFixed(6) },
    approx_acres: +(area() / 4046.86).toFixed(2),
    venues_inside: ins.length, venues_total: VENUES.length,
    inside_names: ins.map(function (v) { return v.n; })
  };
  document.getElementById('ta').value = JSON.stringify(data, null, 1);
  document.getElementById('out').classList.add('on');
}
document.getElementById('finish').onclick = function () { if (pts.length >= 3) closeIt(); };
document.getElementById('undo').onclick = function () {
  if (closedShape || !pts.length) return;
  pts.pop(); var m = markers.pop(); if (m) map.removeLayer(m); redraw();
};
document.getElementById('clear').onclick = function () {
  markers.forEach(function (m) { map.removeLayer(m); });
  markers = []; pts = []; closedShape = false;
  document.getElementById('out').classList.remove('on');
  document.getElementById('ta').value = '';
  redraw();
};
document.getElementById('copy').onclick = function () {
  var t = document.getElementById('ta');
  t.select(); t.setSelectionRange(0, 99999);
  try { navigator.clipboard.writeText(t.value); } catch (e) {}
  try { document.execCommand('copy'); } catch (e) {}
  this.textContent = 'Copied';
  var b = this; setTimeout(function () { b.textContent = 'Copy coordinates'; }, 1500);
};
redraw();
</script>
</body>
</html>
"""

html = (HTML.replace("__LEAFLET_CSS__", leaflet_css)
            .replace("__LEAFLET_JS__", leaflet_js)
            .replace("__VENUES__", json.dumps(dots, separators=(",", ":"))))
out = ROOT / "outline.html"
out.write_text(html)
print(f"wrote {out}  ({len(html):,} bytes, {len(dots)} venues inlined)")
