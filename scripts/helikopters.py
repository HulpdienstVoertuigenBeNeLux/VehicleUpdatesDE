"""Helikopterlijst voor de DE-heli-tracker (HeliRadar) uit het tabblad Hubschraubers van Megasheet_DE.

Schrijft data/helikopters.json met de ADS-B-roepnamen van alle helikopters (voertuigrijen in Hubschraubers):
  {"bijgewerkt": "...", "roepnamen": ["CHX05", "CHX5", "PBB16", ...],
   "details": {"PBB16": {"naam": "PBB16", "reg": "D-HBBY", "dienst": "Polizei", "nummer": "HUB-BB-3/1", "locatie": "Brandenburg"}},
   "registraties": {"D-HBBY": {"naam": "PBB16", "roepnamen": ["PBB16"], "dienst": "Polizei", "nummer": "HUB-BB-3/1", "locatie": "Brandenburg"}}}
"registraties" bevat ALLE helikopters met een registratie (ook "Variierend" zonder vaste roepnaam): zo ziet de tracker
een nieuw toestel (registratie staat er niet in) en een toestel met een ander callsign (roepnaam niet in "roepnamen").
De tracker op rijkeboer haalt dit bestand elk uur op (raw.githubusercontent) en volgt die roepnamen, naast zijn eigen
roepnamen.json. Zo hoeft niemand de lijst met de hand bij te houden.

Omzetten Callsign -> ADS-B-roepnaam:
  "Christoph 5"        -> CHX05 en CHX5 (beide komen voor), "Christoph 53" -> CHX53
  "Christoph Europa 5" -> CHXE5
  anders: zonder spaties in hoofdletters als dat een geldige roepnaam is (PBB16, BPO103, NHC01, HUMMEL1)
Waarden als "Variierend" of "Christoph Ortenau" (geen nummer) worden overgeslagen.
"""
import datetime
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import desheets as ds

UIT = os.path.join(ds.DATA_DIR, "helikopters.json")
TAB = "Hubschraubers"
ROEP_RE = re.compile(r"^[A-Z]{2,7}\d{0,4}$")          # ADS-B-callsign: max 8 tekens, letters + cijfers
CHX_RE = re.compile(r"^christoph\s*(europa\s*)?(\d{1,3})$", re.I)
NIET = {"VARIIEREND", "ONBEKEND", "UNBEKANNT", "GEEN"}


def adsb(callsign):
    """Lijst met ADS-B-roepnamen voor een Callsign uit de sheet (leeg als het er geen is)."""
    c = re.sub(r"\s+", " ", str(callsign or "")).strip()
    m = CHX_RE.match(c)
    if m:
        n = int(m.group(2))
        if m.group(1):
            return [f"CHXE{n}"]
        return [f"CHX{n:02d}", f"CHX{n}"] if n < 10 else [f"CHX{n}"]
    k = re.sub(r"[\s\-/]+", "", c).upper()
    if k in NIET or not ROEP_RE.match(k) or len(k) > 8:
        return []
    return [k]


def main():
    try:
        rijen, compleet = ds.lees_alles()
    except Exception as e:
        print(f"Sheets lezen mislukt ({e}); helikopterlijst niet bijgewerkt.")
        return
    if not compleet:
        print("Niet alle sheets gelezen; helikopterlijst niet bijgewerkt.")
        return
    details, registraties = {}, {}
    post = ""                                            # volledige naam van de locatie erboven (standplaats)
    for r in rijen:
        if r["tab"] != TAB:
            continue
        if r["soort"] == "locatie":
            post = r["locatie"]
            continue
        if r["soort"] != "voertuig":
            continue
        reg = re.sub(r"\s+", "", r["kenteken"]).upper()
        if reg and reg not in NIET:
            info = registraties.setdefault(reg, {"naam": r["roepnummer"], "roepnamen": [], "dienst": r["dienst"],
                                                 "nummer": r["nummer"], "locatie": r["locatie"], "post": post})
            info["roepnamen"] = sorted(set(info["roepnamen"]) | set(adsb(r["roepnummer"])))
        for cs in adsb(r["roepnummer"]):
            details.setdefault(cs, {"naam": r["roepnummer"], "reg": r["kenteken"], "dienst": r["dienst"],
                                    "nummer": r["nummer"], "locatie": r["locatie"], "post": post})
    if len(details) < 20:                                 # tabblad leeg of kapot: oude lijst laten staan
        print(f"Maar {len(details)} roepnamen gevonden; helikopterlijst niet bijgewerkt.")
        return
    oud = ds.lees_json(UIT, {})
    if oud.get("details") == details and oud.get("registraties") == registraties:
        print(f"Helikopterlijst ongewijzigd ({len(details)} roepnamen).")
        return
    ds.schrijf_json(UIT, {"bijgewerkt": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                          "roepnamen": sorted(details), "details": details, "registraties": registraties})
    print(f"Helikopterlijst bijgewerkt: {len(details)} roepnamen.")


if __name__ == "__main__":
    main()
    sys.exit(0)
