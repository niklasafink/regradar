#!/usr/bin/env python3
"""Stundenlauf: veröffentlichte Links auf tote Seiten prüfen, jeden einmal im Monat.

Regelbasiert, ohne KI und damit ohne Tokenkosten. Je Lauf nur eine kleine
Portion mit Pause je Host (cssf.lu sperrt die IP nach vielen Abrufen).
Tot ist ein Link bei HTTP 404/410, bei Weiterleitung auf die Startseite oder
eine Fehlerseite, oder wenn mehrere Adressen eines Hosts auf dieselbe Seite
umgeleitet werden (so ist am 29.11.2026 der KPMG-Hub verschwunden).
Bot-Sperren (403, 429, 202), Serverfehler und Zeitüberschreitungen bleiben
„unklar“ und gelten nie als tot.

Folge: Tote Kanzlei-Artikel werden unterdrückt und fallen beim nächsten Export
raus. Tote Primärquellen meldet die Überwachungs-Mail (health.py); dort wird
keine Meldung automatisch gelöscht.

Aufruf: python3 linkcheck.py [--all]  (--all: alles Fällige in einem Durchgang)
"""
import collections
import concurrent.futures as cf
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
STATE = os.path.join(HERE, "data", "linkcheck.json")
SOURCES = ["web/lib/live.json", "web/lib/data.ts", "web/lib/rich.json"]
UA = "Mozilla/5.0 (compatible; regradar-linkcheck/1.0)"
EVERY_DAYS = 30
PER_RUN, PER_HOST = 120, 8
PAUSE = {"www.cssf.lu": 8.0}
ALL_CAP = {"www.cssf.lu": 30}  # auch bei --all, wegen der IP-Sperre
# Nicht prüfbar: eigene Seiten, Namensräume, EUR-Lex (antwortet Abrufen mit 202).
SKIP_HOSTS = {"www.regradar.de", "regradar.de", "eur-lex.europa.eu", "www.w3.org", "schema.org",
              "publications.europa.eu", "data.legilux.public.lu"}
GONE_PATH = re.compile(r"(^|/)(404|not-?found|page-not-found|seite-nicht-gefunden|error)(\.\w+)?/?$", re.I)
GONE_TITLE = re.compile(r"\b404\b|seite (wurde )?nicht gefunden|page (was )?not found|page introuvable", re.I)
GATE = re.compile(r"login|signin|consent|captcha|challenge|cookie", re.I)


def classify(code, url, final, title):
    """(Ergebnis, Grund): „dead“, „ok“ oder „unknown“."""
    if code in (404, 410):
        return "dead", "HTTP {}".format(code)
    if code != 200:
        return "unknown", "HTTP {}".format(code)
    a, b = urlsplit(url), urlsplit(final or url)
    if GATE.search(final or ""):
        return "unknown", "Anmelde- oder Zustimmungsseite"
    if GONE_PATH.search(b.path) and not GONE_PATH.search(a.path):
        return "dead", "Weiterleitung auf Fehlerseite " + final
    if b.path in ("", "/") and not b.query and (a.path not in ("", "/") or a.query):
        return "dead", "Weiterleitung auf die Startseite " + final
    if GONE_TITLE.search(title or ""):
        return "dead", "Seitentitel meldet fehlende Seite"
    return "ok", ""


def shared_targets(state, minimum=3):
    """Umgeleitete Links, deren Ziel sich mindestens `minimum` Adressen teilen."""
    by_target = collections.defaultdict(list)
    for url, e in state.items():
        final = e.get("final") or ""
        strip = lambda u: re.sub(r"^https?://(www\.)?|[?#].*$|/$", "", u)
        if e.get("res") == "ok" and final and strip(final) != strip(url):
            by_target[strip(final)].append(url)
    return {u: t for t, urls in by_target.items() if len(urls) >= minimum for u in urls}


def published_urls():
    urls = set()
    for name in SOURCES:
        with open(os.path.join(REPO, name), encoding="utf-8") as f:
            urls |= set(re.findall(r'"(https?://[^"\s\\]+)"', f.read()))
    return {u for u in urls if urlsplit(u).netloc not in SKIP_HOSTS and "${" not in u}


def fetch(url):
    with tempfile.NamedTemporaryFile() as f:
        r = subprocess.run(["curl", "-sL", "--max-time", "25", "--max-filesize", "5000000", "-A", UA,
                            "-o", f.name, "-w", "%{http_code} %{url_effective}", url],
                           capture_output=True, text=True)
        code, _, final = r.stdout.partition(" ")
        body = open(f.name, "rb").read(60000).decode("utf-8", "ignore")
    m = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
    return int(code or 0), final, m.group(1) if m else ""


def pick(urls, state, now, everything):
    limit = (now - dt.timedelta(days=EVERY_DAYS)).isoformat()
    due = sorted((u for u in urls if state.get(u, {}).get("at", "") < limit),
                 key=lambda u: (state.get(u, {}).get("at", ""), u))
    hosts, out = collections.Counter(), []
    for u in due:
        h = urlsplit(u).netloc
        if hosts[h] < (ALL_CAP.get(h, 10000) if everything else PER_HOST):
            hosts[h] += 1
            out.append(u)
    return out if everything else out[:PER_RUN]


def check_host(urls):
    out = {}
    for i, u in enumerate(urls):
        if i:
            time.sleep(PAUSE.get(urlsplit(u).netloc, 1.0))
        code, final, title = fetch(u)
        res, why = classify(code, u, final, title)
        out[u] = {"res": res, "why": why, "final": final}
    return out


def suppress_big4(conn, dead):
    """Tote Kanzlei-Artikel aus dem Export nehmen; wieder erreichbare freigeben."""
    from regradar.dedup import ensure_tables
    ensure_tables(conn)
    conn.execute("DELETE FROM dedup_suppressed WHERE kind='big4' AND reason='toter Link'")
    hidden = set()
    for r in conn.execute("SELECT article_id, url FROM big4_articles").fetchall():
        if r[1] in dead:
            conn.execute("INSERT OR IGNORE INTO dedup_suppressed VALUES ('big4',?,?,'toter Link',?)",
                         (r[0], r[0], dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")))
            hidden.add(r[1])
    conn.commit()
    return hidden


def main():
    from regradar import db as dbmod
    try:
        with open(STATE, encoding="utf-8") as f:
            state = json.load(f).get("urls", {})
    except (OSError, ValueError):
        state = {}
    now = dt.datetime.utcnow()
    urls = published_urls()
    todo = pick(urls, state, now, "--all" in sys.argv)
    if todo:
        hosts = collections.defaultdict(list)
        for u in todo:
            hosts[urlsplit(u).netloc].append(u)
        with cf.ThreadPoolExecutor(max_workers=8) as pool:
            for result in pool.map(check_host, hosts.values()):
                for u, e in result.items():
                    state[u] = {**e, "at": now.isoformat(timespec="seconds")}
    shared = shared_targets(state)
    dead = {u: e["why"] for u, e in state.items() if e["res"] == "dead"}
    dead.update({u: "mit anderen Adressen umgeleitet auf " + t for u, t in shared.items()})
    conn = dbmod.connect()
    try:
        hidden = suppress_big4(conn, set(dead))
    finally:
        conn.close()
    # Gemeldet wird nur, was noch veröffentlicht ist und nicht automatisch entfällt.
    report = [{"url": u, "why": w} for u, w in sorted(dead.items()) if u in urls and u not in hidden]
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"urls": state, "dead": report}, f, ensure_ascii=False, indent=1)
    os.replace(STATE + ".tmp", STATE)
    print("[linkcheck] {} geprüft, {} veröffentlichte Links, {} Kanzlei-Links ausgeblendet, {} tote Quellen zu melden".format(
        len(todo), len(urls), len(hidden), len(report)), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
