# VehicleUpdatesDE

Duitse voertuigdata van HulpdienstVoertuigenBeNeLux.

Duitsland staat in drie Google Sheets:

| Sheet | Indeling | Dienstcode |
|---|---|---|
| Megasheet_DE | één tabblad per dienst (THW, Polizei, Krankenhaus, ...) | per tabblad, zie `TAB_CODES` in het script |
| Brandweer DE | één tabblad per deelstaat (HH, BE, ...) | FW |
| Ambulance DE | één tabblad per deelstaat (HH, BE, ...) | RD |

## Nummers (kolom O en P)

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

## Deelstaatgrenzen

`config/deelstaten.geojson`: de 16 deelstaten (`properties.code` = BW, BY, BE, BB, HB, HH, HE, MV, NI, NW, RP, SL, SN, ST, SH, TH).
Bron: © [OpenStreetMap](https://www.openstreetmap.org/copyright)-bijdragers, ODbL 1.0, via Nominatim, vereenvoudigd. Bremen bestaat uit meerdere delen (ook Bremerhaven).
