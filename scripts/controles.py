"""Controles op de Duitse sheets (elk uur), zoals de NL-controles in VehicleUpdates.

Controles (sleutel -> uitleg staat in CONTROLES hieronder):
  kolom O: leeg/onbekend, of "-" met een foto
  nummers (kolom P): ontbreekt, ongeldig, dubbel, locatie/voertuig-vorm klopt niet, voertuig hoort niet bij de locatie erboven
  locatie zonder coördinaten
  dubbele roepnummers en kentekens
  onbekende dienst (lijst in config/diensten.json), lege regio, voertuig met andere regio dan zijn locatie

Melden: per run één Discord-bericht met alleen de NIEUWE gevallen (een embed per controle + één CSV).
Al gemeld: data/controles/gemeld.json. "Nummer ontbreekt" pas na WACHT_UUR uur: het Apps Script nummert nieuwe rijen
zelf binnen een kwartier. Weekoverzicht: maandag vanaf 09:00 alles wat op dat moment open staat (met CSV).
Rood in de sheet: elk tabblad krijgt voorwaardelijke opmaak op kolom O (leeg terwijl de rij gevuld is, of "-" met foto).

Webhook: DISCORD_WEBHOOK_URL_DE_CONTROLES, anders DISCORD_WEBHOOK_URL_DE.
Handmatig weekoverzicht: CONTROLES_WEEKOVERZICHT=nu.
"""
import collections
import datetime
import os
import re
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import desheets as ds

GEMELD = os.path.join(ds.DATA_DIR, "controles", "gemeld.json")
WACHTEN = os.path.join(ds.DATA_DIR, "controles", "wachten.json")
WEEK = os.path.join(ds.DATA_DIR, "controles", "weekoverzicht.json")
DIENSTEN = os.path.join(ds.ROOT, "config", "diensten.json")
UITZONDERINGEN = os.path.join(ds.ROOT, "config", "uitzonderingen.json")
WACHT_UUR = 2
MAX_IN_EMBED = 12
COL_O, START = 14, None

CONTROLES = {
    "o_leeg": ("Kolom O leeg of onbekend", "Zet in kolom O **Locatie**, **Voertuig** of **-**.", 0xE67E22),
    "o_foto": ("\"-\" in kolom O met foto", "Rijen met **-** in kolom O mogen geen foto hebben.", 0xE74C3C),
    "nr_ontbreekt": ("Geen nummer in kolom P", f"Locatie/voertuig al langer dan {WACHT_UUR} uur zonder nummer. Draait het Apps Script in deze sheet?", 0xE67E22),
    "nr_ongeldig": ("Ongeldig nummer in kolom P", "Vorm moet zijn `DIENST-DS-12` (locatie) of `DIENST-DS-12/4` (voertuig).", 0xE74C3C),
    "nr_dubbel": ("Dubbel nummer", "Hetzelfde nummer staat op meer rijen. Een nummer hoort bij precies één rij.", 0xE74C3C),
    "nr_vorm": ("Nummer past niet bij kolom O", "Een locatie heeft geen `/n`, een voertuig wel.", 0xE74C3C),
    "nr_locatie": ("Voertuig hoort niet bij de locatie erboven", "Het nummer van het voertuig begint niet met het nummer van de locatie erboven.", 0xE67E22),
    "coord": ("Locatie zonder coördinaten", "Zonder coördinaten krijgt een Megasheet-locatie geen nummer en staat hij niet op de kaart.", 0xE67E22),
    "dubbel_roep": ("Dubbel roepnummer", "Hetzelfde roepnummer staat bij meer voertuigen.", 0xF1C40F),
    "dubbel_kent": ("Dubbel kenteken", "Hetzelfde kenteken staat bij meer voertuigen.", 0xF1C40F),
    "dienst": ("Onbekende dienst", "Kolom G (Emergency Service) staat niet in `config/diensten.json`. Tikfout, of nieuwe dienst toevoegen aan die lijst.", 0xE67E22),
    "regio_leeg": ("Regio leeg", "Kolom H (Region) is leeg.", 0xE67E22),
    "regio_anders": ("Andere regio dan de locatie", "Het voertuig heeft een andere regio dan de locatie erboven.", 0xF1C40F),
}
PLACEHOLDER = re.compile(r"^(geen|onbekend|unknown|unbekannt|nvt|n/a|-+|\?+|x+)$", re.I)


def norm(v):
    return re.sub(r"[\s\-_/]+", "", str(v or "")).upper()


def telt(waarde, uitzonderingen):
    """Roepnummer/kenteken dat meetelt bij 'dubbel': met een cijfer, geen opvulling ('xx', 'onbekend'), geen uitzondering."""
    w = str(waarde or "").strip()
    if not w or PLACEHOLDER.match(w) or not re.search(r"\d", w) or "xx" in w.lower():
        return False
    return not any(re.fullmatch(p, w, re.I) for p in uitzonderingen)


def rij_sleutel(r):
    if r["nummer"] and r["nummer"] != "-":
        return r["nummer"].upper()
    return "|".join([r["sheet"], r["tab"], r["locatie"], r["roepnummer"], r["type"]])


def controleer(rijen, diensten, uitz=None):
    uit = []
    uitz = uitz or {}

    def meld(c, r, extra=""):
        uit.append({"controle": c, "sleutel": f"{c}|{rij_sleutel(r)}|{extra}", "r": r, "extra": extra})

    nummers = collections.defaultdict(list)
    roep = collections.defaultdict(list)
    kent = collections.defaultdict(list)
    laatste_loc = {}                                     # (sheet, tab) -> locatierij erboven
    for r in rijen:
        plek = (r["sheet"], r["tab"])
        s, nr = r["soort"], r["nummer"]
        if s == "":
            meld("o_leeg", r)
        if s == "-" and r["foto"]:
            meld("o_foto", r)
        if s in ("locatie", "voertuig"):
            if not nr:
                meld("nr_ontbreekt", r)
            elif not ds.NUMMER_RE.match(nr):
                meld("nr_ongeldig", r, nr)
            else:
                nummers[nr.upper()].append(r)
                m = ds.NUMMER_RE.match(nr)
                if (s == "locatie") == bool(m.group(2)):
                    meld("nr_vorm", r, nr)
                loc = laatste_loc.get(plek)
                if s == "voertuig" and m.group(2) and loc and ds.NUMMER_RE.match(loc["nummer"] or "") \
                        and m.group(1).upper() != loc["nummer"].split("/")[0].upper():
                    meld("nr_locatie", r, f"{nr} onder {loc['nummer']}")
        if s == "locatie":
            laatste_loc[plek] = r
            if not r["coord"]:
                meld("coord", r)
        if s == "voertuig":
            if telt(r["roepnummer"], uitz.get("roepnummers", [])):
                roep[norm(r["roepnummer"])].append(r)
            if telt(r["kenteken"], uitz.get("kentekens", [])):
                kent[norm(r["kenteken"])].append(r)
            loc = laatste_loc.get(plek)
            if loc and loc["regio"] and r["regio"] and loc["regio"] != r["regio"]:
                meld("regio_anders", r, f"{r['regio']} (locatie: {loc['regio']})")
        if s != "-":
            if r["dienst"] and r["dienst"] not in diensten:
                meld("dienst", r, r["dienst"])
            if not r["regio"]:
                meld("regio_leeg", r)
    for nr, lijst in nummers.items():
        if len(lijst) > 1:
            for r in lijst:
                meld("nr_dubbel", r, f"{nr} ({len(lijst)}x)")
    for groep, c in ((roep, "dubbel_roep"), (kent, "dubbel_kent")):
        for waarde, lijst in groep.items():
            if len(lijst) > 1:
                for r in lijst:
                    meld(c, r, f"{waarde} ({len(lijst)}x)")
    return uit


# ---------- Rode opmaak kolom O ----------

RED = {"red": 0.96, "green": 0.6, "blue": 0.6}


def letter(j):
    return chr(65 + j)


def regels(start, soort="O", foto="J"):
    return [f'=AND(OR($A{start}<>"",$B{start}<>"",$D{start}<>""),TRIM(${soort}{start})="")',
            f'=AND(TRIM(${soort}{start})="-",TRIM(${foto}{start})<>"")']


def nf(f):
    return f.replace(" ", "").replace(";", ",")


def eigen_regel(cf):
    """Rode regel op alleen kolom O van dit script (of van de oude kolom O-controle in VehicleUpdates)."""
    rule = cf.get("booleanRule") or {}
    vals = (rule.get("condition") or {}).get("values") or []
    f = str(vals[0].get("userEnteredValue", "")) if vals else ""
    bg = (rule.get("format") or {}).get("backgroundColor") or {}
    cols = {(rg.get("startColumnIndex"), rg.get("endColumnIndex")) for rg in cf.get("ranges", [])}
    # Kolom O (oude indeling) of een andere enkele soort-kolom (nieuwe indeling: L)
    return (re.search(r"TRIM\(\$[A-Z]\d", f) is not None and len(cols) == 1 and all(e is not None and s is not None and e - s == 1 for s, e in cols)
            and abs(bg.get("red", 0) - RED["red"]) < 0.01 and abs(bg.get("green", 0) - RED["green"]) < 0.01)


def zet_opmaak(token):
    """Zorgt dat elk tabblad precies de twee rode regels op kolom O heeft; oude eigen versies worden vervangen,
    andere opmaak blijft staan. Eén verzoek per sheet (Google: 60 schrijfverzoeken per minuut)."""
    for sc in ds.config():
        sid = os.getenv(sc["id_env"], "")
        if not sid:
            continue
        try:
            tabs = ds.tabbladen(sid, sc, token, met_opmaak=True)
        except Exception as e:
            print(f"  Opmaak {sc['naam']}: {e}")
            continue
        todo, weg = [], []
        for t in tabs:
            k = ds.KOLOMMEN.get((sc["naam"], t["titel"]), {})
            col = k.get("soort", COL_O)
            want = regels(sc["start_row"], letter(col), letter(k.get("foto", 9)))
            have = set()
            for idx, cf in enumerate(t["opmaak"]):
                vals = ((cf.get("booleanRule") or {}).get("condition") or {}).get("values") or []
                f = nf(str(vals[0].get("userEnteredValue", ""))) if vals else ""
                if eigen_regel(cf) and (f not in {nf(w) for w in want} or f in have):
                    weg.append((t["id"], idx))           # oude versie of dubbel: weg
                else:
                    have.add(f)
            todo += [(t["id"], f, col) for f in want if nf(f) not in have]
        if not todo and not weg:
            continue
        dels = [{"deleteConditionalFormatRule": {"sheetId": tid, "index": i}}
                for tid, i in sorted(weg, key=lambda x: (x[0], -x[1]))]
        for sep in (";", ","):                           # formules volgen de taal van de sheet
            reqs = dels + [{"addConditionalFormatRule": {"index": 0, "rule": {
                "ranges": [{"sheetId": tid, "startRowIndex": sc["start_row"] - 1, "startColumnIndex": col, "endColumnIndex": col + 1}],
                "booleanRule": {"condition": {"type": "CUSTOM_FORMULA", "values": [{"userEnteredValue": f.replace(",", sep)}]},
                                "format": {"backgroundColor": RED}}}}} for tid, f, col in todo]
            r = requests.post(ds.SHEETS_API + sid + ":batchUpdate", headers={"Authorization": f"Bearer {token}"},
                              json={"requests": reqs}, timeout=90)
            if r.ok:
                print(f"  Opmaak {sc['naam']}: {len(todo)} gezet, {len(weg)} oude weg")
                break
            if r.status_code != 400:
                print(f"  Opmaak {sc['naam']}: HTTP {r.status_code}")
                break


# ---------- Melden ----------

CSV_KOP = ["Controle", "Sheet", "Tabblad", "Rij", "Nummer", "Soort", "Location", "Callsign", "Vehicle Type Code",
           "Vehicle Type", "Licence Plate", "Emergency Service", "Region", "Detail"]


def csv_regel(m):
    r = m["r"]
    return [CONTROLES[m["controle"]][0], r["sheet"], r["tab"], r["rij"], r["nummer"], r["soort"], r["locatie"],
            r["roepnummer"], r["afkorting"], r["type"], r["kenteken"], r["dienst"], r["regio"], m["extra"]]


def regel(m):
    r = m["r"]
    extra = f" — {m['extra']}" if m["extra"] else ""
    return f"**{ds.waar(r)} rij {r['rij']}** {('`' + r['nummer'] + '` ') if r['nummer'] else ''}{ds.naam(r)}{extra}"


def stuur_nieuw(url, nieuw, totaal):
    embeds = []
    per = collections.defaultdict(list)
    for m in nieuw:
        per[m["controle"]].append(m)
    for c, lijst in per.items():
        titel, uitleg, kleur = CONTROLES[c]
        lines = [regel(m) for m in lijst[:MAX_IN_EMBED]]
        if len(lijst) > MAX_IN_EMBED:
            lines.append(f"… en nog {len(lijst) - MAX_IN_EMBED} (zie bijlage)")
        embeds.append({"title": f"[DE] {titel}: {len(lijst)} nieuw", "description": (uitleg + "\n\n" + "\n".join(lines))[:4000],
                       "color": kleur, "footer": {"text": f"Totaal open: {totaal[c]}"}})
    ok = True
    for i in range(0, len(embeds), 10):
        bestanden = {f"controles_DE_{datetime.date.today()}.csv": ds.csv_bytes(CSV_KOP, [csv_regel(m) for m in nieuw])} if i == 0 else None
        ok &= ds.stuur(url, embeds[i:i + 10], bestanden)
    return ok


def weekoverzicht(url, alles, force):
    nu = datetime.datetime.now()
    laatste = ds.lees_json(WEEK, {}).get("laatste", "")
    if not force and (nu.weekday() != 0 or nu.hour < 9 or laatste == nu.date().isoformat()):
        return
    per = collections.Counter(m["controle"] for m in alles)
    if not alles:
        embed = {"title": "✅ Weekoverzicht Duitsland: geen openstaande punten", "color": 0x2ECC71}
    else:
        regels_ = [f"• {CONTROLES[c][0]}: **{n}**" for c, n in sorted(per.items(), key=lambda x: -x[1])]
        embed = {"title": f"📋 Weekoverzicht Duitsland: {len(alles)} openstaande punten",
                 "description": "Alles wat nu open staat zit in de bijlage.\n\n" + "\n".join(regels_), "color": 0x3498DB}
    embed["footer"] = {"text": nu.strftime("Stand %d-%m-%Y %H:%M")}
    bestanden = {f"weekoverzicht_DE_{nu.date()}.csv": ds.csv_bytes(CSV_KOP, [csv_regel(m) for m in alles])} if alles else None
    if ds.stuur(url, [embed], bestanden) and not force:
        ds.schrijf_json(WEEK, {"laatste": nu.date().isoformat()})


def main():
    try:
        token = ds.sa_token()
        rijen, compleet = ds.lees_alles(token)
    except Exception as e:
        print(f"Sheets lezen mislukt ({e}); controles overgeslagen.")
        return
    try:
        zet_opmaak(token)
    except Exception as e:
        print(f"Opmaak mislukt: {e}")
    diensten = set(ds.lees_json(DIENSTEN, {}).get("diensten", []))
    alles = controleer(rijen, diensten, ds.lees_json(UITZONDERINGEN, {}))
    totaal = collections.Counter(m["controle"] for m in alles)
    for c in CONTROLES:
        print(f"  {c}: {totaal[c]}")

    # "Nummer ontbreekt" pas melden als het al WACHT_UUR uur zo is
    nu = time.time()
    wachten = ds.lees_json(WACHTEN, {})
    wachten = {k: v for k, v in wachten.items() if any(m["sleutel"] == k for m in alles)}
    for m in alles:
        if m["controle"] == "nr_ontbreekt":
            wachten.setdefault(m["sleutel"], nu)
    rijp = [m for m in alles if m["controle"] != "nr_ontbreekt" or nu - wachten[m["sleutel"]] >= WACHT_UUR * 3600]
    ds.schrijf_json(WACHTEN, wachten)

    if not compleet:
        print("Niet alle sheets gelezen: niets gemeld (anders lijkt opgelost wat niet gelezen is).")
        return
    url = ds.webhook("DISCORD_WEBHOOK_URL_DE_CONTROLES", "DISCORD_WEBHOOK_URL_DE")
    gemeld = set(ds.lees_json(GEMELD, []))
    nieuw = [m for m in rijp if m["sleutel"] not in gemeld]
    print(f"Nieuw te melden: {len(nieuw)}")
    ok = stuur_nieuw(url, nieuw, totaal) if nieuw else True
    # Bewaren wat nog open staat en gemeld is; mislukte melding: volgende run opnieuw
    open_nu = {m["sleutel"] for m in rijp}
    ds.schrijf_json(GEMELD, sorted(k for k in open_nu if k in gemeld or (ok and url)))
    try:
        weekoverzicht(url, rijp, os.getenv("CONTROLES_WEEKOVERZICHT") == "nu")
    except Exception as e:
        print(f"Weekoverzicht mislukt: {e}")


if __name__ == "__main__":
    main()
    sys.exit(0)
