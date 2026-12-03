#!/usr/bin/env python3
"""Grundübersicht „Gesamtes Rahmenwerk umsetzen“ aus dem Rechtstext.

Ein claude -p-Aufruf (Sonnet, Claude-Abo) je Rahmenwerk; Ergebnis in
web/lib/overview.json. Was spätere Meldungen ergänzen, rechnet die Website
selbst aus live.json und rich.json (web/lib/overview.ts), ohne neuen Aufruf.

Neue Pläne sind Entwürfe ("draft") und auf der Website unsichtbar, bis das Feld
entfernt ist. update_plans() (Stundenlauf) ergänzt jeden Plan um die Pflichten,
die spätere Meldungen (z. B. neue RTS) hinzufügen; der Grundtext bleibt unverändert.

Aufruf: python3 -I scraper/framework_overview.py <rahmenwerk-id> <CELEX> [<CELEX> ...]
        python3 -I scraper/framework_overview.py --update
"""
import datetime as dt
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import richpages as rp  # noqa: E402
from regradar import claudellm, departments  # noqa: E402

OUT = os.path.join(HERE, "..", "web", "lib", "overview.json")
RICH = os.path.join(HERE, "..", "web", "lib", "rich.json")
DATA_TS = os.path.join(HERE, "..", "web", "lib", "data.ts")
BATCH = 8  # Meldungen je Aufruf
STATES = ("Konsultation", "Entwurf vorgelegt", "erlassen")
MAX_CHARS = 450000  # rund 120.000 Tokens je Aufruf

SYSTEM = """Du bist Fachredakteur von Regulatory Radar. Leser ist ein Compliance-Officer, der heute den GESAMTEN Rechtsakt in seinem Finanzinstitut umsetzen muss. Du erstellst aus dem Rechtstext (QUELLE) seinen Umsetzungsplan.

Regeln:
- Nur Fakten aus QUELLE. Nichts aus dem Gedächtnis. Was fehlt, lässt du weg.
- Vollständig: Jede Pflicht, die ein Institut trifft, gehört in genau ein Paket. Pflichten, die nur Behörden, Mitgliedstaaten oder ausschließlich Nichtfinanzunternehmen treffen, lässt du weg.
- Jeder Auftrag im Rechtstext an AMLA, EBA, ESMA, EIOPA oder die Kommission (RTS, ITS, delegierte Rechtsakte, Leitlinien), der Institute betrifft, steht in mandates und im passenden Paket.
- Daten im Format TT.MM.JJJJ und nur, wenn sie in QUELLE stehen.
- Fundstellen abgekürzt: Art., Abs., Buchst., Kap.
- Lesbarkeit ist Pflicht: Jeder Stichpunkt in obligations und steps hat 1 bis höchstens 3 kurze Sätze, je Satz höchstens 30 Wörter, zusammen höchstens 350 Zeichen. Ein Thema je Stichpunkt. Keine Schachtelsätze, keine Klammerketten, keine Semikolon-Ketten.
- Deutsch, ganze Sätze, aktiv, kurz. Keine Gedankenstrich-Einschübe, keine Mittelpunkte, keine Versalien.

Antworte nur mit einem JSON-Objekt:
summary: 4 bis 6 Stichpunkte, die zusammen alles Relevante abdecken (was, für wen, Kernpflichten, Geltungsbeginn und Fristen), je 1 bis höchstens 3 Sätze.
what: 2 bis 4 Sätze, was der Rechtsakt regelt und was er ablöst.
audience: 2 bis 8 Objekte {name, detail}: welche Institute und in welchem Umfang.
packages: 8 bis 16 Objekte in sinnvoller Umsetzungsreihenfolge {title (max. 80 Zeichen), refs (max. 80 Zeichen), obligations (3 bis 8 Stichpunkte: was gilt, mit den wichtigen Schwellen, Zahlen, Fristen), steps (3 bis 8 Stichpunkte: was das Institut tun muss und welches Ergebnis vorliegen soll), documents (0 bis 6 Namen von Richtlinien, Verfahren oder Nachweisen), departments (1 bis 5 Namen)}.
mandates: Liste {title (max. 140 Zeichen: Gegenstand), type ("RTS"|"ITS"|"Leitlinien"|"delegierter Rechtsakt"|"Durchführungsrechtsakt"), body (wer erlässt), ref (Art. und Abs.), due (TT.MM.JJJJ oder leer), package (title des Pakets)}.
timeline: Objekte {date, short (max. 28 Zeichen, für eine Grafik), label (max. 120 Zeichen), ref}: Inkrafttreten, Geltungsbeginn, Übergangsfristen, Prüftermine.
Sprich nie über deine Quelle oder ihre Lücken (verboten: „Die Quelle nennt nicht“, „Der Text enthält nicht“, Listen offener Punkte, Hinweise auf unklare Verweise)."""


def legal_text(celex: str) -> tuple:
    """Verfügender Teil (ohne Erwägungsgründe) aus Cellar, deutsch."""
    req = urllib.request.Request(
        "https://publications.europa.eu/resource/celex/" + urllib.parse.quote(celex),
        headers={"Accept": "application/xhtml+xml", "Accept-Language": "deu", "User-Agent": rp.UA})
    text = rp.text_of(urllib.request.urlopen(req, timeout=120).read().decode("utf-8", "ignore"))
    start = re.search(r"HABEN FOLGENDE (VERORDNUNG|RICHTLINIE) ERLASSEN|HAT FOLGENDE (VERORDNUNG|RICHTLINIE) ERLASSEN", text)
    if not start and celex.startswith("0") and "-" in celex:
        # Konsolidierte Fassung: kein Erlassvermerk, der Text beginnt mit Titel/Kapitel I oder Artikel 1.
        start = re.search(r"Artikel\s+1\s+(?=[A-ZÄÖÜ])", text)
        if start:
            body = re.sub(r"\s*[▼►◄][A-Z]?\d*\s*", " ", text[start.start():])
            return body, "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:" + celex
    if not start:
        raise RuntimeError("{}: verfügender Teil nicht gefunden".format(celex))
    return text[start.start():], "https://eur-lex.europa.eu/legal-content/DE/TXT/?uri=CELEX:" + celex


UPDATE_SYSTEM = """Du pflegst den Umsetzungsplan eines Rahmenwerks für Compliance-Officer. Du bekommst die Pakete des Plans (aus dem Basisrechtsakt) und neue MELDUNGEN, z. B. zu RTS, ITS oder Leitlinien.

Je Meldung entscheidest du: Fügt ihr Dokument Pflichten für Institute hinzu oder konkretisiert oder ändert es Pflichten des Plans? Wenn nein (reine Behördenpflicht, Interview, Statistik, Termin, Wiederholung des Basisrechtsakts), kommt für sie kein Eintrag.
- Nur Fakten aus der Meldung. Nur das Neue gegenüber dem Plan, nichts wiederholen.
- status "Entwurf" bei Konsultationen, Entwürfen und noch nicht erlassenen oder nicht anwendbaren Vorschlägen, sonst "final".
- package ist wörtlich ein Pakettitel aus dem Plan. Passt keiner, nimm einen kurzen neuen Titel.
- obligations (was gilt neu) und steps (wer in der Bank was ändern muss, mit Abteilung): je 1 bis 5 Einträge aus 1 bis höchstens 3 kurzen Sätzen, höchstens 350 Zeichen. Deutsch, aktiv.
- Die Website setzt die Einträge zu einem Fließtext zusammen: ganze Sätze, die aufeinander folgen können. Keine Artikel- oder Paragrafenangaben, keine Checklisten-Sprache. Sage, was gegenüber dem Plan neu ist.

Zusätzlich: Ändert eine Meldung den Stand eines Auftrags (RTS, ITS, Leitlinie, Rechtsakt) aus AUFTRÄGE, nennst du ihn in status mit der Nummer des Auftrags und status "Konsultation", "Entwurf vorgelegt" oder "erlassen".

Antworte nur mit JSON: {"additions": [{"slug", "status", "package", "obligations": [], "steps": []}], "status": [{"id", "status", "note", "slug"}]}"""


def ask(system: str, user: str) -> dict:
    req = urllib.request.Request("http://claude", data=json.dumps({"messages": [
        {"role": "system", "content": system}, {"role": "user", "content": user}]}).encode())
    os.environ["LLM_BACKEND"] = "claude"
    raw = claudellm.urlopen(req, timeout=1200, model="sonnet")
    return json.loads(json.loads(raw.read())["choices"][0]["message"]["content"])


def load(path: str) -> dict:
    try:
        return json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        return {}


def atomic_dump(path: str, obj) -> None:
    """Schreibt über eine Temp-Datei, damit parallele Leser nie eine halbe Datei sehen."""
    tmp = "{}.{}.tmp".format(path, os.getpid())
    with io.open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def save(store: dict) -> None:
    departments.apply(store)
    atomic_dump(OUT, dict(sorted(store.items())))


def scope_of(fw: str, data_ts: str) -> set:
    """Rahmenwerk samt Kindern; neue Kinder (z. B. ein neuer RTS) zählen sofort mit."""
    return {fw} | set(re.findall(r'id:\s*"([a-z0-9]+)"[^\n]*\n?[^\n]*?parent:\s*"{}"'.format(fw), data_ts))


def pending(plan: dict, scope: set, rich: dict) -> list:
    """Meldungen mit Detailseite, die noch nicht in den Plan eingearbeitet sind."""
    done = set(plan.get("processed", []))
    out = [s for s in rich if s not in done
           and (m := re.match(r"(.*?)-\d{4}-\d{2}-\d{2}-", s)) and m.group(1) in scope]
    return sorted(out, key=lambda s: re.search(r"\d{4}-\d{2}-\d{2}", s).group(0))


def valid_additions(found: list, plan: dict, slugs: list) -> list:
    out = []
    for a in found:
        if a.get("slug") in slugs and a.get("package") and a.get("obligations") and a.get("status") in ("Entwurf", "final"):
            out.append({"slug": a["slug"], "status": a["status"], "package": a["package"],
                        "obligations": list(a["obligations"]), "steps": list(a.get("steps") or [])})
    return out


def update_plans() -> int:
    """Alle Pläne um noch nicht eingearbeitete Meldungen ergänzen. Rückgabe: neue Ergänzungen."""
    store, rich = load(OUT), load(RICH)
    data_ts = open(DATA_TS, encoding="utf-8").read()
    added = 0
    for fw, plan in store.items():
        todo = pending(plan, scope_of(fw, data_ts), rich)
        for i in range(0, len(todo), BATCH):
            batch = todo[i:i + BATCH]
            msgs = [{"slug": s, **{k: rich[s].get(k) for k in ("h1", "summary", "changes", "impact_analysis", "timeline")}}
                    for s in batch]
            found = ask(UPDATE_SYSTEM, "PAKETE:\n" + json.dumps(
                # Gekürzt: Der volle Plan wäre je Aufruf mehrfach so groß.
                [{"title": p["title"], "refs": p["refs"], "obligations": [o[:160] for o in p["obligations"]]}
                 for p in plan["packages"]], ensure_ascii=False)
                + "\n\nAUFTRÄGE:\n" + json.dumps(
                    [{"id": n, **{k: m.get(k) for k in ("type", "ref", "title", "status")}}
                     for n, m in enumerate(plan.get("mandates", []))], ensure_ascii=False)
                + "\n\nMELDUNGEN:\n" + json.dumps(msgs, ensure_ascii=False))
            for s in found.get("status") or []:
                if s.get("slug") in batch and s.get("status") in STATES and str(s.get("id", "")).isdigit() \
                        and int(s["id"]) < len(plan.get("mandates", [])):
                    plan["mandates"][int(s["id"])].update(status=s["status"], note=s.get("note", ""), slug=s["slug"])
            if not isinstance(found.get("additions"), list):
                raise RuntimeError(fw + ": Antwort ohne additions")
            new = valid_additions(found["additions"], plan, batch)
            plan.setdefault("additions", []).extend(new)
            plan.setdefault("processed", []).extend(batch)
            added += len(new)
            save(store)  # nach jedem Paket, damit ein Abbruch nichts doppelt kostet
            print("{}: {} Meldungen geprüft, {} Ergänzungen".format(fw, len(batch), len(new)), flush=True)
    return added


def check(data: dict, source: str) -> int:
    """Pflichtfelder prüfen; Daten, die nicht im Rechtstext stehen, entfernen."""
    for key in ("summary", "what", "audience", "packages", "mandates", "timeline"):
        if not data.get(key):
            raise RuntimeError("Feld fehlt: " + key)
    if isinstance(data["what"], list):
        data["what"] = " ".join(data["what"])
    for p in data["packages"]:
        if not (p.get("title") and p.get("obligations") and p.get("steps")):
            raise RuntimeError("Paket unvollständig: {}".format(p.get("title")))
        p.setdefault("documents", [])
        p.setdefault("departments", [])
    allowed = rp.dates_in(source)

    def known(value):
        m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", value or "")
        return bool(m) and tuple(map(int, m.groups())) in allowed

    before = len(data["timeline"])
    data["timeline"] = [t for t in data["timeline"] if known(t.get("date"))]
    dropped = before - len(data["timeline"])
    for m in data["mandates"]:
        if m.get("due") and not known(m["due"]):
            m["due"], dropped = "", dropped + 1
    data["timeline"].sort(key=lambda t: t["date"].split(".")[::-1])
    return dropped


def main(fw: str, celexes: list) -> None:
    sources, blocks = [], []
    for celex in celexes:
        text, url = legal_text(celex)
        kind = {"R": "VO", "L": "RL"}.get(celex[5], "Rechtsakt")
        label = "{} (EU) {}/{} auf EUR-Lex".format(kind, celex[1:5], int(celex[6:]))
        sources.append({"label": label, "url": url})
        blocks.append("{} | {}\n{}".format(label, url, text))
    source = "\n\n".join(blocks)
    if len(source) > MAX_CHARS:
        # Nie still kürzen: eine unvollständige Gesamtübersicht ist schlimmer als keine.
        raise RuntimeError("Rechtstext zu lang für einen Aufruf: {} Zeichen".format(len(source)))
    data = ask(SYSTEM, "QUELLE:\n" + source)
    dropped = check(data, source)
    data.update(sources=sources, stand=dt.date.today().strftime("%d.%m.%Y"), draft=True)
    store = load(OUT)
    store[fw] = data
    save(store)
    print("ok {}: {} Pakete, {} Aufträge, {} Termine, {} Daten verworfen".format(
        fw, len(data["packages"]), len(data["mandates"]), len(data["timeline"]), dropped))


if __name__ == "__main__":
    if sys.argv[1:] == ["--update"]:
        update_plans()
        sys.exit(0)
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2:])
