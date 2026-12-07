#!/usr/bin/env python3
"""Gör schedule.json och leaderboard.enc.json av schemarader från SoftOne.

Raderna kommer antingen direkt från SoftOne (tools/softone_sync.py, det vanliga) eller
från en export med bladet "Alla pass":

    PASSKOLLEN_KOD=... python3 tools/build_data.py export1.xlsx [export2.xlsx ...]

Senare filer vinner över tidigare för de datum de täcker.
schedule.json innehåller bara personerna i PEOPLE.
leaderboard.enc.json innehåller summor per person och månad, med initialer för kollegorna,
krypterade med koden i miljövariabeln PASSKOLLEN_KOD. Koden ska aldrig skrivas in i repot.
Utan kod skrivs ingen topplista. Kräver: pip install cryptography (och openpyxl för exporter)
"""
import sys, os, json, base64, datetime, collections, pathlib

ITER = 250000


def encrypt(obj, code):
    """AES-GCM med nyckel från PBKDF2-SHA256. Samma steg baklänges finns i unlockBoard() i index.html."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITER).derive(code.strip().lower().encode("utf-8"))
    ct = AESGCM(key).encrypt(iv, json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), None)
    b64 = lambda b: base64.b64encode(b).decode("ascii")
    return {"v": 1, "iter": ITER, "salt": b64(salt), "iv": b64(iv), "ct": b64(ct)}

PEOPLE = {"Anton": "anton", "Elvin": "elvin"}  # förnamn i SoftOne -> nyckel i appen
ROOT = pathlib.Path(__file__).resolve().parent.parent


def mins(hhmm):
    h, m = str(hhmm)[:5].split(":")
    return int(h) * 60 + int(m)


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    return datetime.date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def special_days(y):
    """Röda dagar (100 % hela dagen) och aftnar (räknas som lördag)."""
    E, D, td = easter(y), datetime.date, datetime.timedelta

    def sat(d):
        return d + td((5 - d.weekday()) % 7)

    red = {D(y, 1, 1), D(y, 1, 6), E - td(2), E, E + td(1), D(y, 5, 1), E + td(39), E + td(49), D(y, 6, 6),
           sat(D(y, 6, 20)), sat(D(y, 10, 31)), D(y, 12, 25), D(y, 12, 26)}
    eve = {E - td(1), E + td(48), sat(D(y, 6, 20)) - td(1), D(y, 12, 24), D(y, 12, 31)}
    return red, eve


def ob_rules(d):
    """OB-fönster i minuter på dygnet: (från, till, procent). Samma regler som obRules() i index.html."""
    red, eve = special_days(d.year)
    if d in red or d.weekday() == 6:
        return [(0, 1440, 100)]
    if d in eve or d.weekday() == 5:
        return [(0, 300, 70), (300, 360, 50), (720, 1440, 100)]
    return [(0, 300, 70), (300, 360, 50), (1095, 1200, 50), (1200, 1440, 70)]


def paid(d, start, end, breaks):
    """Betalda minuter och OB-minuter per procentsats för ett pass. Rast är obetald."""
    a, b = mins(start), mins(end)
    if b <= a:
        b += 1440
    iv = [(a, b)]
    for at, n in breaks:
        s = mins(at)
        if s < a:
            s += 1440
        nxt = []
        for lo, hi in iv:
            if lo < min(hi, s):
                nxt.append((lo, min(hi, s)))
            if hi > s + n:
                nxt.append((max(lo, s + n), hi))
        iv = nxt
    out = collections.Counter()
    for lo, hi in iv:
        out["min"] += hi - lo
        for day in (0, 1):
            l2, h2 = max(lo, day * 1440), min(hi, (day + 1) * 1440)
            if h2 <= l2:
                continue
            for f, t, pct in ob_rules(d + datetime.timedelta(day)):
                s, e = max(l2, f + day * 1440), min(h2, t + day * 1440)
                if e > s:
                    out["ob%d" % pct] += e - s
    return out


def read(path):
    import openpyxl
    ws = openpyxl.load_workbook(path, data_only=True)["Alla pass"]
    it = ws.iter_rows(values_only=True)
    head = [str(c or "").strip() for c in next(it)]
    col = {n: head.index(n) for n in ["Datum", "Medarbetare", "Start", "Slut", "Avdelning", "Typ", "Frånvaroorsak", "Raster (start+min)"]}
    rows = []
    for r in it:
        if not r or r[col["Datum"]] is None:
            continue
        d = r[col["Datum"]]
        d = d.date() if isinstance(d, datetime.datetime) else datetime.date.fromisoformat(str(d)[:10])
        br = [(p.split("+")[0][:5], int(p.split("+")[1])) for p in str(r[col["Raster (start+min)"]] or "").split() if "+" in p]
        rows.append({"date": d, "name": str(r[col["Medarbetare"]] or ""), "start": r[col["Start"]], "end": r[col["Slut"]],
                     "role": r[col["Avdelning"]], "typ": r[col["Typ"]], "why": r[col["Frånvaroorsak"]], "breaks": br})
    return rows


def initials(names):
    """A.P. för Alice P. Krockar två löses det med två bokstäver ur förnamnet."""
    short = {n: ".".join(p[0] for p in n.split()) + "." for n in names}
    dup = [k for k, v in collections.Counter(short.values()).items() if v > 1]
    for n in names:
        if short[n] in dup:
            p = n.split()
            short[n] = p[0][:2] + "." + "".join(x[0] + "." for x in p[1:])
    return short


def main(paths):
    by_date = {}
    for path in paths:
        rows = read(path)
        for d in {r["date"] for r in rows}:
            by_date[d] = []
        for r in rows:
            by_date[r["date"]].append(r)
    print(build([r for d in sorted(by_date) for r in by_date[d]]))


def build(rows):
    """rows: dict med date, name, start, end, role, typ ("Pass" för arbetspass), why, breaks [(hh:mm, min)]."""
    shifts = []
    for r in rows:
        who = PEOPLE.get(r["name"].split(" ")[0])
        if not who or not r["start"] or not r["end"]:
            continue
        s = {"who": who, "date": r["date"].isoformat(), "start": str(r["start"])[:5], "end": str(r["end"])[:5]}
        if r["role"]:
            s["role"] = str(r["role"])
        if r["breaks"]:
            s["breaks"] = [list(b) for b in r["breaks"]]
        if r["typ"] != "Pass":
            s["off"] = str(r["why"] or r["typ"])
        shifts.append(s)
    shifts.sort(key=lambda s: (s["date"], s["start"], s["who"]))
    now = datetime.datetime.now(datetime.timezone.utc).astimezone().replace(microsecond=0).isoformat()
    (ROOT / "schedule.json").write_text(json.dumps(
        {"updated": now, "source": "softone", "place": "Coop Gubbängen", "shifts": shifts}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    work = [r for r in rows if r["typ"] == "Pass" and r["start"] and r["end"]]
    short = initials(sorted({r["name"] for r in work}))
    months = {}
    for r in work:
        ym = r["date"].isoformat()[:7]
        m = months.setdefault(ym, {"from": r["date"], "to": r["date"], "p": {}})
        m["from"], m["to"] = min(m["from"], r["date"]), max(m["to"], r["date"])
        who = PEOPLE.get(r["name"].split(" ")[0])
        key = who or short[r["name"]]
        p = m["p"].setdefault(key, collections.Counter())
        p.update(paid(r["date"], r["start"], r["end"], r["breaks"]))
    out = {}
    for ym, m in sorted(months.items()):
        people = []
        for key, c in m["p"].items():
            row = {"min": c["min"], "ob50": c["ob50"], "ob70": c["ob70"], "ob100": c["ob100"]}
            row["who" if key in PEOPLE.values() else "n"] = key
            people.append(row)
        people.sort(key=lambda p: -(p["min"] + .5 * p["ob50"] + .7 * p["ob70"] + p["ob100"]))
        out[ym] = {"from": m["from"].isoformat(), "to": m["to"].isoformat(), "rows": people}
    code = os.environ.get("PASSKOLLEN_KOD", "")
    if code:
        (ROOT / "leaderboard.enc.json").write_text(json.dumps(encrypt({"updated": now, "months": out}, code)) + "\n", encoding="utf-8")
    return "pass: %d  topplista: %s" % (len(shifts), ", ".join("%s (%d personer)" % (k, len(v["rows"])) for k, v in out.items()) if code else "hoppades över, PASSKOLLEN_KOD saknas")


if __name__ == "__main__":
    main(sys.argv[1:])
