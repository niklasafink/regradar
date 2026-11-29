"""Verbindliche Abteilungsnamen (ABTEILUNGEN.md). Aufruf als Skript zieht rich.json und overview.json nach."""
import json
import os

_BY_NAME = {
    "Compliance / Geldwäscheprävention": [
        "Compliance und Geldwäsche", "Compliance / Geldwäsche", "Compliance/Geldwäscheprävention",
        "Compliance und Geldwäscheprävention", "Geldwäscheprävention", "Compliance und AML",
        "Compliance und AML/CFT", "AML/CFT- und Sanctions-Compliance", "Geldwäsche-Compliance",
        "Compliance und GwG-Fachstelle", "Compliance / GwG-Fachstelle", "Geldwäschefunktion",
        "Geldwäschebeauftragter / AML", "Group Compliance / AML", "Geldwäschereifachstelle"],
    "IT": ["IT und Datenmanagement", "IT / Datenmanagement", "Datenmanagement und IT"],
    "Vertrieb / Markt": [
        "Kundengeschäft und KYC", "Vertrieb", "Markt und Vertrieb", "Vertrieb / Kundenbetreuung",
        "Kundenbetreuung und Vertrieb", "Markt und Kundenbetreuung", "Vertrieb und Beratung", "KYC",
        "KYC und Onboarding", "KYC / Kunden-Onboarding", "KYC und Kundenannahme", "Kundenbetreuung",
        "Kundengeschäft und Onboarding", "Onboarding und Kundenbetreuung", "Kundenannahme und Vertrieb"],
    "Zahlungsverkehr / Marktservice": [
        "Zahlungsverkehr und Betrieb", "Zahlungsverkehr", "Zahlungsverkehr und Kasse",
        "Zahlungsverkehr und Abwicklung", "Operations und Zahlungsverkehr", "Zahlungsverkehr und Konten"],
    "Rechtsabteilung": ["Recht und Gesellschaftsrecht", "Recht", "Rechtsdienst", "Recht / Gesellschaftssekretariat"],
    "Compliance / Rechtsabteilung": ["Compliance und Recht", "Recht und Compliance", "Legal und Compliance"],
    "Produktmanagement / Fachbereiche": ["Spezial- und Produktbereiche"],
    "Zentrales Auslagerungsmanagement": ["Auslagerungsmanagement"],
    "Vorstand / Aufsichtsrat": [
        "Leitungs- und Aufsichtsorgane", "Leitungs- und Aufsichtsorgan", "Leitungsorgan",
        "Geschäftsleitung und Aufsicht", "Leitungsorgan und Management"],
    "Personal": ["Personal und Schulung", "Personal / Schulung", "HR"],
    "Interne Revision": ["Revision", "Audit-Funktion"],
    "Rechnungswesen / Einkauf": ["Finanzen und Einkauf"],
}
ALIASES = {old: new for new, olds in _BY_NAME.items() for old in olds}
_RANK = {"gering": 0, "mittel": 1, "hoch": 2}

PROMPT = ("Abteilungsnamen: Meinst du eine dieser Abteilungen, nutze exakt diesen Namen: "
          "Compliance / Geldwäscheprävention, IT, Vertrieb / Markt, Zahlungsverkehr / Marktservice, "
          "Rechtsabteilung, Produktmanagement / Fachbereiche, Zentrales Auslagerungsmanagement, "
          "Vorstand / Aufsichtsrat, Personal, Datenschutz, Interne Revision, Rechnungswesen / Einkauf.")


def rename(items: list) -> list:
    """Namen oder {name, detail, workload}; gleiche Namen werden zusammengeführt."""
    out = {}
    for x in items:
        if isinstance(x, str):
            name = ALIASES.get(x, x)
            out.setdefault(name, name)
            continue
        x = {**x, "name": ALIASES.get(x["name"], x["name"])}
        kept = out.setdefault(x["name"], x)
        if kept is not x:
            if x.get("detail") and x["detail"] not in kept.get("detail", ""):
                kept["detail"] = (kept.get("detail", "") + " " + x["detail"]).strip()
            if _RANK.get(x.get("workload"), -1) > _RANK.get(kept.get("workload"), -1):
                kept["workload"] = x["workload"]
    return list(out.values())


def apply(node):
    """Benennt jede departments-Liste in einer JSON-Struktur um (in place)."""
    if isinstance(node, dict):
        if isinstance(node.get("departments"), list):
            node["departments"] = rename(node["departments"])
        for value in node.values():
            apply(value)
    elif isinstance(node, list):
        for value in node:
            apply(value)
    return node


if __name__ == "__main__":
    lib = os.path.join(os.path.dirname(__file__), "..", "..", "web", "lib")
    for file in ("rich.json", "overview.json"):
        path = os.path.join(lib, file)
        with open(path, encoding="utf-8") as f:
            raw = f.read()
        data = apply(json.loads(raw))
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=1) + ("\n" if raw.endswith("\n") else ""))
