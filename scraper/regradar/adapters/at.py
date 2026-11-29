"""Österreichische Quellen (jur "AT"): RIS (Bundesgesetzblatt, Begutachtungen,
Regierungsvorlagen, OGH/VfGH/VwGH) und die WiEReG-Seiten des Finanzministeriums.

Zugänge, geprüft am 29.11.2026:
- RIS: offene Daten, API https://data.bka.gv.at/ris/api/v2.6/ (ohne Schlüssel).
  BgblAuth filtert über "Kundmachung.Von", Begut und RegV über "ImRisSeit",
  Judikatur über "EntscheidungsdatumVon".
- BMF: robots.txt erlaubt die Seiten; Dokumente sind PDF-Links im HTML.
Bei 403/429 sofort abbrechen, nie umgehen. Die FMA ist keine Quelle.
"""
import html as _html
import json
import re
import urllib.parse
from datetime import date, timedelta
from typing import List, Optional

from .. import http
from ..models import DiscoveredDocument
from .base import SourceAdapter

RIS_API = "https://data.bka.gv.at/ris/api/v2.6/"
SINCE = "2026-11-01"   # älteres ist kuratiert bzw. würde Radar und Mails fluten
MAX_PAGES = 10

# Titelfilter: Das Bundesgesetzblatt enthält alle Rechtsgebiete.
AT_FINANCE = re.compile(
    r"finanzmarkt|geldwäsche|terrorismusfinanzierung|wirtschaftliche[nr]? eigentümer|wiereg|"
    r"bankwesengesetz|\bbwg\b|sparkassen|bausparkasse|pfandbrief|einlagensicherung|"
    r"sanierungs- und abwicklung|kreditinstitut|kreditdienstleister|zahlungsdienst|e-geld|"
    r"zahlungskonto|wertpapier|börse|kapitalmarkt|investmentfonds|alternative investmentfonds|"
    r"versicherungsaufsicht|versicherungsvertrag|versicherungsunternehmen|pensionskassen|"
    r"vorsorgekasse|mitarbeiter- und selbständigenvorsorge|verbraucherkredit|"
    r"hypothekar- und immobilienkredit|sanktionengesetz|kryptowert|\bmica|"
    r"digitale operationale resilienz|dora-|kontenregister|online-identifikation|"
    r"sorgfaltspflichten|referenzwerte|verbriefung|ratingagenturen|zentrale gegenparteien|"
    r"zentralverwahrer|crowdfunding|schwarmfinanzierung|devisengesetz|nationalbankgesetz",
    re.IGNORECASE)


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _ris(path: str, params: dict):
    """Alle Trefferseiten (je 100) einer RIS-Abfrage."""
    for page in range(1, MAX_PAGES + 1):
        q = dict(params, DokumenteProSeite="OneHundred", Seitennummer=page)
        res, err = http.get(RIS_API + path + "?" + urllib.parse.urlencode(q),
                            extra_headers={"Accept": "application/json"})
        if err or res is None or res.status != 200:
            raise RuntimeError("RIS nicht erreichbar: {}".format(err or (res.status if res else "?")))
        root = json.loads(res.text())["OgdSearchResult"]
        if "Error" in root:
            raise RuntimeError("RIS-Fehler: {}".format(root["Error"].get("Message")))
        results = root.get("OgdDocumentResults") or {}
        refs = results.get("OgdDocumentReference") or []
        refs = refs if isinstance(refs, list) else [refs]
        for ref in refs:
            yield ref["Data"]
        if page * 100 >= int((results.get("Hits") or {}).get("#text", 0)) or not refs:
            return


def _html_url(data: dict) -> Optional[str]:
    refs = (data.get("Dokumentliste") or {}).get("ContentReference") or []
    refs = refs if isinstance(refs, list) else [refs]
    for ref in refs:
        if ref.get("ContentType") == "MainDocument":
            urls = ref["Urls"]["ContentUrl"]
            for u in urls if isinstance(urls, list) else [urls]:
                if u["DataType"] == "Html":
                    # Gleiche Schreibweise wie die kuratierten Links in data.ts.
                    return u["Url"].replace("https://ogd.ris.bka.gv.at", "https://www.ris.bka.gv.at")
    return None


class RisLawAdapter(SourceAdapter):
    """Bundesgesetzblatt, Ministerialentwürfe und Regierungsvorlagen."""

    def discover(self, since: Optional[str] = None) -> List[DiscoveredDocument]:
        since = max(since or (date.today() - timedelta(days=45)).isoformat(), SINCE)
        queries = [
            ("BgblAuth", {"Kundmachung.Von": since}, "LAW", "PUBLISHED"),
            ("Begut", {"ImRisSeit": "EinemMonat"}, "CONSULTATION", "CONSULTATION"),
            ("RegV", {"ImRisSeit": "EinemMonat"}, "DRAFT_LAW", "DRAFT"),
        ]
        docs = []
        for app, params, doc_type, status in queries:
            for data in _ris("Bundesrecht", dict(params, Applikation=app)):
                d = parse_law(data, app, doc_type, status, self.source_id)
                if d and d.publication_date >= since:
                    docs.append(d)
        return docs

    def normalize(self, d, raw_content):
        doc = super().normalize(d, raw_content)
        doc.consultation_deadline = d.extra.get("deadline")
        doc.reference_number = d.extra.get("ref")
        if raw_content:
            from .base import strip_html
            doc.full_text = strip_html(raw_content.decode("utf-8", errors="replace"))[:2000000]
        return doc


def parse_law(data: dict, app: str, doc_type: str, status: str, source_id: str) -> Optional[DiscoveredDocument]:
    meta = data["Metadaten"]
    law = meta["Bundesrecht"]
    detail = law.get(app) or {}
    title = _clean(law.get("Titel") or law.get("Kurztitel"))
    short = _clean(law.get("Kurztitel"))
    if not AT_FINANCE.search(short + " " + title):
        return None
    url = _html_url(data)
    published = (detail.get("Ausgabedatum") or detail.get("BeginnBegutachtungsfrist")
                 or detail.get("Beschlussdatum") or (meta.get("Allgemein") or {}).get("Geaendert"))
    if not url or not published:
        return None
    prefix = {"Begut": "Begutachtungsentwurf: ", "RegV": "Regierungsvorlage: "}.get(app, "")
    ref = detail.get("Bgblnummer")
    full = prefix + (short or title)
    if ref:
        full = "{} ({})".format(full, ref)
    return DiscoveredDocument(
        source_id=source_id, external_id=meta["Technisch"]["ID"], title=full[:500],
        detail_url=url, document_url=url, document_type=doc_type,
        authority="Republik Österreich", jurisdiction="AT",
        publication_date=published[:10], language="de", status=status,
        extra={"deadline": (detail.get("EndeBegutachtungsfrist") or "")[:10] or None,
               "ref": ref, "long_title": title})


# --------------------------------------------------------------- Höchstgerichte

# Vorfilter per Volltextsuche: OGH und VwGH entscheiden mehrere hundert Fälle
# im Monat. Ob eine Entscheidung Institute betrifft, prüft regradar/courts.py.
COURT_TERMS = ["Bank*", "Kreditinstitut*", "Versicherer*", "Finanzmarktaufsicht*", "Zahlungsdienst*",
               "Wertpapier*", "Geldwäsche*"]
COURTS = [("Justiz", "OGH", {"Gericht": "OGH"}, COURT_TERMS),
          ("Vfgh", "VfGH", {}, COURT_TERMS),
          ("Vwgh", "VwGH", {}, ["Finanzmarktaufsicht*", "Kreditinstitut*", "Versicherungsunternehmen*",
                                "Wertpapierfirma*", "Zahlungsinstitut*", "Geldwäsche*"])]
# Strafsachen des OGH betreffen Institute fast nie.
OGH_CRIMINAL = re.compile(r"^\d{1,2} ?(Os|Ns|Bkd|Ds)")


class RisCourtAdapter(SourceAdapter):
    def discover(self, since: Optional[str] = None) -> List[DiscoveredDocument]:
        since = max(since or (date.today() - timedelta(days=90)).isoformat(), SINCE)
        docs = {}
        for app, court, extra, terms in COURTS:
            for term in terms:
                params = dict(extra, Applikation=app, EntscheidungsdatumVon=since, Suchworte=term)
                params["Dokumenttyp.SucheInEntscheidungstexten"] = "true"
                params["Dokumenttyp.SucheInRechtssaetzen"] = "false"
                for data in _ris("Judikatur", params):
                    d = parse_decision(data, court, self.source_id)
                    if d:
                        docs[d.external_id] = d
        return list(docs.values())

    def fetch_url(self, d):
        return None   # den Volltext lädt courts.py nur für neue Entscheidungen

    def normalize(self, d, raw_content):
        doc = super().normalize(d, raw_content)
        doc.reference_number = d.extra.get("az")
        return doc


def parse_decision(data: dict, court: str, source_id: str) -> Optional[DiscoveredDocument]:
    meta = data["Metadaten"]
    case = meta["Judikatur"]
    if case.get("Dokumenttyp") != "Text":
        return None
    az = case["Geschaeftszahl"]["item"]
    az = az[0] if isinstance(az, list) else az
    decided = (case.get("Entscheidungsdatum") or "")[:10]
    url = _html_url(data)
    if not url or not decided or (court == "OGH" and OGH_CRIMINAL.match(az)):
        return None
    return DiscoveredDocument(
        source_id=source_id, external_id=meta["Technisch"]["ID"],
        title="{}, {} vom {}".format(court, az, decided),
        detail_url=url, document_url=url, document_type="COURT_DECISION",
        authority=court, jurisdiction="AT", publication_date=decided,
        language="de", status="PUBLISHED", extra={"az": az})


# --------------------------------------------------------------- BMF (WiEReG)

BMF = "https://www.bmf.gv.at"
BMF_PAGES = [BMF + "/services/wiereg/kontakt-wiereg.html",
             BMF + "/services/wiereg/rechtliche-grundlagen-faq-fallbeispiele-wiereg.html"]
BMF_WANTED = re.compile(r"news|erlass|fallbeispiel|faq|leitfaden", re.IGNORECASE)


def parse_bmf(page: str, source_id: str, today: str) -> List[DiscoveredDocument]:
    """PDF-Links zu News, Erlass, FAQ und Fallbeispielen. Die Seite nennt kein
    Datum je Link; maßgeblich ist der erste Fund. Jahreszahlen vor 2026 im Titel
    oder Dateinamen sind Altbestand."""
    docs = []
    for href, label in re.findall(r'<a\s[^>]*href="([^"]*/dam/jcr:[^"]+\.pdf)"[^>]*>(.*?)</a>', page, re.S):
        title = re.sub(r"\s*\((PDF|pdf)[^)]*\)\s*$", "", _clean(label))
        name = urllib.parse.unquote(href.rsplit("/", 1)[1])
        if not BMF_WANTED.search(title + " " + name):
            continue
        years = [int(y) for y in re.findall(r"20[12]\d", title + " " + name)]
        if not years or max(years) < 2026:
            continue
        url = href if href.startswith("http") else BMF + href
        if "News" in name and "News" not in title:
            title = name[:-4].replace("_", " ")
        docs.append(DiscoveredDocument(
            source_id=source_id, external_id=url.split("/dam/")[1].split("/")[0] + "/" + name,
            title="WiEReG: {}".format(title)[:500], detail_url=url, document_url=url,
            document_type="ADMINISTRATIVE_PRACTICE", authority="BMF Österreich", jurisdiction="AT",
            publication_date=today, language="de", status="PUBLISHED"))
    return docs


class BmfAtAdapter(SourceAdapter):
    def discover(self, since: Optional[str] = None) -> List[DiscoveredDocument]:
        docs = {}
        for page in BMF_PAGES:
            res, err = http.get(page)
            if err or res is None or res.status != 200:
                raise RuntimeError("BMF nicht erreichbar: {}".format(err or (res.status if res else "?")))
            for d in parse_bmf(res.text(), self.source_id, date.today().isoformat()):
                docs[d.external_id] = d
        return list(docs.values())
