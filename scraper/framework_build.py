#!/usr/bin/env python3
"""Gesamtübersicht (Leitfaden) für ein weiteres Rahmenwerk, gleiche Pipeline wie AMLA.

Stufen: plan (Pakete aus dem Rechtstext) -> deepen (Pakete am Volltext, Register der
Aufträge) -> spec (Themen und Unterseiten) -> guide (Fließtext, Prüflauf) -> publish
(Entwurfsmarke entfernen). Zwischenstände in scraper/data/overview_cache/. Nur Claude-Abo.
Ohne Vergleichstext: Das Kapitel "Im Vergleich zu heute" heißt dann "Hinweise zur Umsetzung".

Aufruf: python3 -I scraper/framework_build.py <rahmenwerk-id> [plan|deepen|spec|guide|publish ...]
"""
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import framework_deepen as fd  # noqa: E402
import framework_guide as fg  # noqa: E402
import framework_overview as fo  # noqa: E402
import richpages as rp  # noqa: E402
from regradar import departments  # noqa: E402

SPEC = fg.SPEC


def _act(celex: str, name: str) -> dict:
    return {"celex": celex, "name": name}


# base = Basisrechtsakt, acts = weitere Rechtsakte desselben Rahmenwerks (je eigene Pakete über "extra" in deepen).
# Konsolidierte Fassungen (CELEX mit Datum) für Akte, die später geändert wurden.
NEW = {
    "dora": {"base": "32022R2554", "acts": {"32022R2554": "DORA"}},
    "mica": {"base": "32023R1114", "acts": {"32023R1114": "MiCA"}},
    "aiact": {"base": "32024R1689", "acts": {"32024R1689": "KI-Verordnung"}},
    "dsgvo": {"base": "32016R0679", "acts": {"32016R0679": "DSGVO"}},
    "nis2": {"base": "32022L2555", "acts": {"32022L2555": "NIS-2-Richtlinie"}},
    "emir": {"base": "02012R0648-20241224", "acts": {"02012R0648-20241224": "EMIR"}},
    "mar": {"base": "02014R0596-20241204", "acts": {"02014R0596-20241204": "MAR"}},
    "sfdr": {"base": "02019R2088-20240109", "acts": {"02019R2088-20240109": "SFDR"}},
    "psd2": {"base": "32015L2366", "acts": {"32015L2366": "PSD2"}},
    "mifid": {"base": "02014L0065-20250117", "acts": {"02014L0065-20250117": "MiFID II"}},
}
for _fw, _c in NEW.items():
    fd.CONFIG[_fw] = {"base": _c["base"], "extra": [], "mandate_acts": list(_c["acts"]), "names": _c["acts"]}

NOTE = """

HINWEIS ZUR QUELLE: Bei diesem langen Rechtsakt ist QUELLE ein Auszug: je Artikel der Anfang des Textes, die Schlussartikel vollständig. Fundstellen (refs) nennen nur Artikelnummern aus der Quelle, nie Anhänge. Jeder Artikel gehört in genau ein Paket; Pakete mit Artikelgruppen wie "Art. 5 bis 9" sind erwünscht. Lege 10 bis 16 Pakete an."""


def digest(acts: dict) -> str:
    out = []
    for celex, a in acts.items():
        arts = a["articles"]
        last = sorted(arts)[-3:]
        parts = []
        for n in sorted(arts):
            parts.append(arts[n][:6000] if n in last else arts[n][:900])
        out.append("{} | {}\n{}".format(a["name"], a["url"], "\n\n".join(parts)))
    return "\n\n".join(out)


def load_acts(fw: str) -> dict:
    cfg = fd.CONFIG[fw]
    acts = {}
    for celex in cfg["mandate_acts"]:
        text, url = fo.legal_text(celex)
        acts[celex] = {"text": text, "url": url, "articles": fd.split_articles(text), "name": cfg["names"][celex]}
    return acts


def stage_plan(fw: str) -> None:
    acts = load_acts(fw)
    cfg = fd.CONFIG[fw]
    base = acts[cfg["base"]]
    print("{}: {} Artikel im Basisrechtsakt".format(fw, len(base["articles"])), flush=True)
    source = digest({cfg["base"]: base})
    data = fd.cached(fw, fo.SYSTEM + NOTE, "QUELLE:\n" + source, ("summary", "what", "audience", "packages", "mandates", "timeline"))
    dropped = fo.check(data, "\n".join(a["text"] for a in acts.values()))
    data.update(
        sources=[{"label": "{} auf EUR-Lex".format(a["name"]), "url": a["url"]} for a in acts.values()],
        stand=dt.date.today().strftime("%d.%m.%Y"), draft=True)
    store = fo.load(fo.OUT)
    if fw in store and not store[fw].get("draft"):
        sys.exit("Plan {} ist schon freigegeben, nichts überschrieben".format(fw))
    store[fw] = data
    fo.save(store)
    print("plan {}: {} Pakete, {} Termine, {} Daten verworfen".format(fw, len(data["packages"]), len(data["timeline"]), dropped))


SPEC_SYSTEM = """Du gliederst den Umsetzungsleitfaden eines Rahmenwerks für Compliance-Officer von Finanzinstituten. Du bekommst die PAKETE (Titel, Fundstellen, Pflichten in Kurzform). Mache aus jedem Paket genau ein Thema.
Regeln:
- groups: 3 bis 5 Gruppen, Buchstaben A, B, C ... in sinnvoller Umsetzungsreihenfolge, kurze sachliche Namen ohne Versalien.
- Je Paket ein Thema: {"id": kleingeschrieben ASCII, bindestrichfrei, eindeutig, "group": Buchstabe, "plan": Nummer des Pakets ab 0, "title": Titel (kann den Pakettitel glätten), "refs": Fundstellen des Pakets wörtlich, "sections": [[Überschrift des Unterkapitels, Fundstelle], ...]}.
- sections: 2 bis 5 Unterkapitel je Thema, sprechende Überschrift ohne Artikelnummer, Fundstelle aus den refs des Pakets, zusammen deckt es alle Pflichten des Pakets ab.
- page: Für die 5 bis 8 wichtigsten Themen mit vielen Pflichten (viel Arbeit für das Institut) eine eigene Unterseite {"slug": "<rahmenwerk-id>-<thema>" kleingeschrieben mit Bindestrichen, "title": SEO-Überschrift wie in einem Fachblog, die eine konkrete Suchanfrage trifft (max. 90 Zeichen, mit Rahmenwerksnamen, ohne Doppelpunkt-Ketten), "teaser": 2 Sätze, was die Seite bietet und warum der Klick lohnt, "button": max. 40 Zeichen, Handlung}. Für die übrigen Themen kein page.
- Nur Fakten aus den Paketen. Deutsch, keine Versalien.
Antworte nur mit JSON: {"groups": {"A": "..."}, "topics": [...]}"""


def stage_spec(fw: str) -> None:
    plan = fo.load(fo.OUT)[fw]
    pk = [{"nr": i, "title": p["title"], "refs": p["refs"], "pflichten": len(p["obligations"]),
           "auszug": [o[:140] for o in p["obligations"][:4]]} for i, p in enumerate(plan["packages"])]
    out = fd.cached(fw, SPEC_SYSTEM, "RAHMENWERK: {}\nPAKETE:\n{}".format(fw, json.dumps(pk, ensure_ascii=False)), ("groups", "topics"))
    topics = out["topics"]
    ids = [t["id"] for t in topics]
    if sorted(t["plan"] for t in topics) != list(range(len(plan["packages"]))) or len(set(ids)) != len(ids):
        raise RuntimeError("Themen decken die Pakete nicht genau einmal ab")
    for t in topics:
        t["refs"] = plan["packages"][t["plan"]]["refs"]
        if not 1 <= len(t["sections"]) <= 6 or t["group"] not in out["groups"]:
            raise RuntimeError("Thema ungültig: " + t["id"])
        if t.get("page"):
            t["page"]["slug"] = re.sub(r"[^a-z0-9-]+", "-", t["page"]["slug"].lower()).strip("-")
            if not t["page"]["slug"].startswith(fw + "-"):
                t["page"]["slug"] = fw + "-" + t["page"]["slug"]
        else:
            t.pop("page", None)
    store = json.load(open(SPEC, encoding="utf-8"))
    store[fw] = {"laws": [], "groups": out["groups"], "topics": topics}
    fo.atomic_dump(SPEC, store)
    print("spec {}: {} Themen, {} Unterseiten".format(fw, len(topics), sum(1 for t in topics if t.get("page"))))


def stage_publish(fw: str) -> None:
    store = fo.load(fo.OUT)
    store[fw].pop("draft", None)
    fo.save(store)
    print("freigegeben:", fw)


def mark_processed(fw: str) -> None:
    """Meldungen, die schon existieren, sind im Leitfaden aus dem Rechtstext abgedeckt: keine Ergänzungsflut."""
    store, rich = fo.load(fo.OUT), fo.load(fo.RICH)
    data_ts = open(fo.DATA_TS, encoding="utf-8").read()
    plan = store[fw]
    plan["processed"] = sorted(set(plan.get("processed", [])) | set(fo.pending(plan, fo.scope_of(fw, data_ts), rich)))
    fo.save(store)


STAGES = {"plan": stage_plan, "deepen": fd.deepen, "spec": stage_spec, "guide": lambda fw: fg.build(fw, []),
          "publish": stage_publish}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in NEW:
        sys.exit(__doc__)
    fw = sys.argv[1]
    for name in sys.argv[2:] or list(STAGES):
        print("== {} {}".format(fw, name), flush=True)
        if name == "deepen":
            mark_processed(fw)
        STAGES[name](fw)
