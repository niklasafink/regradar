#!/usr/bin/env python3
"""Zweite Stufe des Umsetzungsplans: jedes Paket am Volltext seiner Artikel.

1. Lückenabgleich: jeder Artikel des Basisrechtsakts gehört zu einem Paket oder
   ist mit Begründung für Institute nicht relevant.
2. Je Paket ein Aufruf mit den Artikeltexten: vollständige Pflichten,
   Impact-Analyse (Kontrollen, Prozesse, Policies, IT und Daten), Abteilungen.
3. Register aller Aufträge für RTS, ITS, Leitlinien und Rechtsakte mit Stand.
4. Abteilungsübersicht, Kurzfassung und nur institutsrelevante Termine.

Zwischenstände liegen in scraper/data/overview_cache/ (ein Abbruch kostet
nichts doppelt). Aufruf: python3 -I scraper/framework_deepen.py <rahmenwerk-id>
Konfiguration je Rahmenwerk: CONFIG.
"""
import concurrent.futures as cf
import hashlib
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import framework_overview as fo  # noqa: E402
import richpages as rp  # noqa: E402

CACHE = os.path.join(HERE, "data", "overview_cache")
WEB = os.path.join(HERE, "..", "web")
ACT_CHARS = 330000

CONFIG = {
    "amla": {
        "base": "32024R1624",
        # Weitere Pakete aus Begleitrechtsakten desselben Rahmenwerks.
        "extra": [
            {"celex": "32024R1620", "title": "Direkte Aufsicht durch die AMLA und Mitwirkung an Datenerhebungen",
             "refs": "AMLA-VO Art. 5, 6, 11 bis 29, 77, 106", "focus": True},
            {"celex": "32024L1640", "title": "Aufsicht, Register, Meldestelle und Sanktionen nach der 6. Geldwäscherichtlinie (nationale Umsetzung)",
             "refs": "RL (EU) 2024/1640 Art. 6, 10 bis 13, 16, 21 bis 26, 28, 37, 39 bis 41, 45 bis 49, 53 bis 61, 78", "focus": True},
        ],
        "mandate_acts": ["32024R1624", "32024R1620", "32024L1640"],
        "names": {"32024R1624": "AMLR", "32024R1620": "AMLA-VO", "32024L1640": "RL (EU) 2024/1640"},
    },
}

PACKAGE_SYSTEM = """Du bist Fachredakteur von Regulatory Radar. Leser ist der Compliance-Officer einer BANK, der ein Umsetzungspaket vollständig umsetzen muss. Du bekommst Titel und Fundstellen des Pakets und den Volltext seiner Artikel (QUELLE). Prüfe QUELLE Absatz für Absatz und liefere das Paket vollständig neu.

Regeln:
- Nur Fakten aus QUELLE. Nichts aus dem Gedächtnis. Jede Pflicht, Ausnahme, Schwelle, Zahl und Frist, die eine Bank betrifft, muss vorkommen. Pflichten nur für Behörden, Mitgliedstaaten oder Nichtfinanzunternehmen lässt du weg.
- Bei einer Richtlinie sagst du, dass die Pflicht erst durch nationales Recht wirkt.
- Daten im Format TT.MM.JJJJ und nur aus QUELLE. Fundstellen abgekürzt: Art., Abs., Buchst.
- Jeder Stichpunkt und jeder Satz: ganze Sätze, aktiv, höchstens 30 Wörter je Satz, je Stichpunkt höchstens 3 Sätze. Keine Schachtelsätze.
- Sprich nie über deine Quelle oder ihre Lücken.

Antworte nur mit JSON:
{"obligations": [Stichpunkte "was gilt", jeweils mit Fundstelle in Klammern am Ende; keine Obergrenze: so viele, wie QUELLE bankrelevante Pflichten, Ausnahmen und Fristen enthält, bei langen Artikelgruppen oft 20 bis 40],
"impact": {"controls": [Kontrollen, die die Bank neu aufsetzt oder anpasst], "processes": [Geschäftsprozesse], "policies": [Richtlinien, Arbeitsanweisungen, Verträge], "systems": [IT-Systeme, Daten, Schnittstellen]},
"departments": [{"name": max. 30 Zeichen, "detail": 1 bis 2 Sätze, was diese Abteilung tun muss, "workload": "hoch"|"mittel"|"gering"}],
"articles_not_covered": [Artikelnummern aus QUELLE ohne Bankbezug]}
Jeder Eintrag in controls, processes, policies, systems: {"name": konkreter Gegenstand, max. 80 Zeichen, "change": 1 bis 3 Sätze, was sich ändert und warum, mit Norm, "steps": [2 bis 6 Sätze: wer tut was, welches Ergebnis oder welcher Nachweis liegt vor]}.
Fülle jeden Bereich so vollständig, wie QUELLE es hergibt (typisch 2 bis 7 Einträge). Ist ein Bereich nicht ableitbar, bleibt die Liste leer. departments: 2 bis 8 Abteilungen einer Bank."""

FOCUS = """
Besonders streng bei diesem Begleitrechtsakt: Nimm nur auf, was die Bank selbst tun, liefern, dulden oder beachten muss, was sie als Nutzerin bekommt oder was sie unmittelbar trifft (Aufsichtsmaßnahmen, Sanktionen, Gebühren, Rechte im Verfahren). Wie Behörden, Register, Meldestellen und Mitgliedstaaten sich organisieren, zusammenarbeiten oder Daten austauschen, lässt du vollständig weg. Typisch sind 15 bis 35 Stichpunkte."""

GAP_SYSTEM = """Du prüfst die Vollständigkeit eines Umsetzungsplans für eine BANK. Du bekommst die Pakettitel und den Volltext der Artikel, die noch keinem Paket zugeordnet sind. Entscheide je Artikel: package (wörtlicher Pakettitel), wenn er eine Pflicht, Definition, Ausnahme oder Frist enthält, die eine Bank bei der Umsetzung beachten muss; sonst package leer und reason in höchstens 12 Wörtern.
Antworte nur mit JSON: {"articles": [{"article": Zahl, "package": "", "reason": ""}]} mit genau einem Eintrag je Artikel."""

MANDATE_SYSTEM = """Du erstellst aus einem EU-Rechtsakt (QUELLE) das Register ALLER Aufträge für technische Regulierungsstandards, technische Durchführungsstandards, Leitlinien, Empfehlungen, delegierte Rechtsakte und Durchführungsrechtsakte, die für eine BANK bei der Umsetzung oder Beaufsichtigung relevant sind. Gehe jeden Artikel durch. Lass nur Aufträge weg, die ausschließlich die Zusammenarbeit von Behörden, die interne Organisation einer Behörde oder Nichtfinanzunternehmen betreffen.
Nur Fakten aus QUELLE. Daten TT.MM.JJJJ und nur aus QUELLE.
Antworte nur mit JSON: {"mandates": [{"title": Gegenstand in max. 140 Zeichen, "type": "RTS"|"ITS"|"Leitlinien"|"Empfehlung"|"delegierter Rechtsakt"|"Durchführungsrechtsakt", "body": wer erlässt, "ref": Art. und Abs., "due": Datum oder ""}]}"""

STATUS_SYSTEM = """Du ordnest MELDUNGEN dem Register der Aufträge (RTS, ITS, Leitlinien, Rechtsakte) zu. Je Auftrag, zu dem es eine passende Meldung gibt, nennst du den neuesten Stand. Ordne nur zu, wenn Gegenstand und Art eindeutig passen. Eine Meldung kann mehrere Aufträge betreffen.
status: "Konsultation" (Entwurf zur Stellungnahme), "Entwurf vorgelegt" (finaler Entwurf an die Kommission übergeben), "erlassen" (im Amtsblatt oder endgültig herausgegeben).
note: höchstens 80 Zeichen, z. B. Konsultationsfrist aus der Meldung.
Antworte nur mit JSON: {"status": [{"id": Nummer des Auftrags, "status": "", "note": "", "slug": slug der Meldung}]}"""

FINAL_SYSTEM = """Du schließt den Umsetzungsplan einer BANK ab. Nur Fakten aus den Daten. Deutsch, aktiv, kurze Sätze. Sprich nie über Quellen oder Lücken.
Antworte nur mit JSON:
{"departments": [6 bis 12 Objekte {"name": max. 30 Zeichen, "detail": 1 bis 2 Sätze: Kernaufgaben dieser Abteilung über alle Pakete, "workload": "hoch"|"mittel"|"gering"}], gleichbedeutende Abteilungsnamen zusammengeführt, höchster Aufwand zuerst,
"summary": [4 bis 6 Stichpunkte, die zusammen alles Relevante abdecken, je 1 bis höchstens 3 kurze Sätze],
"timeline_keep": [Nummern der Termine, an denen eine BANK selbst handeln muss oder ab denen für sie etwas gilt; reine Berichte, Überprüfungen, Bewertungen und Meldungen von Kommission oder Mitgliedstaaten und Aufträge an Behörden gehören nicht dazu]}"""


def article_numbers(refs: str) -> list:
    """Artikelnummern aus "Art. 20 Abs. 1, Art. 42, 44 bis 46". Nennt ein Teil nach "Art."
    Absätze oder Nummern, zählt nur sein erster Artikel (die übrigen Zahlen sind Unterteilungen)."""
    s = re.split(r"Anh\.", re.sub(r"\(ohne[^)]*\)", "", refs))[0]
    out = set()
    for part in re.split(r"Art\.", s)[1:]:
        sub = re.search(r"Abs\.|Nr\.|Buchst\.|Unterabs\.", part)
        if sub:
            part = part[:sub.start()]
        for a, b in re.findall(r"(\d+)\s*bis\s*(\d+)", part):
            out |= set(range(int(a), int(b) + 1))
        out |= {int(x) for x in re.findall(r"\d+", re.sub(r"\d+\s*bis\s*\d+", "", part))}
    return sorted(out)


def split_articles(text: str) -> dict:
    """Verfügender Teil in Artikel; Überschriften sind fortlaufend, Querverweise zählen nicht.
    Fehlt eine Nummer (aufgehobene Artikel in konsolidierten Fassungen), zählt die nächste."""
    starts, pos, n = [], 0, 1
    while True:
        m = None
        for k in range(n, n + 15):
            m = re.compile(r"Artikel\s+%d\s+(?=[A-ZÄÖÜ])(?!Absatz|Absätze|Buchstabe|Unterabsatz|Nummer|Ziffer|Abs\.)" % k).search(text, pos)
            if m:
                n = k
                break
        if not m:
            break
        starts.append((n, m.start()))
        pos, n = m.end(), n + 1
    if not starts:
        return {}
    end = text.find("Geschehen zu", starts[-1][1])
    end = len(text) if end < 0 else end
    return {num: text[s:(starts[i + 1][1] if i + 1 < len(starts) else end)] for i, (num, s) in enumerate(starts)}


def cached(fw: str, system: str, user: str, required: tuple) -> dict:
    os.makedirs(os.path.join(CACHE, fw), exist_ok=True)
    path = os.path.join(CACHE, fw, hashlib.sha1((system + user).encode()).hexdigest()[:16] + ".json")
    if os.path.exists(path):
        return json.load(open(path, encoding="utf-8"))
    error = None
    for _ in range(2):
        try:
            data = fo.ask(system, user)
            missing = [k for k in required if k not in data]
            if missing:
                raise RuntimeError("Felder fehlen: {}".format(missing))
            json.dump(data, open(path, "w", encoding="utf-8"), ensure_ascii=False)
            return data
        except Exception as e:  # noqa: BLE001
            error = e
    raise RuntimeError(str(error))


def drop_unknown_dates(value, allowed: set, dropped: list):
    """Stichpunkte mit einem Datum, das nicht im Rechtstext steht, fliegen raus."""
    if isinstance(value, list):
        kept = []
        for v in value:
            if isinstance(v, str) and any(tuple(map(int, d)) not in allowed
                                          for d in re.findall(r"\b(\d{2})\.(\d{2})\.(\d{4})\b", v)):
                dropped.append(v)
                continue
            kept.append(drop_unknown_dates(v, allowed, dropped))
        return kept
    if isinstance(value, dict):
        return {k: drop_unknown_dates(v, allowed, dropped) for k, v in value.items()}
    return value


def scope_note(package: dict, others: list) -> str:
    """Pakete mit einzelnen Absätzen bekommen ganze Artikel und müssen abgegrenzt werden."""
    if not re.search(r"Abs\.|Nr\.", package["refs"]):
        return ""
    return ("\n\nABGRENZUNG: Das Paket umfasst von seinen Artikeln NUR die in refs genannten Absätze, Nummern und "
            "Buchstaben (Artikel ohne Absatzangabe ganz). Inhalte anderer Absätze gehören in andere Pakete und "
            "kommen hier weder in obligations noch in impact vor. ANDERE PAKETE:\n"
            + "\n".join("{} ({})".format(o["title"], o["refs"]) for o in others if o["title"] != package["title"]))


def deepen_package(fw: str, package: dict, texts: str, others: list) -> dict:
    data = cached(fw, PACKAGE_SYSTEM + (FOCUS if package.get("focus") else ""), "PAKET:\n" + json.dumps(
        {k: package.get(k) for k in ("title", "refs")}, ensure_ascii=False)
        + scope_note(package, others) + "\n\nQUELLE:\n" + texts, ("obligations", "impact", "departments"))
    dropped = []
    data = drop_unknown_dates(data, rp.dates_in(texts), dropped)
    for text in dropped:
        print("  verworfen (Datum nicht im Text): " + text[:120])
    impact = {k: [x for x in data["impact"].get(k, []) if x.get("name") and x.get("change")]
              for k in ("controls", "processes", "policies", "systems")}
    departments = [d for d in data["departments"]
                   if d.get("name") and d.get("workload") in ("hoch", "mittel", "gering")]
    if not data["obligations"] or not any(impact.values()):
        raise RuntimeError("Paket ohne Inhalt: " + package["title"])
    return {"title": package["title"], "refs": package["refs"], "obligations": data["obligations"],
            "steps": [], "documents": [], "impact": impact, "departments": departments}


def messages_of(fw: str) -> list:
    """Alle Meldungen des Rahmenwerks samt Kindern, genau wie auf der Website gemappt."""
    r = subprocess.run(["npx", "-y", "tsx", "--tsconfig", "tsconfig.json", "scripts/overview-messages.ts", fw],
                       cwd=WEB, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        raise RuntimeError("Meldungen nicht lesbar: " + r.stderr[-300:])
    messages = json.loads(r.stdout)
    if not messages:
        raise RuntimeError("Keine Meldungen für " + fw)
    return messages


def deepen(fw: str) -> None:
    cfg = CONFIG[fw]
    store = fo.load(fo.OUT)
    plan = store[fw]
    acts, sources = {}, []
    for celex in cfg["mandate_acts"]:
        text, url = fo.legal_text(celex)
        acts[celex] = {"text": text, "url": url, "articles": split_articles(text)}
        sources.append({"label": "{} auf EUR-Lex (CELEX {})".format(cfg["names"][celex], celex), "url": url})
        print("{}: {} Artikel".format(celex, len(acts[celex]["articles"])), flush=True)
    base = acts[cfg["base"]]
    extra_titles = {e["title"] for e in cfg["extra"]}
    packages = [p for p in plan["packages"] if p["title"] not in extra_titles]

    # 1. Lückenabgleich über alle Artikel des Basisrechtsakts
    covered = {n for p in packages for n in article_numbers(p["refs"])}
    open_articles = [n for n in base["articles"] if n not in covered]
    gap = cached(fw, GAP_SYSTEM, "PAKETE:\n{}\n\nARTIKEL:\n{}".format(
        "\n".join("{} ({})".format(p["title"], p["refs"]) for p in packages),
        "\n\n".join(base["articles"][n][:9000] for n in open_articles)), ("articles",))
    decided = {int(a["article"]): a for a in gap["articles"]}
    if set(open_articles) - set(decided):
        raise RuntimeError("Lückenabgleich unvollständig: {}".format(set(open_articles) - set(decided)))
    added = {}
    excluded = []
    for n in open_articles:
        title = decided[n].get("package")
        if title and any(p["title"] == title for p in packages):
            added.setdefault(title, []).append(n)
        else:
            excluded.append({"article": n, "reason": decided[n].get("reason", "")})
    print("Lückenabgleich: {} offen, {} zugeordnet, {} ohne Bankbezug".format(
        len(open_articles), sum(map(len, added.values())), len(excluded)), flush=True)

    # 2. Pakete am Volltext
    jobs = []
    for p in packages:
        extra_nums = added.get(p["title"], [])
        nums = sorted(set(article_numbers(p["refs"])) | set(extra_nums))
        p = dict(p, refs=p["refs"] + ("".join(", Art. {}".format(n) for n in extra_nums)))
        texts = "\n\n".join(base["articles"][n] for n in nums if n in base["articles"])
        if "Anh." in p["refs"]:
            texts += "\n\n" + base["text"][base["text"].rfind("ANHANG I "):][:15000] if "ANHANG I " in base["text"] else ""
        jobs.append((p, texts))
    for e in cfg["extra"]:
        arts = acts[e["celex"]]["articles"]
        texts = "\n\n".join(arts[n] for n in article_numbers(e["refs"]) if n in arts)
        if len(texts) < 5000:
            raise RuntimeError("Artikeltext fehlt: " + e["title"])
        jobs.append((dict(e, obligations=[], steps=[]), texts))
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(deepen_package, fw, p, t, [j[0] for j in jobs]) for p, t in jobs]
        done = []
        for i, future in enumerate(futures, 1):
            done.append(future.result())
            print("Paket {}/{}: {}".format(i, len(futures), done[-1]["title"]), flush=True)

    # 3. Register der Aufträge mit Stand
    mandates = []
    for celex in cfg["mandate_acts"]:
        found = cached(fw, MANDATE_SYSTEM, "QUELLE ({}):\n{}".format(cfg["names"][celex], acts[celex]["text"][:ACT_CHARS]),
                       ("mandates",))["mandates"]
        allowed = rp.dates_in(acts[celex]["text"])
        for m in found:
            due = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", m.get("due") or "")
            mandates.append({**m, "due": m["due"] if due and tuple(map(int, due.groups())) in allowed else "",
                             "act": cfg["names"][celex]})
        print("Aufträge {}: {}".format(cfg["names"][celex], len(found)), flush=True)
    messages = messages_of(fw)
    print("Eigene Meldungen für den Stand: {}".format(len(messages)), flush=True)
    status = cached(fw, STATUS_SYSTEM, "AUFTRÄGE:\n{}\n\nMELDUNGEN:\n{}".format(
        json.dumps([{"id": i, **{k: m[k] for k in ("act", "type", "ref", "title")}} for i, m in enumerate(mandates)], ensure_ascii=False),
        json.dumps([{k: v for k, v in m.items() if k != "iso"} for m in messages], ensure_ascii=False)), ("status",))
    slugs = {m["slug"] for m in messages}
    for s in status["status"]:
        if s.get("slug") in slugs and s.get("status") in fo.STATES and 0 <= int(s.get("id", -1)) < len(mandates):
            mandates[int(s["id"])].update(status=s["status"], note=s.get("note", ""), slug=s["slug"])
    # Auftrag dem Paket seines Artikels zuordnen (Begleitrechtsakte: ihrem Paket).
    by_act = {cfg["names"][e["celex"]]: e["title"] for e in cfg["extra"]}
    for m in mandates:
        number = re.search(r"\d+", m.get("ref", ""))
        match = by_act.get(m["act"]) or next(
            (p["title"] for p in done if p["title"] not in extra_titles
             and number and int(number.group(0)) in article_numbers(p["refs"])), "")
        m["package"] = match
    print("Stand zugeordnet: {} von {}".format(sum("status" in m for m in mandates), len(mandates)), flush=True)

    # 4. Abschluss
    final = cached(fw, FINAL_SYSTEM, json.dumps({
        "pakete": [{"title": p["title"], "obligations": p["obligations"], "departments": p["departments"]} for p in done],
        "termine": [{"nr": i, **t} for i, t in enumerate(plan["timeline"])]}, ensure_ascii=False),
        ("departments", "summary", "timeline_keep"))
    keep = {int(i) for i in final["timeline_keep"]}
    if not keep:  # Kein Termin mit Handlungsbedarf der Institute: alle Termine des Rechtsakts behalten.
        keep = set(range(len(plan["timeline"])))
    if not keep:
        raise RuntimeError("Keine Termine im Plan")
    plan.update(
        packages=done, mandates=mandates, summary=final["summary"], sources=sources,
        departments=[d for d in final["departments"] if d.get("workload") in ("hoch", "mittel", "gering")],
        timeline=[t for i, t in enumerate(plan["timeline"]) if i in keep],
        excluded_articles=excluded)
    plan.pop("open", None)
    store = fo.load(fo.OUT)
    store[fw] = plan
    fo.save(store)
    print("fertig: {} Pakete, {} Aufträge, {} Termine".format(len(done), len(mandates), len(plan["timeline"])))


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CONFIG:
        sys.exit(__doc__)
    deepen(sys.argv[1])
