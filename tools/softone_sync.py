#!/usr/bin/env python3
"""Hämtar schemat från SoftOne GO och bygger schedule.json och leaderboard.enc.json.

    SOFTONE_USER=... SOFTONE_PASS=... PASSKOLLEN_KOD=... python3 tools/softone_sync.py

Loggar in som en vanlig användare, läser vyn Planering > Aktivt schema (samma data som
syns i webbläsaren) och lämnar raderna till build_data.build(). Inget sparas utöver de två
filerna, och inget om enskilda personer skrivs ut: loggen i GitHub Actions är offentlig.
Inloggningsuppgifterna ska bara finnas som miljövariabler, aldrig i repot.
Perioden är förra månadens första dag till och med 120 dagar framåt.
"""
import os, sys, re, json, html, datetime, urllib.request, urllib.parse, urllib.error, http.cookiejar

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_data

LOGIN = "https://go.softone.se/account/login"
APP = "https://app.softone.se"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"


class Stop(Exception):
    pass


def client():
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    op.addheaders = [("User-Agent", UA), ("Accept-Language", "sv-SE,sv;q=0.9")]

    def call(url, data=None, headers=None, what=""):
        if isinstance(data, dict):
            data = urllib.parse.urlencode(data).encode()
        try:
            with op.open(urllib.request.Request(url, data=data, headers=headers or {}), timeout=90) as r:
                return r.geturl(), r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            raise Stop("%s: SoftOne svarade %d" % (what, e.code))
        except (urllib.error.URLError, TimeoutError) as e:
            raise Stop("%s: ingen kontakt med SoftOne (%s)" % (what, getattr(e, "reason", e)))
    return call


def attr(tag, name):
    m = re.search(r"""\b%s=(["'])(.*?)\1""" % name, tag, re.I | re.S)
    return html.unescape(m.group(2)) if m else None


def hidden(page):
    """Dolda fält i ett formulär: {namn: värde}."""
    out = {}
    for tag in re.findall(r"<input\b[^>]*>", page, re.I):
        if attr(tag, "name") is not None and (attr(tag, "type") or "").lower() == "hidden":
            out[attr(tag, "name")] = attr(tag, "value") or ""
    return out


def login(call, user, password):
    url, page = call(LOGIN, what="inloggningssidan")
    form = hidden(page)
    if "__RequestVerificationToken" not in form:
        raise Stop("inloggningssidan ser inte ut som väntat (SoftOne kan ha ändrat den)")
    form.update(username=user, password=password)
    url, page = call(url, form, what="inloggning")
    for _ in range(3):  # SoftOne skickar inloggningen vidare till appen med ett formulär som postas av sig självt
        form = re.search(r"<form\b[^>]*>", page, re.I)
        action = attr(form.group(0), "action") if form else None
        if not action or "signin-oidc" not in action:
            break
        url, page = call(urllib.parse.urljoin(url, action), hidden(page), what="inloggning, steg 2")
    if urllib.parse.urlparse(url).netloc != "app.softone.se" or "/soe/" not in url:
        if "account/login" in url.lower():
            raise Stop("inloggningen nekades: fel användarnamn eller lösenord, eller så kräver SoftOne något mer")
        raise Stop("inloggningen hamnade på en oväntad sida")
    company = re.search(r"[?&]c=(\d+)", url)
    if not company:
        raise Stop("hittade inget företags-id efter inloggningen")
    return company.group(1)


def fetch(call, company, start, end):
    _, page = call("%s/soe/time/schedule/planning/schedule/default.aspx?c=%s" % (APP, company), what="schemasidan")
    key = re.search(r"soeParameters:\s*'([^']+)'", page)
    nr = re.search(r"loginName:\s*'([^']*)'", page)
    if not key:
        raise Stop("schemasidan ser inte ut som väntat (SoftOne kan ha ändrat den)")
    head = {"soeparameters": key.group(1), "Accept": "application/json", "Content-Type": "application/json;charset=UTF-8"}
    a, b = start.strftime("%Y%m%dT000000"), end.strftime("%Y%m%dT235959")
    _, body = call("%s/api/Time/Employee/Planning/null/null/true/false/true/false/false/%s/%s/false/2" % (APP, a, b),
                   headers=head, what="personallistan")
    people = json.loads(body)
    me = [p["employeeId"] for p in people if nr and str(p.get("employeeNr")) == nr.group(1)]
    if not people or not me:
        raise Stop("personallistan var tom eller saknade den inloggade")
    ask = {"employeeId": me[0], "dateFrom": start.strftime("%Y-%m-%dT00:00:00.000Z"), "dateTo": end.strftime("%Y-%m-%dT23:59:59.000Z"),
           "employeeIds": [p["employeeId"] for p in people], "planningMode": 1, "displayMode": 2,
           "includeSecondaryCategories": False, "includeBreaks": True, "includeGrossNetAndCost": False, "includePreliminary": False,
           "includeEmploymentTaxAndSupplementChargeCost": False, "includeShiftRequest": True, "includeAbsenceRequest": True,
           "checkToIncludeDeliveryAdress": False, "timeScheduleScenarioHeadId": None, "includeHolidaySalary": False,
           "includeLeisureCodes": False, "includeDocumentSigningStatus": True}
    _, body = call(APP + "/api/Time/Schedule/Shift/Search/", json.dumps(ask).encode(), head, what="schemat")
    return json.loads(body)


def rows(shifts, start, end):
    """SoftOnes pass -> raderna build_data.build() vill ha (samma som exportens blad "Alla pass")."""
    out = []
    for s in shifts:
        d = datetime.date.fromisoformat(s["actualDate"][:10])
        if not start <= d <= end:
            continue
        why, role = s.get("timeDeviationCauseName") or None, s.get("shiftTypeName") or None
        if s.get("isHiddenEmployee"):
            typ = "Ledigt pass"
        elif why:
            typ = "Frånvaro" if role else "Frånvaro heldag"
        else:
            typ = "Pass"
        whole_day = typ == "Frånvaro heldag"
        breaks = [(s["break%dStartTime" % i][11:16], s["break%dMinutes" % i]) for i in (1, 2, 3, 4) if s.get("break%dMinutes" % i)]
        out.append({"date": d, "name": s.get("employeeName") or "", "start": None if whole_day else s["startTime"][11:16],
                    "end": None if whole_day else s["stopTime"][11:16], "role": role, "typ": typ, "why": why, "breaks": breaks})
    out.sort(key=lambda r: (r["date"], r["start"] or "", r["name"]))
    return out


def main():
    user, password = os.environ.get("SOFTONE_USER", ""), os.environ.get("SOFTONE_PASS", "")
    if not user or not password:
        raise Stop("SOFTONE_USER och SOFTONE_PASS måste vara satta")
    today = datetime.date.today()
    start = (today.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)
    end = today + datetime.timedelta(days=120)
    call = client()
    company = login(call, user, password)
    data = rows(fetch(call, company, start, end), start, end)
    work = [r for r in data if r["typ"] == "Pass"]
    ours = [r for r in work if r["name"].split(" ")[0] in build_data.PEOPLE]
    if len(work) < 50 or not ours:  # hellre behålla gårdagens filer än skriva över dem med ett trasigt svar
        raise Stop("svaret från SoftOne var misstänkt tunt (%d pass), inget skrevs" % len(work))
    print("SoftOne: %d pass i butiken, %s till %s" % (len(work), work[0]["date"], work[-1]["date"]))
    print(build_data.build(data))


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        sys.exit("Synken avbröts: %s" % e)
