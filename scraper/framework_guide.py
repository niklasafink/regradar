#!/usr/bin/env python3
"""Leitfaden-Fassung der Gesamtübersicht (Nutzer-Feedback 29.11.2026).

Je Thema ein Schreiblauf aus den Pflichten des Umsetzungsplans (overview.json),
dem Volltext der Artikel und den heutigen deutschen Normen, danach ein
Prüflauf gegen dieselben Quellen. Ergebnis: web/lib/guide.json. Aufbau je
Rahmenwerk: framework_guide.json. Nur Claude-Abo; Cache in data/overview_cache/.

Aufruf: python3 -I scraper/framework_guide.py <rahmenwerk-id> [<thema-id> ...]
"""
import concurrent.futures as cf
import html
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import framework_deepen as fd  # noqa: E402
import framework_overview as fo  # noqa: E402
import richpages as rp  # noqa: E402
from regradar import departments  # noqa: E402

OUT = os.path.join(HERE, "..", "web", "lib", "guide.json")
SPEC = os.path.join(HERE, "framework_guide.json")
LAWS = {"gwg": ("gwg_2017", "BJNR182210017", "GwG"), "kwg": ("kredwg", "BJNR008810961", "KWG")}
AREAS = ("Prozess", "Kontrolle", "Policy", "IT und Daten")

# Format-Regeln für alle Rahmenwerke. Auch update_plans() nutzt sie.
STYLE = """FORMAT (verbindlich):
- Leser ist der Compliance-Officer einer BANK. Deutsch, sachlich, dritte Person, aktiv. Sätze meist unter 25 Wörtern, nie über 35.
- Nur Absätze in Fließtext. Keine Aufzählungen, keine Nummerierungen, keine Checklisten, keine Gedankenstrich-Einschübe, keine Versalien.
- Die Normen stehen in der Überschrift. Im Text darunter nennst du KEINE Artikel, Absätze oder Paragrafen. Ausnahme nur im seltenen Einzelfall, wenn ohne die Angabe unklar bliebe, welche andere Norm gemeint ist. Namen anderer Rechtsakte sind erlaubt.
- Nicht den Rechtstext abschreiben: Sage, was die Bank tun muss, in eigenen Worten und in sinnvoller Reihenfolge. Zusammengehöriges in einem Absatz, je Absatz 3 bis 7 Sätze.
- Sprich nie über deine Quellen oder ihre Lücken. Keine Werbesätze, keine Füllsätze, keine Wiederholungen."""

WRITE = """Du schreibst für Regulatory Radar ein Kapitel eines Umsetzungsleitfadens im Stil eines Fachblogs einer Kanzlei.
""" + STYLE + """

QUELLEN: THEMA (Überschriften), PFLICHTEN (nummeriert, aus dem Volltext geprüft), ARTIKEL (EU-Volltext), HEUTE (geltendes deutsches Recht).
- Nur Fakten aus diesen Quellen. Nichts aus dem Gedächtnis, auch keine Verwaltungspraxis, kein Urteil, keine RTS-Entwürfe, die dort nicht stehen.
- Der Mehrwert ist der Vergleich: Je Unterkapitel sagen die Absätze "new", was gegenüber HEUTE neu, strenger, milder oder unverändert ist. Vergleiche den Inhalt konkret (alte gegen neue Schwelle, Frist, Pflicht). Behaupte "neu" nur, wenn HEUTE die Pflicht nicht enthält; bist du nicht sicher, dass die vorgelegten Normen den Punkt abschließend regeln, schreibe, was die AMLR ausdrücklicher oder genauer regelt, statt "bisher gibt es das nicht".
- JEDE Pflicht aus PFLICHTEN muss inhaltlich in einem Absatz "rule" (oder in der Anhang-Tabelle) stehen. In "o" nennst du die Nummern der Pflichten, die der Absatz abdeckt.
- impact: der konkrete Anpassungsbedarf, so konkret, dass die Abteilung ihn direkt umsetzen kann: welches Dokument, welcher Prozessschritt, welche Kontrolle, welches Datenfeld, welche Frist oder welcher Nachweis. Leite ihn nur aus den Pflichten und dem Vergleich ab. Nicht die Pflicht wiederholen, sondern die Änderung nennen. Je Zeile 1 bis 3 Sätze. 3 bis 20 Zeilen, nur betroffene Abteilungen.

Antworte nur mit JSON:
{"summary": [3 bis 5 Stichpunkte "Kurz gesagt", ganze Sätze, je höchstens 3 Sätze],
"intro": [1 bis 2 Absätze: worum es in der Praxis geht und warum das Thema jetzt Arbeit macht],
"sections": [genau die Unterkapitel aus THEMA in gleicher Reihenfolge {"heading": wörtlich, "refs": wörtlich, "rule": [{"t": Absatz was künftig gilt, "o": [Nummern]}], "new": [1 bis 3 Absätze als Strings: Vergleich mit heute]}],
"impact": {"verdict": "neu"|"wesentlich geändert"|"überwiegend bekannt", "effort": "hoch"|"mittel"|"gering", "text": 1 Absatz Einordnung, "rows": [{"department": Abteilungsname, "area": "Prozess"|"Kontrolle"|"Policy"|"IT und Daten", "todo": Text}]},
"conclusion": [1 Absatz Fazit: was zuerst anzugehen ist],
"short": {"text": [2 bis 3 Absätze Kurzfassung für die Hauptseite: was künftig gilt und was neu ist], "action": 1 Absatz: wichtigster Anpassungsbedarf mit den zuständigen Abteilungen}}

""" + departments.PROMPT

ANNEX = """
Zusätzlich "annex": [{"kind": "Risikovariable"|"geringeres Risiko"|"erhöhtes Risiko", "area": z. B. "Kunden", "Produkte und Transaktionen", "Vertriebskanäle", "Geografie", "factors": Faktoren als ein Fließtext, vollständig, "o": [Nummern der Pflichten]}]. Die Tabelle enthält JEDEN Faktor der Anhänge; im Text darüber erklärst du nur, wie die Bank die Listen anwendet."""

# Variante für Rahmenwerke ohne Vergleichstext (kein "HEUTE"): "new" sind Hinweise für die Umsetzung.
_CMP = ("- Der Mehrwert ist der Vergleich: Je Unterkapitel sagen die Absätze \"new\", was gegenüber HEUTE neu, strenger, milder oder unverändert ist. "
        "Vergleiche den Inhalt konkret (alte gegen neue Schwelle, Frist, Pflicht). Behaupte \"neu\" nur, wenn HEUTE die Pflicht nicht enthält; "
        "bist du nicht sicher, dass die vorgelegten Normen den Punkt abschließend regeln, schreibe, was die AMLR ausdrücklicher oder genauer regelt, "
        "statt \"bisher gibt es das nicht\".")
_NB = ("- Der Mehrwert sind die Hinweise für die Umsetzung: Je Unterkapitel sagen die Absätze \"new\", worauf die Bank bei der Umsetzung achten muss, "
       "was leicht übersehen wird und wie die Regeln zusammenspielen: Ausnahmen und Erleichterungen (etwa Proportionalität, Konzernprivilegien), "
       "Abgrenzungen zu anderen Pflichten, Übergangs- und Anwendungsfristen, Pflichten, die erst durch Standards oder nationales Recht konkretisiert werden. "
       "Nur aus den Artikeln ableiten. Behaupte nie, was gegenüber früherem Recht neu sei: Vergleichsquellen liegen nicht vor.")
assert _CMP in WRITE
WRITE_NB = (WRITE.replace(_CMP, _NB)
            .replace("Kapitel eines Umsetzungsleitfadens im Stil", "Kapitel eines Umsetzungsleitfadens für ein Finanzinstitut im Stil")
            .replace("HEUTE (geltendes deutsches Recht).", "HEUTE (hier nicht vorhanden).")
            .replace("Vergleich mit heute]", "Hinweise für die Umsetzung]")
            .replace('"neu"|"wesentlich geändert"|"überwiegend bekannt"', '"umfangreich"|"mittel"|"überschaubar"'))

CHECK = """Du bist die strenge Prüfstelle eines Compliance-Leitfadens. Prüfe ENTWURF Satz für Satz gegen PFLICHTEN, ARTIKEL und HEUTE.
Suche: (1) falsche, verschärfte oder verkürzte Aussagen, vor allem verlorene Ausnahmen, Bedingungen, "grundsätzlich", Fristen, Schwellen; (2) falsche Vergleiche mit dem geltenden Recht, insbesondere "neu", obwohl HEUTE die Pflicht schon enthält, oder ohne HEUTE jede Behauptung, etwas sei gegenüber früherem Recht neu; (3) Aussagen ohne Grundlage in den Quellen; (4) Anpassungsbedarf, der aus den Quellen nicht folgt oder mehr verlangt als das Recht, ohne das als Vorschlag erkennbar zu machen; (5) fehlende Pflichten.
""" + STYLE + """
Antworte nur mit JSON:
{"fixes": [{"old": wörtlicher, im Entwurf genau so vorkommender Textausschnitt (ganzer Satz), "new": korrigierter Satz oder "" zum Streichen, "why": kurz}],
"add": [{"section": Nummer des Unterkapitels ab 0, "t": zusätzlicher Absatz, "o": [Nummern], "why": kurz}]}"""

FILL = """Im Kapitel eines Compliance-Leitfadens fehlen die PFLICHTEN unten. Schreibe sie als ergänzende Absätze für das passende Unterkapitel.
""" + STYLE + """
Antworte nur mit JSON: {"add": [{"section": Nummer des Unterkapitels ab 0, "t": Absatz, "o": [Nummern]}]}"""


def law_paragraphs(key: str) -> dict:
    """§-Nummer -> Text, aus der Gesamtausgabe von gesetze-im-internet."""
    folder, name, label = LAWS[key]
    path = os.path.join(HERE, "data", "law", folder + ".html")
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        import urllib.request
        url = "https://www.gesetze-im-internet.de/{}/{}.html".format(folder, name)
        req = urllib.request.Request(url, headers={"User-Agent": rp.UA})
        open(path, "wb").write(urllib.request.urlopen(req, timeout=120).read())
    raw = open(path, encoding="iso-8859-1").read()
    out = {}
    for block in raw.split('class="jnnorm"')[1:]:
        m = re.search(r'class="jnenbez">(.*?)</span>', block, re.S)
        num = m and re.fullmatch(r"§\s*(\d+[a-z]?)", html.unescape(m.group(1)).replace("\xa0", " ").strip())
        if num:
            out[num.group(1)] = label + " " + rp.text_of(block[m.start() - 60 if m.start() > 60 else 0:])
    if len(out) < 20:
        raise RuntimeError("Gesetz nicht lesbar: " + key)
    return out


def today_law(topic: dict, laws: dict) -> str:
    parts = []
    for key in laws:
        for n in topic.get(key, "").split():
            if n not in laws[key]:
                raise RuntimeError("{} § {} fehlt".format(key, n))
            parts.append(laws[key][n])
    return "\n\n".join(parts)


def sources_of(topic: dict, plan: dict, base: str, acts: dict, laws: dict) -> tuple:
    """(Pflichten, Artikeltext, heutiges Recht) eines Themas."""
    if topic.get("cross"):
        duties = [o for i, word in topic["from"].items() for o in plan["packages"][int(i)]["obligations"] if word in o]
        nums, act = fd.article_numbers(topic["extra_articles"]), acts[base]
    else:
        package = plan["packages"][topic["plan"]]
        duties = package["obligations"]
        act = acts[topic.get("celex", base)]  # Begleitrechtsakte nennen ihre CELEX
        refs = package["refs"] + ", " + topic.get("extra_articles", "")
        nums = sorted(set(fd.article_numbers(refs)) | set(fd.article_numbers(topic.get("extra_articles", ""))))
    texts = "\n\n".join(act["articles"][n] for n in nums if n in act["articles"])
    if topic.get("annex"):
        texts += "\n\n" + act["text"][act["text"].rfind("ANHANG I "):][:15000]
    if len(texts) < 300 or not duties:
        raise RuntimeError("Quelle fehlt: " + topic["id"])
    return duties, texts, today_law(topic, laws)


def strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for x in node:
            yield from strings(x)
    elif isinstance(node, dict):
        for x in node.values():
            yield from strings(x)


def replace(node, old: str, new: str) -> int:
    """Ersetzt old in allen Texten (in place), liefert die Zahl der Treffer."""
    hits = 0
    items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else []
    for k, v in list(items):
        if isinstance(v, str) and old in v:
            node[k] = re.sub(r"  +", " ", v.replace(old, new)).strip()
            hits += 1
        else:
            hits += replace(v, old, new)
    return hits


def prune(node):
    """Leere Absätze nach Streichungen entfernen."""
    if isinstance(node, list):
        return [p for p in (prune(x) for x in node) if p != "" and not (isinstance(p, dict) and p.get("t") == "")]
    if isinstance(node, dict):
        return {k: prune(v) for k, v in node.items()}
    return node


def covered(chapter: dict) -> set:
    paragraphs = [p for s in chapter["sections"] for p in s["rule"]] + chapter.get("annex", [])
    return {int(n) for p in paragraphs for n in p.get("o", [])}


def add_paragraphs(chapter: dict, items: list) -> None:
    for a in items:
        i = int(a.get("section", -1))
        if 0 <= i < len(chapter["sections"]) and a.get("t"):
            chapter["sections"][i]["rule"].append({"t": a["t"], "o": a.get("o", [])})


def norm_area(area: str) -> str:
    a = (area or "").lower()
    for key, name in (("daten", "IT und Daten"), ("it", "IT und Daten"), ("ikt", "IT und Daten"), ("system", "IT und Daten"),
                      ("kontroll", "Kontrolle"), ("prozess", "Prozess"), ("polic", "Policy"), ("richtlin", "Policy"),
                      ("vertrag", "Policy"), ("organisation", "Prozess")):
        if key in a:
            return name
    return area


def clean_rows(chapter: dict) -> None:
    """Leere Zeilen (auch nach Streichungen der Prüfstufe) entfernen, Bereichsnamen vereinheitlichen."""
    chapter["impact"]["rows"] = [r for r in chapter["impact"]["rows"] if r.get("todo", "").strip()]
    for r in chapter["impact"]["rows"]:
        if r.get("area") not in AREAS:
            r["area"] = norm_area(r.get("area", ""))


def valid(chapter: dict, topic: dict, nb: bool = False) -> None:
    if [s.get("heading") for s in chapter["sections"]] != [s[0] for s in topic["sections"]]:
        raise RuntimeError("Unterkapitel weichen ab: " + topic["id"])
    if any(not s.get("rule") or not s.get("new") for s in chapter["sections"]):
        raise RuntimeError("Unterkapitel ohne Inhalt: " + topic["id"])
    rows = chapter["impact"]["rows"]
    if (not rows and not nb) or any(r.get("area") not in AREAS or not r.get("todo") or not r.get("department") for r in rows):
        raise RuntimeError("Anpassungsbedarf unvollständig: " + topic["id"] + " " + json.dumps([r for r in rows if r.get("area") not in AREAS or not r.get("todo") or not r.get("department")], ensure_ascii=False)[:600])
    if topic.get("annex") and not chapter.get("annex"):
        raise RuntimeError("Anhang-Tabelle fehlt")


def chapter_of(fw: str, topic: dict, plan: dict, acts: dict, laws: dict, nb: bool = False) -> tuple:
    duties, texts, today = sources_of(topic, plan, fd.CONFIG[fw]["base"], acts, laws)
    source = "PFLICHTEN:\n{}\n\nARTIKEL:\n{}\n\nHEUTE:\n{}".format(
        "\n".join("{}. {}".format(i, d) for i, d in enumerate(duties)), texts, today or "(kein Vergleichstext)")
    head = "THEMA:\n" + json.dumps({"title": topic["title"], "refs": topic["refs"],
                                    "sections": [{"heading": h, "refs": r} for h, r in topic["sections"]]}, ensure_ascii=False)
    required = ("summary", "intro", "sections", "impact", "conclusion", "short")
    chapter = fd.cached(fw, (WRITE_NB if nb else WRITE) + (ANNEX if topic.get("annex") else ""), head + "\n\n" + source, required)
    for s, (heading, refs) in zip(chapter["sections"], topic["sections"]):
        s.update(heading=heading if s.get("heading", "").strip() == heading else s.get("heading"), refs=refs)
    clean_rows(chapter)
    valid(chapter, topic, nb)

    check = fd.cached(fw, CHECK, source + "\n\nENTWURF:\n" + json.dumps(chapter, ensure_ascii=False), ("fixes", "add"))
    notes = []
    for f in check["fixes"]:
        if f.get("old") and replace(chapter, f["old"], f.get("new", "")):
            notes.append("korrigiert: " + f.get("why", ""))
        else:
            notes.append("NICHT ANGEWENDET: {} | {}".format(f.get("why", ""), f.get("old", "")[:120]))
    add_paragraphs(chapter, check["add"])
    notes += ["ergänzt: " + a.get("why", "") for a in check["add"]]
    chapter = prune(chapter)

    clean_rows(chapter)
    # Zuordnung aller Pflichten (außer beim Querschnittsthema, das Auszüge nutzt).
    missing = [] if topic.get("cross") else sorted(set(range(len(duties))) - covered(chapter))
    if missing:
        fill = fd.cached(fw, FILL, head + "\n\n" + "\n".join("{}. {}".format(i, duties[i]) for i in missing)
                         + "\n\nBISHER:\n" + json.dumps(chapter["sections"], ensure_ascii=False), ("add",))
        add_paragraphs(chapter, fill["add"])
        missing = sorted(set(range(len(duties))) - covered(chapter))
        if missing:
            raise RuntimeError("{}: Pflichten ohne Absatz: {}".format(topic["id"], missing))

    dropped = []
    chapter = fd.drop_unknown_dates(chapter, rp.dates_in(texts + " " + today + " " + " ".join(duties)), dropped)
    notes += ["verworfen (Datum nicht in der Quelle): " + d[:160] for d in dropped]
    chapter = prune(chapter)
    for r in chapter["impact"]["rows"]:
        name = "IT" if r["department"] == "IT und Daten" else r["department"]
        r["department"] = departments.ALIASES.get(name, name)
    out = {k: topic[k] for k in ("id", "group", "title", "refs")}
    if not topic.get("cross"):
        out["plan"] = plan["packages"][topic["plan"]]["title"]
        out["duties"] = len(duties)
    if topic.get("page"):
        out["page"] = topic["page"]
    if nb:
        out["compareLabel"] = "Hinweise zur Umsetzung"
    out.update(chapter)
    return out, notes


TOPIC_SYSTEM = """Ordne jeden AUFTRAG (RTS, ITS, Leitlinien, Rechtsakte) genau einem THEMA zu und fasse seinen Gegenstand als kurze deutsche Überschrift "subject" (höchstens 110 Zeichen, ohne Artikelangaben).
Antworte nur mit JSON: {"items": [{"id": Nummer, "topic": Themen-id, "subject": Text}]} mit genau einem Eintrag je Auftrag."""

OVERALL = """Du schreibst die Einleitung der Hauptseite eines Umsetzungsleitfadens aus den KAPITELN.
""" + STYLE + """
Nur Fakten aus den Kapiteln. Antworte nur mit JSON:
{"summary": [4 bis 6 Stichpunkte, die alles Wesentliche abdecken, je höchstens 3 Sätze],
"changes": [3 bis 5 Absätze: was sich gegenüber dem GwG grundlegend ändert],
"departments": [{"name": Abteilungsname, "text": 2 bis 4 Sätze, was diese Abteilung insgesamt ändern muss, "workload": "hoch"|"mittel"|"gering"}]}
""" + departments.PROMPT


OVERALL_NB = (OVERALL.replace("was sich gegenüber dem GwG grundlegend ändert", "worauf es bei der Umsetzung insgesamt ankommt: Reihenfolge, Schnittstellen zwischen den Themen, Fristen, Schwerpunkte; nur aus den Kapiteln")
              .replace("Einleitung der Hauptseite eines Umsetzungsleitfadens", "Einleitung der Hauptseite eines Umsetzungsleitfadens für ein Finanzinstitut"))


def build(fw: str, only: list) -> None:
    spec = json.load(open(SPEC, encoding="utf-8"))[fw]
    plan = fo.load(fo.OUT)[fw]
    cfg = fd.CONFIG[fw]
    acts = {}
    for celex in cfg["mandate_acts"]:
        text, url = fo.legal_text(celex)
        acts[celex] = {"text": text, "url": url, "articles": fd.split_articles(text)}
    nb = spec.get("laws") == []
    laws = {} if nb else {key: law_paragraphs(key) for key in LAWS}
    topics = [t for t in spec["topics"] if not only or t["id"] in only]
    done, log, failed = {}, {}, []
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        futures = {pool.submit(chapter_of, fw, t, plan, acts, laws, nb): t for t in topics}
        for future in cf.as_completed(futures):
            t = futures[future]
            try:
                done[t["id"]], log[t["id"]] = future.result()
                print("fertig: {} ({} Prüfnotizen)".format(t["id"], len(log[t["id"]])), flush=True)
            except Exception as e:  # noqa: BLE001
                failed.append(t["id"])
                print("FEHLER {}: {}".format(t["id"], str(e)[:300]), flush=True)
    json.dump(log, open(os.path.join(fd.CACHE, fw, "pruefnotizen.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    if failed or only:
        sys.exit("nicht geschrieben (Fehler oder Teillauf): {}".format(failed or only))
    ordered = [done[t["id"]] for t in spec["topics"]]
    ordered.sort(key=lambda c: c["group"])

    mandates = plan["mandates"]
    mapped = fd.cached(fw, TOPIC_SYSTEM, "THEMEN:\n{}\n\nAUFTRÄGE:\n{}".format(
        json.dumps([{"id": c["id"], "title": c["title"], "refs": c["refs"]} for c in ordered], ensure_ascii=False),
        json.dumps([{"id": i, "act": m.get("act"), "ref": m["ref"], "title": m["title"], "package": m.get("package")}
                    for i, m in enumerate(mandates)], ensure_ascii=False)), ("items",))["items"]
    by_id = {int(x["id"]): x for x in mapped}
    ids = {c["id"] for c in ordered}
    if any(i not in by_id or by_id[i]["topic"] not in ids for i in range(len(mandates))):
        raise RuntimeError("RTS-Zuordnung unvollständig")
    overall = fd.cached(fw, OVERALL_NB if nb else OVERALL, "KAPITEL:\n" + json.dumps(
        [{"title": c["title"], "short": c["short"], "impact": c["impact"]} for c in ordered], ensure_ascii=False),
        ("summary", "changes", "departments"))
    overall["departments"] = departments.rename(
        [{"name": d["name"], "detail": d["text"], "workload": d["workload"]} for d in overall["departments"]])

    store = fo.load(OUT)
    store[fw] = {**overall, "groups": spec["groups"], "topics": ordered,
                 **({"changesTitle": "Worauf es bei der Umsetzung ankommt", "compareLabel": "Hinweise zur Umsetzung"} if nb else {}),
                 "mandates": [{**m, "topic": by_id[i]["topic"], "subject": by_id[i]["subject"]} for i, m in enumerate(mandates)],
                 "laws": [] if nb else [{"label": "{} auf gesetze-im-internet.de".format(v[2]),
                           "url": "https://www.gesetze-im-internet.de/{}/".format(v[0])} for v in LAWS.values()]}
    fo.atomic_dump(OUT, store)
    print("geschrieben: {} Themen".format(len(ordered)))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    build(sys.argv[1], sys.argv[2:])
