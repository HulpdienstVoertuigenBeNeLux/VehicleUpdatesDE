"""Gedeelde code voor de DE-scripts: inloggen bij Google, de drie Duitse sheets lezen en Discord-meldingen.

De sheets staan in config/sheets.json; de ID's komen uit GitHub-secrets (de repo is openbaar).
Lezen gaat via het serviceaccount (GOOGLE_SERVICE_ACCOUNT_JSON). Kolommen worden op kopnaam gevonden, want de
tabbladen verschillen (sommige hebben een kolom "Extra Vehicle Type Code", andere niet).
"""
import base64
import csv
import io
import json
import os
import collections
import re
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(ROOT, "config", "sheets.json")
DATA_DIR = os.path.join(ROOT, "data")
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets/"

# Kopnamen in de sheets -> veldnaam in de scripts
KOPPEN = {
    "location": "locatie", "adres": "locatie",
    "callsign": "roepnummer", "roepnummer": "roepnummer",
    "vehicle type code": "afkorting", "afkorting": "afkorting",
    "vehicle type": "type", "typevoertuig": "type",
    "licence plate": "kenteken", "license plate": "kenteken", "kenteken": "kenteken",
    "notes": "bijzonderheden", "bijzonderheden": "bijzonderheden",
    "extra vehicle type code": "extra", "extra afkortingen": "extra",
    "emergency service": "dienst", "hulpdienst": "dienst",
    "region": "regio", "regio": "regio",
    "internal notes": "intern", "interne opmerking": "intern",
    "photobook": "foto", "fotoboek": "foto",
    "coördinates": "coord", "coordinates": "coord", "coördinaten": "coord",
    "nummer": "nummer",
    "datatype": "soort", "data type": "soort",
}
# Soort (Locatie/Voertuig/-) en Nummer hebben niet overal een kop. Dan op inhoud zoeken, en anders de vaste plek van de
# indeling: oud O/P (met kolom "Internal Notes"), nieuw sinds 27-12-2026 L/M (Internal Notes en de lege L-N weg).
VASTE_KOLOM = {"soort": 14, "nummer": 15}
VASTE_KOLOM_NIEUW = {"soort": 11, "nummer": 12}
# Per (sheetnaam, tabblad) de gevonden kolomindexen (0-based), voor de rode opmaak in controles.py
KOLOMMEN = {}

NUMMER_RE = re.compile(r"^([A-Za-z]+-[A-Za-z]{2}-\d+)(?:/(\d+))?$")
LOCATIE = {"locatie", "location"}
VOERTUIG = {"voertuig", "vehicle"}


def soort_van(waarde):
    w = str(waarde or "").strip().lower()
    if w in LOCATIE:
        return "locatie"
    if w in VOERTUIG:
        return "voertuig"
    if w == "-":
        return "-"
    return ""


# ---------- Google ----------

def sa_token(scope="https://www.googleapis.com/auth/spreadsheets"):
    raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    if not raw:
        raise RuntimeError("GOOGLE_SERVICE_ACCOUNT_JSON ontbreekt")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    d = json.loads(raw)
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=")
    now = int(time.time())
    head = b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    claim = b64(json.dumps({"iss": d["client_email"], "scope": scope,
                            "aud": d["token_uri"], "iat": now, "exp": now + 3600}).encode())
    key = serialization.load_pem_private_key(d["private_key"].encode(), None)
    sig = b64(key.sign(head + b"." + claim, padding.PKCS1v15(), hashes.SHA256()))
    r = requests.post(d["token_uri"], data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                             "assertion": (head + b"." + claim + b"." + sig).decode()}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def google_get(url, token, params=None):
    for poging in range(3):
        r = requests.get(url, headers={"Authorization": f"Bearer {token}"}, params=params or {}, timeout=120)
        if r.status_code == 200:
            return r.json()
        if poging < 2 and r.status_code in (429, 500, 502, 503):
            time.sleep(20)
            continue
        raise RuntimeError(f"Google gaf HTTP {r.status_code}")


def config():
    with open(CONFIG_FILE, encoding="utf-8") as f:
        return [s for s in json.load(f)["sheets"]]


def tabbladen(sid, sc, token, met_opmaak=False):
    fields = "sheets(properties(title,sheetId),conditionalFormats)" if met_opmaak else "sheets(properties(title,sheetId))"
    meta = google_get(SHEETS_API + sid, token, {"fields": fields})
    exclude = set(sc.get("exclude", []))
    out = []
    for s in meta.get("sheets", []):
        titel = s["properties"]["title"]
        if titel not in exclude:
            out.append({"titel": titel, "id": s["properties"]["sheetId"], "opmaak": s.get("conditionalFormats", [])})
    return out


def waarden(sid, titels, token):
    out = {}
    for i in range(0, len(titels), 20):                 # niet te veel bereiken per verzoek
        deel = titels[i:i + 20]
        data = google_get(SHEETS_API + sid + "/values:batchGet", token,
                          {"ranges": [f"'{t}'!A:P" for t in deel]})
        for t, vr in zip(deel, data.get("valueRanges", [])):
            out[t] = vr.get("values", [])
    return out


def kop_index(values):
    """Rij met de kop (de rij met de meeste bekende kopnamen in de eerste 10 rijen) en kolomindex per veld."""
    beste, beste_hits, beste_map = -1, 0, {}
    for i, rij in enumerate(values[:10]):
        m = {}
        for j, c in enumerate(rij):
            veld = KOPPEN.get(str(c or "").strip().lower())
            if veld and veld not in m:
                m[veld] = j
        if len(m) > beste_hits:
            beste, beste_hits, beste_map = i, len(m), m
    if beste >= 0:
        for veld, j in inhoud_kolommen(values, beste).items():
            beste_map.setdefault(veld, j)
    vast = VASTE_KOLOM if "intern" in beste_map else VASTE_KOLOM_NIEUW
    for veld, j in vast.items():
        beste_map.setdefault(veld, j)
    beste_map["locatie"] = 0                             # kolom A is altijd de locatie
    return beste, beste_map


def inhoud_kolommen(values, kop):
    """Kolom met de meeste DE-nummers (FW-HH-12) en die met de meeste Locatie/Voertuig/-, vanaf kolom I."""
    nr, soort = collections.Counter(), collections.Counter()
    for rij in values[kop + 1:kop + 500]:
        for j in range(8, len(rij)):
            v = str(rij[j] if rij[j] is not None else "").strip()
            if not v:
                continue
            if NUMMER_RE.match(v):
                nr[j] += 1
            elif v == "-" or soort_van(v):
                soort[j] += 1
    uit = {}
    if nr:
        uit["nummer"] = nr.most_common(1)[0][0]
    if soort:
        uit["soort"] = soort.most_common(1)[0][0]
    return uit


def cel(rij, j):
    return str(rij[j]).strip() if j is not None and j < len(rij) and rij[j] is not None else ""


def lees_alles(token=None):
    """Alle rijen van alle DE-sheets. Geeft (rijen, compleet) terug; compleet=False als een sheet niet te lezen was.

    Elke rij: sheet, tab, rij (echt rijnummer), soort (locatie/voertuig/-/''), nummer, locatie, roepnummer,
    afkorting, type, kenteken, bijzonderheden, extra, dienst, regio, foto, coord, intern.
    Lege rijen en rijen met alleen dienst/regio (scheidingsrijen) worden overgeslagen.
    """
    token = token or sa_token()
    rijen, compleet = [], True
    for sc in config():
        sid = os.getenv(sc["id_env"], "")
        if not sid:
            print(f"{sc['naam']}: geen {sc['id_env']} ingesteld")
            compleet = False
            continue
        try:
            tabs = tabbladen(sid, sc, token)
            alle = waarden(sid, [t["titel"] for t in tabs], token)
        except Exception as e:
            print(f"{sc['naam']}: lezen mislukt ({e})")
            compleet = False
            continue
        for titel, values in alle.items():
            kop, idx = kop_index(values)
            if kop < 0:
                continue
            KOLOMMEN[(sc["naam"], titel)] = dict(idx)
            for nr, rij in enumerate(values, start=1):
                if nr <= kop + 1:
                    continue
                r = {veld: cel(rij, j) for veld, j in idx.items()}
                if not (r.get("locatie") or r.get("roepnummer") or r.get("type") or r.get("kenteken")):
                    continue
                r["soort"] = soort_van(r.get("soort"))
                r.update({"sheet": sc["naam"], "tab": titel, "rij": nr})
                for veld in KOPPEN.values():
                    r.setdefault(veld, "")
                rijen.append(r)
    return rijen, compleet


def waar(r):
    return r["tab"] if r["tab"] == r["sheet"] else f"{r['sheet']} / {r['tab']}"


def naam(r):
    return " · ".join(x for x in (r.get("locatie"), r.get("roepnummer"), r.get("afkorting") or r.get("type")) if x)[:90] or "(leeg)"


# ---------- Discord ----------

def webhook(*namen):
    for n in namen:
        if os.getenv(n):
            return os.getenv(n)
    return ""


def csv_bytes(kop, regels):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(kop)
    for r in regels:
        w.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def stuur(url, embeds, bestanden=None, gebruiker="[DE] HulpdienstVoertuigenBeNeLux"):
    """Eén Discord-bericht (max 10 embeds). bestanden: {naam: bytes}. Geeft True bij succes."""
    if not url:
        print("  Geen webhook ingesteld; niets verstuurd.")
        return False
    payload = {"username": gebruiker, "embeds": embeds[:10]}
    files = {f"files[{i}]": (n, b, "text/csv") for i, (n, b) in enumerate((bestanden or {}).items())}
    for poging in range(3):
        r = requests.post(url, data={"payload_json": json.dumps(payload)}, files=files or None, timeout=60)
        if r.status_code == 429 and poging < 2:
            time.sleep(float(r.headers.get("Retry-After", "5")) + 1)
            continue
        time.sleep(2)
        if r.status_code >= 400:
            print(f"  Discord: HTTP {r.status_code} {r.text[:120]}")
        return r.status_code in (200, 204)
    return False


def lees_json(pad, standaard):
    try:
        with open(pad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return standaard


def schrijf_json(pad, data):
    os.makedirs(os.path.dirname(pad), exist_ok=True)
    with open(pad, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=isinstance(data, dict))
