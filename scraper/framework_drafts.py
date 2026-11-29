#!/usr/bin/env python3
"""Zweite Stufe der Gesamtübersicht: Was finale Entwürfe und Konsultationen zu
RTS, ITS und Leitlinien je Thema konkretisieren. Quellen: framework_drafts.json
(Seite der Behörde plus Muster für den Dateinamen). Ergebnis: Feld "drafts" je
Thema in web/lib/guide.json. Nur Claude-Abo, Cache in data/overview_cache/.
Nach framework_guide.py erneut ausführen.

Aufruf: python3 -I scraper/framework_drafts.py <rahmenwerk-id>
"""
import concurrent.futures as cf
import json
import os
import re
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import framework_deepen as fd  # noqa: E402
import framework_guide as fg  # noqa: E402
import framework_overview as fo  # noqa: E402
import richpages as rp  # noqa: E402
from regradar import departments  # noqa: E402

SPEC = os.path.join(HERE, "framework_drafts.json")
DOC_CHARS = 230000

WRITE = """Du ergänzt ein Kapitel eines Umsetzungsleitfadens um das, was ein Behördendokument (DOKUMENT: Entwurf eines technischen Standards oder von Leitlinien) für dieses Thema KONKRETISIERT.
""" + fg.STYLE + """
- Nur Fakten aus DOKUMENT. Maßgeblich ist der Entwurfstext selbst (draft RTS/ITS/Guidelines), nicht die Begründung, die Fragen an die Branche oder verworfene Optionen. Das Dokument ist englisch, du schreibst deutsch.
- Nur was über das KAPITEL hinausgeht und zum THEMA gehört: konkrete Datenfelder, Schwellen, Fristen, Turnusse, Kriterien, Mindestinhalte, Übergangsregeln, Nachweise. Je Punkt so konkret wie das Dokument (Zahlen nennen). Vollständig: Lass keine bankrelevante Konkretisierung zum Thema weg. Pflichten nur für Behörden lässt du weg, außer die Bank muss sich darauf einstellen.
- Es ist ein Entwurf: Schreibe "der Entwurf verlangt" oder "soll", nie so, als gälte es schon.
- 2 bis 5 Unterabschnitte mit kurzer sprechender Überschrift (ohne Artikelangaben), je 1 bis 3 Absätze.
- rows: 3 bis 10 Zeilen zusätzlicher Anpassungsbedarf, so konkret, dass die Abteilung ihn direkt umsetzen kann. Nur aus dem Dokument abgeleitet.
- Gehört nichts im Dokument zum Thema: leere Listen.

Antworte nur mit JSON:
{"intro": 1 Absatz: was das Dokument für dieses Thema regelt und ab wann es laut Dokument gelten soll,
"sections": [{"heading": Text, "paragraphs": [Absätze]}],
"rows": [{"department": Abteilungsname, "area": "Prozess"|"Kontrolle"|"Policy"|"IT und Daten", "todo": Text}]}

""" + departments.PROMPT

CHECK = """Du bist die strenge Prüfstelle eines Compliance-Leitfadens. Prüfe ENTWURF Satz für Satz gegen DOKUMENT (englisch).
Suche: (1) falsche, verschärfte oder verkürzte Aussagen, vor allem verlorene Ausnahmen, Bedingungen, Schwellen, Fristen; (2) Aussagen, die nur aus Begründung, Konsultationsfragen oder verworfenen Optionen stammen und nicht im Entwurfstext stehen; (3) Aussagen ohne Grundlage; (4) Entwurf als geltendes Recht dargestellt; (5) Anpassungsbedarf, der aus dem Dokument nicht folgt.
""" + fg.STYLE + """
Antworte nur mit JSON:
{"fixes": [{"old": wörtlicher, im ENTWURF genau so vorkommender Textausschnitt (ganzer Satz), "new": korrigierter Satz oder "" zum Streichen, "why": kurz}]}"""


def texts_of(doc: dict, workdir: str) -> str:
    raw, code = rp.get(doc["page"])
    if code != "200":
        raise RuntimeError("Seite nicht abrufbar: " + doc["page"])
    found = rp._page_documents(doc["page"], raw.decode("utf-8", "ignore"), tempfile.mkdtemp(dir=workdir), limit=10)
    picked = [t for _, label, t in found if re.search(doc["match"], label, re.I)]
    if not picked:
        raise RuntimeError("Dokument nicht gefunden: {} ({})".format(doc["match"], [f[1] for f in found]))
    return "\n\n".join(picked)[:DOC_CHARS]


def draft_of(fw: str, doc: dict, text: str, topic: dict) -> tuple:
    chapter = {k: topic[k] for k in ("title", "refs", "sections")}
    chapter["sections"] = [{"heading": s["heading"], "rule": [p["t"] for p in s["rule"]]} for s in chapter["sections"]]
    source = "DOKUMENT ({}, {}):\n{}".format(doc["title"], doc["state"], text)
    out = fd.cached(fw, WRITE, "THEMA: {} ({})\n\nKAPITEL:\n{}\n\n{}".format(
        topic["title"], topic["refs"], json.dumps(chapter, ensure_ascii=False), source), ("intro", "sections", "rows"))
    if not out["sections"]:
        return None, []
    check = fd.cached(fw, CHECK, source + "\n\nENTWURF:\n" + json.dumps(out, ensure_ascii=False), ("fixes",))
    notes = []
    for f in check["fixes"]:
        done = f.get("old") and fg.replace(out, f["old"], f.get("new", ""))
        notes.append(("korrigiert: " if done else "NICHT ANGEWENDET: ") + f.get("why", "")
                     + ("" if done else " | " + f.get("old", "")[:120]))
    out = fg.prune(out)
    out["sections"] = [s for s in out["sections"] if s["paragraphs"]]
    rows = [r for r in out["rows"] if r.get("todo", "").strip() and r.get("area") in fg.AREAS and r.get("department")]
    for r in rows:
        r["department"] = departments.ALIASES.get(r["department"], r["department"])
    out["rows"] = rows
    out.update({k: doc[k] for k in ("title", "state", "url")}, key=doc["key"])
    return out, notes


def build(fw: str) -> None:
    spec = json.load(open(SPEC, encoding="utf-8"))[fw]
    store = fo.load(fg.OUT)
    topics = {t["id"]: t for t in store[fw]["topics"]}
    jobs, log, failed, result = [], {}, [], {}
    with tempfile.TemporaryDirectory() as workdir:
        for doc in spec:
            doc.setdefault("url", doc["page"])
            text = texts_of(doc, workdir)
            print("geladen: {} ({} Zeichen)".format(doc["key"], len(text)), flush=True)
            jobs += [(doc, text, topics[t]) for t in doc["topics"]]
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(draft_of, fw, *job): (job[2]["id"], job[0]["key"]) for job in jobs}
        for future in cf.as_completed(futures):
            key = futures[future]
            try:
                result[key], log["/".join(key)] = future.result()
                print("fertig: {} / {} ({} Prüfnotizen)".format(*key, len(log["/".join(key)])), flush=True)
            except Exception as e:  # noqa: BLE001
                failed.append(key)
                print("FEHLER {}: {}".format(key, str(e)[:300]), flush=True)
    json.dump(log, open(os.path.join(fd.CACHE, fw, "pruefnotizen_entwuerfe.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if failed:
        sys.exit("nicht geschrieben: {}".format(failed))
    store = fo.load(fg.OUT)
    for t in store[fw]["topics"]:
        own = [result[(t["id"], d["key"])] for d in spec if result.get((t["id"], d["key"]))]
        t.pop("drafts", None)
        if own:
            t["drafts"] = own
    with open(fg.OUT, "w", encoding="utf-8") as f:
        json.dump(store, f, ensure_ascii=False, indent=1)
    print("geschrieben")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    build(sys.argv[1])
