# VehicleUpdatesDE

Duitse voertuigdata van HulpdienstVoertuigenBeNeLux.

Duitsland staat in drie Google Sheets:

| Sheet | Indeling | Dienstcode |
|---|---|---|
| Megasheet_DE | één tabblad per dienst (THW, Polizei, Krankenhaus, ...) | per tabblad, zie `TAB_CODES` in het script |
| Brandweer DE | één tabblad per deelstaat (HH, BE, ...) | FW |
| Ambulance DE | één tabblad per deelstaat (HH, BE, ...) | RD |

## Nummers (kolom O en P, in de nieuwe indeling L en M)

> **Nieuwe indeling (27-12-2026):** A Locatie · B Callsign · C Vehicle Type Code · D Vehicle Type · E Licence Plate · F Notes ·
> G Emergency Service · H Region · I Photobook · J Coördinates · K leeg · L Locatie/voertuig/- · M Nummer.
> Alle scripts (en de website) zoeken de kolommen per tabblad zelf: op kopnaam, dan op inhoud, en anders op de indeling
> (met kolom "Internal Notes" = oud: O/P). Oude en nieuwe tabbladen mogen dus door elkaar bestaan.
> Na het omzetten: het Apps Script hieronder opnieuw plakken in alle drie de sheets (anders schrijft het nummers in P).


Kolom O zegt wat een rij is (`Locatie`/`Location`, `Voertuig`/`Vehicle`, of `-`). Kolom P krijgt het nummer:

```
<dienst>-<deelstaat>-<locatie>            THW-HH-12     FW-HH-12     RD-BE-3
<dienst>-<deelstaat>-<locatie>/<voertuig> THW-HH-12/4   FW-HH-12/4   RD-BE-3/1
```

- Een nummer verandert nooit en wordt nooit hergebruikt. Een nieuw voertuig tussen 3 en 4 krijgt het volgende vrije nummer.
- Een gekopieerde rij (dubbel nummer) krijgt een nieuw nummer. Iets anders in kolom P blijft staan en wordt gemeld.
- Deelstaat: bij Brandweer DE en Ambulance DE de tabbladnaam. Bij Megasheet_DE uit de coördinaten (kolom K) met de grenzen in `config/deelstaten.geojson`. In de sheet zelf komt verder niets bij.

Het nummeren doet het Apps Script [`appsscript/duitsland-nummers.gs`](appsscript/duitsland-nummers.gs).

### Installeren (in alle drie de sheets)

1. Extensies → Apps Script, de inhoud van `appsscript/duitsland-nummers.gs` plakken en opslaan.
2. Eerst kijken: functie `menuControle` uitvoeren (schrijft niets). Aanzetten: functie `installeer` uitvoeren en toestemming geven.
3. Daarna nummert het bij elke wijziging en elke 15 minuten, en staat er een menu **HVBNL** in de sheet.

## Automatische scripts (GitHub Actions)

Alles voor Duitsland draait in deze repo (niet meer in VehicleUpdates). De scripts lezen de drie sheets rechtstreeks
via het serviceaccount; de website is er niet voor nodig.

| Workflow | Wanneer | Wat |
|---|---|---|
| `uurlijks.yml` | elk uur (:25) | `scripts/updates.py` + `scripts/controles.py` |
| `fotos.yml` | zondag 01:40 | `scripts/fotos.py` |
| `fast_sync_DE.yml` | met de hand / via de bot | `scripts/updates.py` stil: stand overnemen zonder meldingen |

Beide zijn ook met de hand te starten (Actions → Run workflow). Bij `uurlijks.yml` kan het weekoverzicht direct worden verstuurd.

### Veel wijzigingen tegelijk (fast sync)

Net als bij NL: zet **Duitsland elk uur** uit, maak de wijzigingen, start **Fast Sync DE** (neemt de stand stil over),
en zet **Duitsland elk uur** weer aan. Zo komen er geen honderden meldingen. Kan via het workflowpaneel van de Discord-bot of `/sync-de`.

### Updates (`scripts/updates.py`)

Vergelijkt de sheets met de vorige run (`data/snapshot.json`) op het nummer in kolom P. Nieuwe, verwijderde en gewijzigde
locaties en voertuigen gaan naar Discord, en naar `updates_DE.json` (31 dagen, zelfde opbouw als `updates.json` in VehicleUpdates).
Meer dan 25 wijzigingen tegelijk: één samenvatting met CSV. Rijen zonder nummer tellen pas mee zodra het Apps Script ze genummerd heeft.
Is een sheet niet te lezen, of verdwijnt er ineens veel, dan wordt niets gemeld en blijft de vorige stand staan.

### Controles (`scripts/controles.py`)

| Controle | Melding als |
|---|---|
| Kolom O | leeg/onbekend terwijl de rij gevuld is, of `-` met een foto (ook rood in de sheet) |
| Nummer ontbreekt | locatie/voertuig al 2 uur zonder nummer in kolom P |
| Nummer ongeldig / dubbel | vorm klopt niet, of hetzelfde nummer op meer rijen |
| Nummer past niet bij kolom O | locatie met `/n`, of voertuig zonder |
| Voertuig hoort niet bij de locatie erboven | voertuignummer begint niet met het nummer van de locatie erboven |
| Locatie zonder coördinaten | kolom K leeg |
| Dubbel roepnummer / kenteken | zelfde waarde bij meer voertuigen (zonder cijfer of met `xx` telt niet; uitzonderingen in `config/uitzonderingen.json`) |
| Onbekende dienst | kolom G staat niet in `config/diensten.json` |
| Regio leeg / anders dan de locatie | kolom H leeg, of voertuig met andere regio dan zijn locatie |

Alleen **nieuwe** gevallen worden gemeld (één bericht per run, met CSV); wat al gemeld is staat in `data/controles/gemeld.json`.
Maandag vanaf 09:00 komt een weekoverzicht met alles wat dan open staat.

### Helikopterlijst (`scripts/helikopters.py`)

Elk uur: alle helikopters uit het tabblad Hubschraubers als ADS-B-roepnamen in `data/helikopters.json`
(`Christoph 5` → `CHX05` + `CHX5`, `Christoph Europa 5` → `CHXE5`, anders de Callsign zonder spaties: `PBB16`, `BPO103`).
De DE-heli-tracker (HeliRadar) op de server leest dit bestand elk uur en volgt die roepnamen, naast zijn eigen `roepnamen.json`
(voor roepnamen die niet in de sheet staan, zoals de wisselende SAR-roepnamen van de Küstenwache).

### Fotocontrole (`scripts/fotos.py`)

Controleert elke week of de fotolinks in kolom J nog werken, en meldt foto's op rijen met `-` in kolom O. Ook alleen nieuwe gevallen.

### Secrets

| Secret | Waarvoor |
|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | serviceaccount met bewerkrechten op de drie sheets (lezen + rode opmaak kolom O) |
| `SPREADSHEET_ID_DE`, `SPREADSHEET_ID_DE_BRANDWEER`, `SPREADSHEET_ID_DE_AMBULANCE` | ID's van Megasheet_DE, Brandweer DE, Ambulance DE |
| `DISCORD_WEBHOOK_URL_DE` | updates (en de rest als de webhooks hieronder ontbreken) |
| `DISCORD_WEBHOOK_URL_DE_CONTROLES` | controles + weekoverzicht (optioneel) |
| `DISCORD_WEBHOOK_URL_DE_FOTOS` | fotocontrole (optioneel) |

Zonder webhook draait alles gewoon, maar wordt niets verstuurd (controles worden dan later alsnog gemeld).

### Niet voor Duitsland

RDW, APK, tenaamstelling en bezetting (zitplaatsen uit de RDW) bestaan alleen voor Nederlandse kentekens en blijven in VehicleUpdates.

## Deelstaatgrenzen

`config/deelstaten.geojson`: de 16 deelstaten (`properties.code` = BW, BY, BE, BB, HB, HH, HE, MV, NI, NW, RP, SL, SN, ST, SH, TH).
Bron: © [OpenStreetMap](https://www.openstreetmap.org/copyright)-bijdragers, ODbL 1.0, via Nominatim, vereenvoudigd. Bremen bestaat uit meerdere delen (ook Bremerhaven).
