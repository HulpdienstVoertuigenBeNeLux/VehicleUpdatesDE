"""Fotocontrole Duitsland (wekelijks): werken de fotolinks in kolom J (Photobook) nog?

Meldt kapotte links (404/410, of geen afbeelding) en een foto op een rij met "-" in kolom O. Alleen NIEUWE gevallen
naar Discord (DISCORD_WEBHOOK_URL_DE_FOTOS, anders _CONTROLES, anders DISCORD_WEBHOOK_URL_DE), met een CSV van
alles wat nu kapot is. Al gemeld: data/fotos/gemeld.json. Netwerkfouten (time-out) tellen niet als kapot.
"""
import datetime
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import desheets as ds

GEMELD = os.path.join(ds.DATA_DIR, "fotos", "gemeld.json")
URL_RE = re.compile(r"https?://[^\s,]+")
# Cloudflare weigert verzoeken zonder browser-User-Agent
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}


def status(url):
    """'ok', 'kapot' of 'onbekend' (netwerkfout: niet melden)."""
    try:
        r = requests.head(url, headers=HEADERS, timeout=20, allow_redirects=True)
        if r.status_code in (403, 405, 501):            # sommige hosts doen geen HEAD
            r = requests.get(url, headers=HEADERS, timeout=30, stream=True, allow_redirects=True)
            r.close()
        if r.status_code in (404, 410):
            return "kapot"
        if r.status_code >= 500:
            return "onbekend"
        if r.status_code == 200 and "html" in r.headers.get("Content-Type", ""):
            return "kapot"                              # foutpagina i.p.v. afbeelding
        return "ok" if r.status_code < 400 else "onbekend"
    except requests.RequestException:
        return "onbekend"


def main():
    try:
        rijen, compleet = ds.lees_alles()
    except Exception as e:
        print(f"Sheets lezen mislukt ({e}).")
        return
    links = []
    for r in rijen:
        for u in URL_RE.findall(r["foto"]):
            links.append((r, u))
    uniek = sorted({u for _, u in links})
    print(f"{len(links)} fotolinks ({len(uniek)} uniek)")
    with ThreadPoolExecutor(max_workers=12) as ex:
        st = dict(zip(uniek, ex.map(status, uniek)))
    fouten = []
    for r, u in links:
        if st[u] == "kapot":
            fouten.append(("Kapotte link", r, u))
        if r["soort"] == "-":
            fouten.append(("Foto op rij met \"-\"", r, u))
    print(f"{len(fouten)} fout(en), {sum(1 for v in st.values() if v == 'onbekend')} link(s) niet te controleren")
    if not compleet:
        print("Niet alle sheets gelezen: niets gemeld.")
        return
    sleutel = lambda f: f"{f[0]}|{f[1]['nummer'] or ds.waar(f[1]) + '|' + f[1]['roepnummer']}|{f[2]}"
    gemeld = set(ds.lees_json(GEMELD, []))
    nieuw = [f for f in fouten if sleutel(f) not in gemeld]
    url = ds.webhook("DISCORD_WEBHOOK_URL_DE_FOTOS", "DISCORD_WEBHOOK_URL_DE_CONTROLES", "DISCORD_WEBHOOK_URL_DE")
    ok = True
    if nieuw:
        lines = [f"**{ds.waar(r)} rij {r['rij']}** {r['nummer']} {ds.naam(r)} — {soort}" for soort, r, _ in nieuw[:12]]
        if len(nieuw) > 12:
            lines.append(f"… en nog {len(nieuw) - 12} (zie bijlage)")
        embed = {"title": f"[DE] Fotocontrole: {len(nieuw)} nieuwe fout(en)", "description": "\n".join(lines)[:4000],
                 "color": 0xE74C3C, "footer": {"text": f"Totaal nu: {len(fouten)} · {len(uniek)} links gecontroleerd"}}
        kop = ["Fout", "Sheet", "Tabblad", "Rij", "Nummer", "Location", "Callsign", "Emergency Service", "Region", "Link"]
        regels = [[s, r["sheet"], r["tab"], r["rij"], r["nummer"], r["locatie"], r["roepnummer"], r["dienst"], r["regio"], u]
                  for s, r, u in fouten]
        ok = ds.stuur(url, [embed], {f"fotocontrole_DE_{datetime.date.today()}.csv": ds.csv_bytes(kop, regels)})
    ds.schrijf_json(GEMELD, sorted(sleutel(f) for f in fouten if sleutel(f) in gemeld or (ok and url)))


if __name__ == "__main__":
    main()
    sys.exit(0)
