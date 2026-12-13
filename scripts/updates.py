"""Updates Duitsland: wat is er sinds de vorige run toegevoegd, gewijzigd of verwijderd in de DE-sheets.

Vervangt de DE-tak van compare_hulpdienstvoertuigenbenelux.py in VehicleUpdates.
- Sleutel = het nummer in kolom P (FW-HH-12, FW-HH-12/4). Rijen zonder nummer tellen (nog) niet mee: het Apps Script
  nummert ze binnen een kwartier, dan komen ze als "toegevoegd" mee. Omnummeren gebeurt niet (nummers blijven vast).
- Discord (DISCORD_WEBHOOK_URL_DE): per wijziging een bericht zoals bij NL; zijn het er meer dan MAX_LOS, dan één
  samenvatting met een CSV (geen spam bij een grote bulkwijziging).
- updates_DE.json: zelfde opbouw als in VehicleUpdates (31 dagen).
- data/snapshot.json: de stand van de vorige run.

Stil (fast sync, STIL=1): neemt de stand over zonder Discord en zonder regels in updates_DE.json, voor na een grote
wijziging (zoals de NL-fast syncs). De log toont de aantallen in dezelfde vorm als VehicleUpdates, voor de bot.

Veiligheid: is een sheet niet (volledig) te lezen, of verdwijnt er ineens veel (meer dan 100 weg en minder dan een
tiende daarvan erbij), dan wordt niets gemeld en de snapshot niet bijgewerkt. De eerste run slaat alleen de stand op.
"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import desheets as ds

SNAPSHOT = os.path.join(ds.DATA_DIR, "snapshot.json")
UPDATES = os.path.join(ds.ROOT, "updates_DE.json")
VELDEN = ["soort", "locatie", "roepnummer", "afkorting", "type", "kenteken", "bijzonderheden", "extra", "dienst", "regio"]
LABEL = {"soort": "Soort", "locatie": "Location", "roepnummer": "Callsign", "afkorting": "Vehicle Type Code",
         "type": "Vehicle Type", "kenteken": "Licence Plate", "bijzonderheden": "Notes",
         "extra": "Extra Vehicle Type Code", "dienst": "Emergency Service", "regio": "Region"}
MAX_LOS = 25


def stand(rijen):
    out = {}
    for r in rijen:
        if not ds.NUMMER_RE.match(r["nummer"]) or r["soort"] not in ("locatie", "voertuig"):
            continue
        rec = {v: r.get(v, "") for v in VELDEN}
        rec["waar"] = ds.waar(r)
        out[r["nummer"].upper()] = rec
    return out


def regels(nummer, rec):
    wat = [f"Nummer: {nummer}", f"Sheet: {rec.get('waar', '')}"]
    wat += [f"{LABEL[v]}: {rec[v]}" for v in VELDEN[1:] if rec.get(v)]
    return "\n".join(wat)


def beschrijving(nummer, rec, actie):
    wie = " ".join(x for x in (rec.get("roepnummer"), rec.get("afkorting")) if x) or rec.get("locatie") or nummer
    if rec.get("soort") == "locatie":
        return f"Locatie {rec.get('locatie') or nummer} {'toegevoegd' if actie == 'added' else 'verwijderd'}"
    return f"{wie} {'toegevoegd aan' if actie == 'added' else 'verwijderd van'} {rec.get('locatie', '')}".strip()


def main():
    stil = os.getenv("STIL") == "1"
    print("=== Processing DE ===")
    try:
        rijen, compleet = ds.lees_alles()
    except Exception as e:
        print(f"Sheets lezen mislukt ({e}); niets gedaan.")
        return
    if not compleet:
        print("Niet alle DE-sheets gelezen; niets gemeld en snapshot ongewijzigd.")
        return
    nieuw = stand(rijen)
    oud = ds.lees_json(SNAPSHOT, None)
    print(f"{len(nieuw)} genummerde rijen gelezen")
    if oud is None:
        ds.schrijf_json(SNAPSHOT, nieuw)
        print("Eerste run: stand opgeslagen, niets gemeld.")
        return

    erbij = [k for k in nieuw if k not in oud]
    weg = [k for k in oud if k not in nieuw]
    anders = [k for k in nieuw if k in oud and any(nieuw[k].get(v, "") != oud[k].get(v, "") for v in VELDEN)]
    print(f"Added: {len(erbij)}")
    print(f"Removed: {len(weg)}")
    print(f"Changed: {len(anders)}")
    if stil:
        ds.schrijf_json(SNAPSHOT, nieuw)
        print("Stil: stand overgenomen, niets gemeld.")
        return
    if len(weg) > 100 and len(erbij) * 10 < len(weg):
        print("Verdacht veel verwijderd; niets gemeld en snapshot ongewijzigd.")
        return

    url = ds.webhook("DISCORD_WEBHOOK_URL_DE")
    nu = datetime.datetime.now()
    tijd = nu.strftime("%d-%m-%Y %H:%M:%S")
    log = {"date": nu.strftime("%Y-%m-%d"), "added": [], "removed": [], "changed": []}
    los = []                                            # (titel, tekst, kleur)
    csv_regels = []

    for k in erbij:
        rec = nieuw[k]
        titel = "Locatie toegevoegd" if rec["soort"] == "locatie" else "Voertuig toegevoegd"
        los.append((titel, regels(k, rec), 0x00FF00))
        csv_regels.append(["toegevoegd", k, rec["waar"], rec["dienst"], rec["regio"], rec["locatie"], rec["roepnummer"], rec["afkorting"], ""])
        log["added"].append({"Land": "DE", "Hulpdienst": rec["dienst"], "Regio": rec["regio"],
                             "Description": beschrijving(k, rec, "added"), "Time": tijd})
    for k in weg:
        rec = oud[k]
        titel = "Locatie verwijderd" if rec.get("soort") == "locatie" else "Voertuig verwijderd"
        los.append((titel, regels(k, rec), 0xFF0000))
        csv_regels.append(["verwijderd", k, rec.get("waar", ""), rec.get("dienst", ""), rec.get("regio", ""), rec.get("locatie", ""),
                           rec.get("roepnummer", ""), rec.get("afkorting", ""), ""])
        log["removed"].append({"Land": "DE", "Hulpdienst": rec.get("dienst", ""), "Regio": rec.get("regio", ""),
                               "Description": beschrijving(k, rec, "removed"), "Time": tijd})
    for k in anders:
        o, n = oud[k], nieuw[k]
        diff = [v for v in VELDEN if o.get(v, "") != n.get(v, "")]
        wie = n.get("roepnummer") or n.get("locatie") or k
        tekst = [f"Nummer: {k}", f"Sheet: {n['waar']}"]
        if n.get("roepnummer") and "roepnummer" not in diff:
            tekst.append(f"Callsign: {n['roepnummer']}")
        tekst += [f"{LABEL[v]}: {o.get(v, '')} --> {n.get(v, '')}" for v in diff]
        titel = "Locatie gewijzigd" if n["soort"] == "locatie" else "Voertuig gewijzigd"
        los.append((titel, "\n".join(tekst), 0xFFA500))
        csv_regels.append(["gewijzigd", k, n["waar"], n["dienst"], n["regio"], n["locatie"], n["roepnummer"], n["afkorting"],
                           "; ".join(f"{LABEL[v]}: {o.get(v, '')} -> {n.get(v, '')}" for v in diff)])
        for v in diff:
            if v == "roepnummer":
                desc = f"'{o.get(v, '')}' omgenummerd naar '{n.get(v, '')}'"
            else:
                desc = f"{wie}: {LABEL[v]} van '{o.get(v, '')}' naar '{n.get(v, '')}' aangepast"
            log["changed"].append({"Land": "DE", "Hulpdienst": n["dienst"], "Regio": n["regio"], "Description": desc, "Time": tijd})

    gelukt = True
    if los and len(los) <= MAX_LOS:
        for titel, tekst, kleur in los:
            gelukt &= ds.stuur(url, [{"title": titel, "description": tekst[:4000], "color": kleur,
                                      "timestamp": datetime.datetime.now(datetime.UTC).isoformat()}])
    elif los:
        embed = {"title": f"Duitsland: {len(los)} wijzigingen",
                 "description": f"Toegevoegd: **{len(erbij)}**\nVerwijderd: **{len(weg)}**\nGewijzigd: **{len(anders)}**\n\n"
                                "Te veel om los te melden; alles staat in de bijlage.",
                 "color": 0x3498DB, "timestamp": datetime.datetime.now(datetime.UTC).isoformat()}
        bestand = ds.csv_bytes(["Wat", "Nummer", "Sheet", "Dienst", "Regio", "Location", "Callsign", "Code", "Wijziging"], csv_regels)
        gelukt = ds.stuur(url, [embed], {f"updates_DE_{nu:%Y-%m-%d_%H%M}.csv": bestand})
    if url and not gelukt:
        print("Discord-melding (deels) mislukt; meldingen gaan niet opnieuw (stand wordt wel bijgewerkt).")

    updates = ds.lees_json(UPDATES, [])
    grens = (nu.date() - datetime.timedelta(days=31)).isoformat()
    updates = [u for u in updates if str(u.get("date", "")) >= grens]
    for u in updates:
        if u.get("date") == log["date"]:
            for s in ("added", "removed", "changed"):
                u.setdefault(s, []).extend(log[s])
            break
    else:
        updates.insert(0, log)
    ds.schrijf_json(UPDATES, updates)
    ds.schrijf_json(SNAPSHOT, nieuw)


if __name__ == "__main__":
    main()
    sys.exit(0)
