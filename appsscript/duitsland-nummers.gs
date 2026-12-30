/**
 * Nummers voor de Duitse sheets (Megasheet_DE, Brandweer DE, Ambulance DE).
 *
 * De soort-kolom (O, in de nieuwe indeling L) zegt wat een rij is, de nummerkolom (P, nieuw M) krijgt het nummer <dienst>-<deelstaat>-<locatie>[/<voertuig>]:
 *   Locatie / Location  ->  THW-HH-12      FW-HH-12      RD-BE-3
 *   Voertuig / Vehicle  ->  THW-HH-12/4    FW-HH-12/4    RD-BE-3/1
 *   -  of leeg          ->  geen nummer
 *
 * Dienst: Brandweer DE = FW, Ambulance DE = RD (SHEET_CODES); Megasheet_DE per tabblad (TAB_CODES).
 * Deelstaat: Brandweer DE / Ambulance DE = de tabbladnaam (HH, BE, ...). Megasheet_DE: uit de coördinaten van de
 * locatie (kolom K) en de grenzen in DEELSTATEN_URL (GitHub). Er komt niets extra's in de sheet: de deelstaat staat
 * alleen in het nummer. Locatie zonder coördinaten = geen nummer (wordt gemeld). Voertuigen volgen hun locatie.
 *
 * Regels:
 * - Een bestaand nummer verandert nooit (ook niet als de coördinaten later worden aangepast).
 *   Een nieuw voertuig tussen 3 en 4 krijgt het volgende vrije nummer (bijv. 7).
 * - Een nummer wordt nooit hergebruikt, ook niet na verwijderen (het hoogste ooit uitgegeven nummer wordt bewaard).
 * - Dubbele nummers (bijv. door een gekopieerde rij): de bovenste houdt het nummer, de rest krijgt een nieuw nummer.
 * - Staat er in kolom P iets wat geen nummer is (bijv. een afkortingenlijst), dan blijft dat staan en wordt het gemeld.
 * - Megasheet_DE: bestaande ID's in kolom L (POST-026, VEH-003-POST-026) zijn het startpunt.
 *
 * Installeren: Extensies > Apps Script, dit bestand plakken, opslaan, dan één keer de functie `installeer` uitvoeren
 * (vraagt toestemming), of in de sheet HVBNL > Installeren. Alleen plakken is niet genoeg: zonder installeer gebeurt er
 * niets. Controleren: HVBNL > Status automatisch nummeren. Daarna werkt het bij elke wijziging en elke 15 minuten, en staat er een menu "HVBNL".
 * Eerst kijken zonder te wijzigen: voer `menuControle` uit.
 * Broncode: VehicleUpdatesDE/appsscript/duitsland-nummers.gs
 */

// Kolommen verschillen per indeling: oud K coördinaten, L oude POST-/VEH-ID's, O soort, P nummer; nieuw (sinds 27-12-2026,
// Internal Notes en de lege L-N weg) J coördinaten, L soort, M nummer. Per tabblad bepaald door kolommen(): eerst op
// kopnaam, dan op inhoud, en anders op de indeling (staat er een kolom "Internal Notes", dan de oude).
var KOP_NUMMER = 'Nummer';
var OVERSLAAN = ['logSheet', 'Abkürzungen'];
var LOCATIE = ['locatie', 'location'];
var VOERTUIG = ['voertuig', 'vehicle'];
var DEELSTATEN = ['BW', 'BY', 'BE', 'BB', 'HB', 'HH', 'HE', 'MV', 'NI', 'NW', 'RP', 'SL', 'SN', 'ST', 'SH', 'TH'];
// Grenzen van de 16 deelstaten (GeoJSON, properties.code = HH enz.), © OpenStreetMap-bijdragers (ODbL)
var DEELSTATEN_URL = 'https://raw.githubusercontent.com/HulpdienstVoertuigenBeNeLux/VehicleUpdatesDE/main/config/deelstaten.geojson';

// Bestandsnaam -> dienstcode; de deelstaat is dan de tabbladnaam. null = Megasheet_DE: dienst per tabblad
// (TAB_CODES), deelstaat uit de coördinaten.
var SHEET_CODES = { 'Megasheet_DE': null, 'Brandweer DE': 'FW', 'Ambulance DE': 'RD' };
// Megasheet_DE: tabblad -> dienstcode. Een nieuw tabblad zonder code krijgt geen nummers (wordt gemeld).
var TAB_CODES = {
  'Polizei': 'POL', 'BPOL': 'BPOL', 'Wasserrettung': 'WR', 'THW': 'THW', 'Bergrettung': 'BR', 'KMRD': 'KMRD',
  'Krankenhaus': 'KH', 'Küstenwache': 'KW', 'Hubschraubers': 'HUB', 'Leitstellen': 'LS', 'Leitstelle': 'LS',
  'Bahnrettung': 'BAR', 'Schulen': 'SCH'
};
// Brandweer DE / Ambulance DE: tabbladnamen die niet de officiële deelstaatcode zijn
var STAAT_ALIAS = { 'NRW': 'NW' };

function onOpen() {
  SpreadsheetApp.getUi().createMenu('HVBNL')
    .addItem('Nummers bijwerken', 'menuBijwerken')
    .addItem('Controle (niets wijzigen)', 'menuControle')
    .addSeparator()
    .addItem('Installeren (automatisch nummeren aanzetten)', 'installeer')
    .addItem('Status automatisch nummeren', 'menuStatus')
    .addToUi();
}

// Laat zien of de triggers bestaan (zonder triggers gebeurt er niets bij wijzigen en niet elke 15 minuten)
function menuStatus() {
  var t = ScriptApp.getProjectTriggers().map(function (x) { return x.getHandlerFunction(); });
  var ok = t.indexOf('bijEdit') !== -1 && t.indexOf('nummersAlles') !== -1;
  melding(ok ? 'Automatisch nummeren staat aan (bij wijzigen + elke 15 minuten).'
             : 'Automatisch nummeren staat UIT. Kies HVBNL > Installeren.');
}

function installeer() {
  var ss = SpreadsheetApp.getActive();
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (['bijEdit', 'nummersAlles'].indexOf(t.getHandlerFunction()) !== -1) ScriptApp.deleteTrigger(t);
  });
  ScriptApp.newTrigger('bijEdit').forSpreadsheet(ss).onEdit().create();
  ScriptApp.newTrigger('nummersAlles').timeBased().everyMinutes(15).create();
  melding('Geïnstalleerd.\n\n' + samenvatting(nummersAlles()));
}

// Uitkomst in het uitvoeringslogboek én als pop-up in de spreadsheet (die verschijnt in het tabblad van de sheet,
// niet in de Apps Script-editor)
function melding(tekst) {
  console.log(tekst);
  try { SpreadsheetApp.getActive().toast(tekst.slice(0, 250), 'HVBNL-nummers', 15); } catch (e) {}
}

function sheetCode() {
  var naam = SpreadsheetApp.getActive().getName();
  if (!(naam in SHEET_CODES)) throw new Error('Onbekende sheet "' + naam + '": voeg hem toe aan SHEET_CODES');
  return SHEET_CODES[naam];
}

function dataTabs() {
  return SpreadsheetApp.getActive().getSheets().filter(function (s) { return OVERSLAAN.indexOf(s.getName()) === -1; });
}

// Installeerbare trigger: alleen het gewijzigde tabblad
function bijEdit(e) {
  if (!e || !e.range) return;
  var sheet = e.range.getSheet();
  if (OVERSLAAN.indexOf(sheet.getName()) !== -1) return;
  if (e.range.getNumColumns() === 1 && [13, 16].indexOf(e.range.getColumn()) !== -1 &&
      String(e.range.getSheet().getRange(1, e.range.getColumn(), 6, 1).getValues().join('|')).indexOf(KOP_NUMMER) !== -1) return;
  var lock = LockService.getDocumentLock();
  if (!lock.tryLock(20000)) return;
  try { verwerk([sheet], true); } finally { lock.releaseLock(); }
}

function nummersAlles() {
  var lock = LockService.getDocumentLock();
  if (!lock.tryLock(60000)) return [];
  try { return verwerk(dataTabs(), true); } finally { lock.releaseLock(); }
}

function menuBijwerken() {
  melding(samenvatting(nummersAlles()));
}

function menuControle() {
  melding('Controle, er is niets gewijzigd:\n\n' + samenvatting(verwerk(dataTabs(), false)));
}

function samenvatting(resultaten) {
  var regels = resultaten.filter(function (r) { return r.nieuw || r.conflicten.length; }).map(function (r) {
    var s = r.tab + ': ' + r.nieuw + ' nieuw nummer(s)';
    if (r.conflicten.length) s += ', ' + r.conflicten.length + ' melding(en): ' + r.conflicten.slice(0, 5).join('; ');
    return s;
  });
  return regels.length ? regels.join('\n') : 'Alles heeft al een nummer.';
}

function kolommen(waarden, kop) {
  var k = waarden[kop].map(function (c) { return String(c).trim().toLowerCase(); });
  var vind = function (namen) { for (var j = 0; j < k.length; j++) if (namen.indexOf(k[j]) !== -1) return j + 1; return 0; };
  var oud = vind(['internal notes', 'interne opmerking']) > 0;
  var tel = function (test) {
    var n = {};
    for (var r = kop + 1; r < Math.min(waarden.length, kop + 500); r++) {
      for (var j = 8; j < waarden[r].length; j++) {
        var v = String(waarden[r][j]).trim();
        if (v && test(v)) n[j + 1] = (n[j + 1] || 0) + 1;
      }
    }
    var best = 0, bn = 0;
    for (var c in n) if (n[c] > bn) { bn = n[c]; best = Number(c); }
    return best;
  };
  return {
    nummer: vind([KOP_NUMMER.toLowerCase()]) || tel(function (v) { return /^[A-Za-z]+-[A-Za-z]{2}-\d+(\/\d+)?$/.test(v); }) || (oud ? 16 : 13),
    soort: vind(['datatype', 'data type']) || tel(function (v) { return v === '-' || soortVan(v) !== ''; }) || (oud ? 15 : 12),
    coord: vind(['coördinates', 'coordinates', 'coördinaten']) || (oud ? 11 : 10),
    id: tel(function (v) { return /^(POST|VEH)-/.test(v); }) || (oud ? 12 : 0)
  };
}

function soortVan(waarde) {
  var w = String(waarde || '').trim().toLowerCase();
  if (LOCATIE.indexOf(w) !== -1) return 'locatie';
  if (VOERTUIG.indexOf(w) !== -1) return 'voertuig';
  return '';
}

function escapeRe(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

// ---- Deelstaat uit coördinaten ----

var grenzenCache = null;
function grenzen() {
  if (grenzenCache) return grenzenCache;
  var start = Date.now();
  var res = UrlFetchApp.fetch(DEELSTATEN_URL, { muteHttpExceptions: true });
  console.log('Deelstaatgrenzen opgehaald: HTTP ' + res.getResponseCode() + ', ' + (Date.now() - start) + ' ms');
  if (res.getResponseCode() !== 200) throw new Error('Deelstaatgrenzen niet op te halen (HTTP ' + res.getResponseCode() + ')');
  grenzenCache = JSON.parse(res.getContentText()).features.map(function (f) {
    var g = f.geometry;
    return { code: f.properties.code, polys: g.type === 'Polygon' ? [g.coordinates] : g.coordinates };
  });
  return grenzenCache;
}

function inRing(x, y, ring) {
  var c = false;
  for (var i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    var xi = ring[i][0], yi = ring[i][1], xj = ring[j][0], yj = ring[j][1];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) c = !c;
  }
  return c;
}

// Deelstaat bij "lat, lng"; buiten alle grenzen: de dichtstbijzijnde binnen 10 km (kust), anders null
function deelstaatVan(coord) {
  var m = String(coord || '').match(/^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$/);
  if (!m) return null;
  var lat = +m[1], lng = +m[2];
  var lijst = grenzen();
  for (var i = 0; i < lijst.length; i++) {
    for (var p = 0; p < lijst[i].polys.length; p++) {
      var poly = lijst[i].polys[p];
      if (inRing(lng, lat, poly[0]) && !poly.slice(1).some(function (h) { return inRing(lng, lat, h); })) return lijst[i].code;
    }
  }
  var best = null, kx = Math.cos(lat * Math.PI / 180);
  lijst.forEach(function (s) {
    s.polys.forEach(function (poly) {
      var r = poly[0];
      for (var k = 0; k < r.length - 1; k++) {
        var ax = r[k][0], ay = r[k][1], dx = (r[k + 1][0] - ax) * kx, dy = r[k + 1][1] - ay;
        var qx = (lng - ax) * kx, qy = lat - ay, len = dx * dx + dy * dy || 1;
        var t = Math.max(0, Math.min(1, (qx * dx + qy * dy) / len));
        var d = Math.sqrt(Math.pow(qx - t * dx, 2) + Math.pow(qy - t * dy, 2)) * 111;
        if (!best || d < best.d) best = { code: s.code, d: d };
      }
    });
  });
  return best && best.d < 10 ? best.code : null;
}

// ---- Nummeren ----

function leesTab(sheet) {
  var lastRow = sheet.getLastRow();
  if (lastRow < 2) return null;
  var breedte = Math.min(26, sheet.getMaxColumns());
  var waarden = sheet.getRange(1, 1, lastRow, breedte).getValues();
  var kop = -1;
  for (var i = 0; i < Math.min(waarden.length, 6); i++) {
    if (waarden[i].some(function (c) { var t = String(c).trim(); return t === 'Location' || t === 'Photobook'; })) { kop = i; break; }
  }
  if (kop === -1) return null;
  var K = kolommen(waarden, kop);
  var cel = function (r, k) { var v = k && r.length >= k ? r[k - 1] : ''; return String(v === null || v === undefined ? '' : v).trim(); };
  var rijen = [];
  for (var r = kop + 1; r < waarden.length; r++) {
    rijen.push({
      rij: r + 1,
      soort: soortVan(cel(waarden[r], K.soort)),
      p: cel(waarden[r], K.nummer),
      l: cel(waarden[r], K.id),
      coord: cel(waarden[r], K.coord)
    });
  }
  return { sheet: sheet, kop: kop, rijen: rijen, K: K };
}

// Nummert de opgegeven tabbladen. schrijf=false: alleen tellen wat er zou veranderen.
function verwerk(sheets, schrijf) {
  var code = sheetCode();
  var opslag = PropertiesService.getDocumentProperties();
  var resultaten = [];

  sheets.forEach(function (sheet) {
    var stap = 'lezen', start = Date.now();
    try {
      verwerkTab(sheet, code, opslag, schrijf, resultaten, function (s) { stap = s; });
    } catch (e) {
      resultaten.push({ tab: sheet.getName(), nieuw: 0, conflicten: ['FOUT bij ' + stap + ': ' + (e && e.message ? e.message : e)] });
      console.error('Tabblad ' + sheet.getName() + ', stap ' + stap + ': ' + (e && e.stack ? e.stack : e));
    }
    console.log('Tabblad ' + sheet.getName() + ': ' + (Date.now() - start) + ' ms');
  });
  return resultaten;
}

function verwerkTab(sheet, code, opslag, schrijf, resultaten, zetStap) {
  [sheet].map(leesTab).filter(Boolean).forEach(function (t) {
    var tab = t.sheet.getName();
    var dienst = code !== null ? code : TAB_CODES[tab];
    if (!dienst) { resultaten.push({ tab: tab, nieuw: 0, conflicten: ['geen code voor dit tabblad in TAB_CODES'] }); return; }
    var vasteStaat = code !== null ? (STAAT_ALIAS[tab] || tab) : null;   // Brandweer DE / Ambulance DE: tabblad = deelstaat
    if (vasteStaat && DEELSTATEN.indexOf(vasteStaat) === -1) { resultaten.push({ tab: tab, nieuw: 0, conflicten: ['tabbladnaam is geen deelstaatcode'] }); return; }

    var sleutel = 'nummers|' + tab;
    var stand = JSON.parse(opslag.getProperty(sleutel) || '{}');   // stand[deelstaat] = { loc, veh: { n: k } }
    var st = function (s) { return stand[s] || (stand[s] = { loc: 0, veh: {} }); };
    var reLoc = new RegExp('^' + escapeRe(dienst) + '-([A-Z]{2})-(\\d+)$');
    var reVeh = new RegExp('^' + escapeRe(dienst) + '-([A-Z]{2})-(\\d+)/(\\d+)$');
    var m;

    // Bestaande nummers in P zijn bezet en tellen mee voor het hoogste nummer.
    // Oude ID's uit L: nieuwe nummers komen boven het hoogste oude nummer, zodat ze nooit botsen met een oud ID
    // dat verderop nog wordt overgenomen.
    var bezet = {}, oudMax = 0, oudVeh = {};
    t.rijen.forEach(function (x) {
      if ((m = x.p.match(reLoc))) { var a = st(m[1]); a.loc = Math.max(a.loc, +m[2]); bezet[m[1] + '-' + (+m[2])] = true; }
      if ((m = x.p.match(reVeh))) { var b = st(m[1]); b.loc = Math.max(b.loc, +m[2]); b.veh[+m[2]] = Math.max(b.veh[+m[2]] || 0, +m[3]); bezet[m[1] + '-' + (+m[2]) + '/' + (+m[3])] = true; }
      if ((m = x.l.match(/^POST-(\d+)$/))) oudMax = Math.max(oudMax, +m[1]);
      if ((m = x.l.match(/^VEH-(\d+)-POST-(\d+)$/))) oudVeh[+m[2]] = Math.max(oudVeh[+m[2]] || 0, +m[1]);
    });

    var gezien = {}, nieuwP = [], conflicten = [], nieuw = 0;
    var huidig = null;   // { staat, n, oud }
    t.rijen.forEach(function (x) {
      var waarde = x.p;
      var overslaan = function (melding) { if (melding) conflicten.push('rij ' + x.rij + ' (' + melding + ')'); nieuwP.push([x.p]); };
      if (x.soort === 'locatie') {
        huidig = null;
        if (x.p && !reLoc.test(x.p)) return overslaan(x.p);
        var staat = null, n = null;
        var oud = (m = x.l.match(/^POST-(\d+)$/)) ? +m[1] : null;
        if ((m = x.p.match(reLoc))) { staat = m[1]; n = +m[2]; }
        else {
          zetStap('deelstaat bepalen (rij ' + x.rij + ')');
          staat = vasteStaat || deelstaatVan(x.coord);
          zetStap('nummeren');
          if (!staat) return overslaan(x.coord ? 'coördinaten liggen niet in Duitsland' : 'geen coördinaten');
          if (oud !== null && !bezet[staat + '-' + oud] && !gezien[staat + '-' + oud]) n = oud;
        }
        var a = st(staat);
        if (n === null || gezien[staat + '-' + n]) { a.loc = Math.max(a.loc, oudMax); n = ++a.loc; }
        a.loc = Math.max(a.loc, n);
        gezien[staat + '-' + n] = true;
        huidig = { staat: staat, n: n, oud: oud };
        waarde = dienst + '-' + staat + '-' + n;
      } else if (x.soort === 'voertuig') {
        if (x.p && !reVeh.test(x.p)) return overslaan(x.p);
        var vs = null, vn = null, k = null;
        if ((m = x.p.match(reVeh))) { vs = m[1]; vn = +m[2]; k = +m[3]; }
        else if (huidig && huidig.oud !== null && (m = x.l.match(/^VEH-(\d+)-POST-(\d+)$/)) && +m[2] === huidig.oud &&
                 !bezet[huidig.staat + '-' + huidig.n + '/' + (+m[1])]) {
          vs = huidig.staat; vn = huidig.n; k = +m[1];
        }
        if (vs === null || gezien[vs + '-' + vn + '/' + k]) {
          if (!huidig) return overslaan(x.p ? '' : 'voertuig zonder locatie erboven');
          vs = huidig.staat; vn = huidig.n;
          k = Math.max(st(vs).veh[vn] || 0, huidig.oud !== null ? (oudVeh[huidig.oud] || 0) : 0) + 1;
        }
        st(vs).veh[vn] = Math.max(st(vs).veh[vn] || 0, k);
        gezien[vs + '-' + vn + '/' + k] = true;
        waarde = dienst + '-' + vs + '-' + vn + '/' + k;
      }
      if (waarde !== x.p) nieuw++;
      nieuwP.push([waarde]);
    });

    if (schrijf && nieuw > 0) {
      zetStap('schrijven');
      var sheet = t.sheet;
      var NR = t.K.nummer;
      if (sheet.getMaxColumns() < NR) sheet.insertColumnsAfter(sheet.getMaxColumns(), NR - sheet.getMaxColumns());
      if (!String(sheet.getRange(t.kop + 1, NR).getValue()).trim()) sheet.getRange(t.kop + 1, NR).setValue(KOP_NUMMER);
      // Platte tekst, anders maakt Sheets van 12/3 een datum
      var bereik = sheet.getRange(t.kop + 2, NR, nieuwP.length, 1);
      bereik.setNumberFormat('@');
      bereik.setValues(nieuwP);
    }
    if (schrijf) opslag.setProperty(sleutel, JSON.stringify(stand));
    resultaten.push({ tab: tab, nieuw: nieuw, conflicten: conflicten });
  });
}
