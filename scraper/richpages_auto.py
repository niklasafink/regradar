#!/usr/bin/env python3
"""Stundenlauf: neue Meldungen automatisch als angereicherte Detailseite.

Holt Seiten mit offener Frist (/fristen) und aus der Live-Sitemap alle /u/-Seiten
ab CUTOFF, die noch nicht in
web/lib/rich.json stehen, und erzeugt je Meldung die Felder mit genau einem
Aufruf von claude -p (Sonnet, Claude-Abo-Kontingent: ANTHROPIC_*-Variablen
werden entfernt, keine API-Kosten). Ziel höchstens 20.000 Tokens je Meldung
(Quelltext auf 12.000 Zeichen gekürzt, ohne Thinking und Werkzeuge).
Grenzen: MAX_PER_RUN je Lauf, MAX_PER_DAY je Kalendertag. Danach Commit und
Push nur von web/lib/rich.json; Vercel deployt automatisch.
"""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import urllib.request

os.environ.setdefault("RICH_SRC_CHARS", "40000")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import framework_overview  # noqa: E402
import richpages as rp  # noqa: E402
from regradar import db as dbmod  # noqa: E402
from regradar.impact import sync_rich  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
RICH = os.path.join(REPO, "web", "lib", "rich.json")
STATE = os.path.join(HERE, "data", "rich_state.json")
CUTOFF = os.environ.get("RICH_CUTOFF", "2026-11-07")
MAX_PER_RUN = int(os.environ.get("RICH_MAX_PER_RUN", "5"))
MAX_PER_DAY = int(os.environ.get("RICH_MAX_PER_DAY", "40"))
TOKEN_BUDGET = 120000
# Ab so vielen Fehlversuchen wird die Seite gemeldet (Überwachungs-Mail) und nur noch
# einmal am Tag erneut versucht. Nichts wird dauerhaft übersprungen.
MAX_ATTEMPTS = 2
RETRY_HOURS = 24


def log(msg):
    print(f"[richpages] {msg}", flush=True)


def sitemap_slugs():
    req = urllib.request.Request(rp.BASE + "/sitemap.xml", headers={"User-Agent": rp.UA})
    xml = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "ignore")
    out = []
    for slug in re.findall(r"<loc>https://www\.regradar\.de/u/([^<]+)</loc>", xml):
        m = re.search(r"-(\d{4}-\d{2}-\d{2})-", slug)
        if m and m.group(1) >= CUTOFF:
            out.append((m.group(1), slug))
    return [s for _, s in sorted(out, reverse=True)]


def deadline_slugs():
    """Meldungen mit offener Frist oder künftigem Inkrafttreten (Seite /fristen),
    unabhängig vom CUTOFF: Hier muss das Institut noch umsetzen."""
    req = urllib.request.Request(rp.BASE + "/fristen", headers={"User-Agent": rp.UA})
    page = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "ignore")
    return list(dict.fromkeys(re.findall(r'href="/u/([^"?#]+)"', page)))


def load(path, default):
    try:
        return json.load(open(path))
    except Exception:  # noqa: BLE001
        return default


def due(state, slug, now):
    wait = state.get("pending", {}).get(slug)
    if wait and now - dt.datetime.fromisoformat(wait) < dt.timedelta(hours=RETRY_HOURS):
        return False
    if state["attempts"].get(slug, 0) < MAX_ATTEMPTS:
        return True
    last = state.get("lastTry", {}).get(slug)
    return not last or now - dt.datetime.fromisoformat(last) >= dt.timedelta(hours=RETRY_HOURS)


def main():
    today = dt.date.today().isoformat()
    rich = load(RICH, {})
    state = load(STATE, {"days": {}, "attempts": {}, "tokens": {}})
    state.setdefault("tokens", {})
    errors, last_try = state.setdefault("errors", {}), state.setdefault("lastTry", {})
    now = dt.datetime.now()
    done_today = state["days"].get(today, 0)
    if done_today >= MAX_PER_DAY:
        log(f"Tageslimit {MAX_PER_DAY} erreicht, nichts zu tun")
        return 0
    try:
        todo = [s for s in dict.fromkeys(deadline_slugs() + sitemap_slugs())
                if s not in rich and due(state, s, now)]
        todo.sort(key=lambda s: state["attempts"].get(s, 0) >= MAX_ATTEMPTS)  # neue zuerst
    except Exception as e:  # noqa: BLE001
        log(f"Sitemap nicht abrufbar: {e}")
        return 1
    todo = todo[: min(MAX_PER_RUN, MAX_PER_DAY - done_today)]
    if not todo:
        log("keine neuen Meldungen")
        return 0
    work = os.path.join(HERE, "data", "rich_work")
    added = 0
    for slug in todo:
        state["attempts"][slug] = state["attempts"].get(slug, 0) + 1
        last_try[slug] = now.isoformat(timespec="seconds")
        try:
            wd = os.path.join(work, slug[:60])
            os.makedirs(wd, exist_ok=True)
            page = rp.extract_page(slug)
            source, note = rp.fetch_source(page["orig"], wd)
            if not source and "fedlex.admin.ch" in (page["orig"] or ""):
                # Ohne Wortlaut wäre die Analyse geraten. Wird gemeldet.
                raise RuntimeError(note)
            data, usage = rp.run_model(page, source, note)
            dropped = rp.check(data, page, source)
        except Exception as e:  # noqa: BLE001
            log(f"FEHLER {slug}: {e}")
            if "usage_limit_reached" in str(e) or "rate_limit_error" in str(e):
                # Abo-Kontingent leer: kein Fehlversuch der Seite, kein Alarm; Lauf endet.
                state["attempts"][slug] = max(0, state["attempts"].get(slug, 1) - 1)
                errors.pop(slug, None)
                break
            if str(e) == rp.FEDLEX_PENDING:
                # Künftige Fassung noch nicht konsolidiert: still später erneut versuchen.
                state["attempts"][slug] = 0
                state.setdefault("pending", {})[slug] = now.isoformat(timespec="seconds")
                errors.pop(slug, None)
                continue
            errors[slug] = str(e)[:300]
            continue
        state["tokens"][slug] = usage["total"]
        errors.pop(slug, None)
        flag = "" if usage["total"] <= TOKEN_BUDGET else f" (über Budget {TOKEN_BUDGET})"
        log(f"ok {slug}: {usage['total']} Tokens{flag}, {len(dropped)} Daten verworfen, Quelle: {note}")
        rich[slug] = {**data, "meta": {"generated": today, "model": rp.MODEL, "source": note,
                                       "dropped": len(dropped), "tokens": usage["total"]}}
        added += 1
        state["days"][today] = state["days"].get(today, 0) + 1
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(state, open(STATE, "w"), ensure_ascii=False, indent=1)
    if not added:
        return 0
    # Während der Läufe geschriebene Einträge (richpages_redo, Impact) nicht überschreiben.
    rich = {**load(RICH, {}), **{s: rich[s] for s in todo if s in rich}}
    # Ein Status je Meldung: der aus IMPACT.md (llm_impact), nicht der der Detailanalyse.
    conn = dbmod.connect()
    try:
        sync_rich(conn, rich)
    finally:
        conn.close()
    json.dump(dict(sorted(rich.items())), open(RICH, "w"), ensure_ascii=False, indent=1)
    # Neue Pflichten (z. B. aus einem RTS) in den Umsetzungsplan des Rahmenwerks übernehmen.
    try:
        framework_overview.update_plans()
    except Exception as e:  # noqa: BLE001
        log(f"Umsetzungsplan nicht ergänzt (nächster Lauf mit neuer Meldung holt es nach): {e}")
    msg = f"Detailseiten: {added} neue Meldung(en) angereichert ({today})"
    for cmd in (["git", "add", "web/lib/rich.json", "web/lib/overview.json"], ["git", "commit", "-m", msg], ["git", "push", "origin", "main"]):
        r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
        if r.returncode != 0:
            log(f"{' '.join(cmd[:2])} fehlgeschlagen: {r.stderr.strip()[-300:]}")
            return 1
    log(f"{added} Seite(n) committet und gepusht")
    return 0


if __name__ == "__main__":
    sys.exit(main())
