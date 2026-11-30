"""EU-Dach mit nationalem Unterrahmenwerk (Nutzerentscheidung 30.11.2026).

Die Zuordnungsregeln kennen nur das Dach. Erst beim Export wandert eine Meldung
nach der Quelle ins deutsche Kind (bzw. beim ZAG aus dem deutschen ins EU-Dach).
"""
import re
from urllib.parse import urlparse

# Dach-IDs mit deutschem Kind "<id>de".
SPLIT = ("nis2", "sanctions", "dgsd", "complaints", "hinschg", "ecspr", "zkg", "dltpilot", "crs",
         "dsgvo", "lksg", "consumer", "krzwmg", "fitproper", "mcd", "pfandbg", "sonstige")
CHILD = {f: ("desonstige" if f == "sonstige" else f + "de") for f in SPLIT}
BASE = {c: f for f, c in CHILD.items()}
# Deutsche Stellen berichten auch über EU-Gremien; der Inhalt entscheidet.
EU_CONTENT = re.compile(r"\b(edsa|edpb)\b", re.IGNORECASE)


def route(fw_id: str, url: str, src: str = "", title: str = "") -> str:
    host = (urlparse(url or "").netloc or src or "").lower()
    if fw_id == "zag":
        return "psd2" if host.endswith("europa.eu") else "zag"
    if fw_id in CHILD and host.endswith(".de") and not EU_CONTENT.search(title or ""):
        return CHILD[fw_id]
    return fw_id


def route_updates(updates: dict) -> dict:
    """updates: {Rahmenwerk: [Update]} im Format von live.json."""
    out: dict = {}
    for fw_id, ups in updates.items():
        for u in ups:
            target = route(fw_id, u.get("url", ""), u.get("src", ""), (u.get("ti") or {}).get("de", ""))
            out.setdefault(target, []).append(u)
    return out


if __name__ == "__main__":
    assert route("nis2", "https://www.bsi.bund.de/x") == "nis2de"
    assert route("nis2", "https://eur-lex.europa.eu/x") == "nis2"
    assert route("sonstige", "https://www.bafin.de/x") == "desonstige"
    assert route("dsgvo", "https://www.bfdi.bund.de/x", title="EDSA startet Konsultation") == "dsgvo"
    assert route("zag", "https://curia.europa.eu/x") == "psd2"
    assert route("zag", "https://www.bafin.de/x") == "zag"
    assert route("mica", "https://www.bafin.de/x") == "mica"
    print("ok")
