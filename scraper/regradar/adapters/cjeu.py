"""EuGH- und EuG-Urteile vollständig über Cellar (SPARQL).

curia (Pressemitteilungen) zeigt nur eine Auswahl. Cellar liefert jedes Urteil
(CELEX 6<Jahr>CJ/TJ<Nr>) mit Titel samt Sachgebiets-Stichworten. Ob ein Urteil
Finanzinstitute betrifft, entscheidet danach regradar/courts.py.
"""
import json
import re
from datetime import date, timedelta
from typing import List, Optional
from urllib.parse import urlencode

from .. import http
from ..models import DiscoveredDocument
from .base import SourceAdapter

LOOKBACK_DAYS = 45  # Cellar trägt Sprachfassungen teils Wochen später nach
QUERY = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?celex ?date ?lang ?title WHERE {
 ?w cdm:resource_legal_id_celex ?celex ; cdm:work_date_document ?date .
 FILTER(?date >= "%s"^^<http://www.w3.org/2001/XMLSchema#date>)
 FILTER(REGEX(STR(?celex), "^6[0-9]{4}(CJ|TJ)[0-9]{4}$"))
 ?e cdm:expression_belongs_to_work ?w ; cdm:expression_title ?title ; cdm:expression_uses_language ?l .
 FILTER(?l IN (<http://publications.europa.eu/resource/authority/language/DEU>,
               <http://publications.europa.eu/resource/authority/language/ENG>))
 BIND(REPLACE(STR(?l), ".*/", "") AS ?lang)
} ORDER BY DESC(?date) LIMIT 5000"""


def case_number(celex: str) -> str:
    """62025CJ0325 -> C-325/25."""
    return "{}-{}/{}".format("C" if celex[5] == "C" else "T", int(celex[7:]), celex[3:5])


def documents(bindings: list, source_id: str = "cjeu") -> List[DiscoveredDocument]:
    by_celex = {}
    for b in bindings:
        entry = by_celex.setdefault(b["celex"]["value"], {"date": b["date"]["value"], "titles": {}})
        entry["titles"][b["lang"]["value"]] = b["title"]["value"]
    docs = []
    for celex, entry in by_celex.items():
        lang = "DEU" if "DEU" in entry["titles"] else "ENG"
        parts = [p.strip() for p in entry["titles"][lang].split("#") if p.strip()]
        case = case_number(celex)
        court = "EuGH" if celex[5] == "C" else "EuG"
        parties = parts[1] if len(parts) > 1 else ""
        keywords = " ".join(parts[2:])
        docs.append(DiscoveredDocument(
            source_id=source_id,
            external_id=celex,
            title=re.sub(r"\s+", " ", "{}, {}: {}".format(court, case, parties)).strip(" :")[:500],
            detail_url="https://eur-lex.europa.eu/legal-content/{}/TXT/?uri=CELEX:{}".format(
                "DE" if lang == "DEU" else "EN", celex),
            document_type="COURT_DECISION",
            authority=court,
            jurisdiction="EU",
            publication_date=entry["date"][:10],
            language="de" if lang == "DEU" else "en",
            status="PUBLISHED",
            extra={"summary": keywords[:4000], "case": case},
        ))
    return docs


class CjeuAdapter(SourceAdapter):
    def discover(self, since: Optional[str] = None) -> List[DiscoveredDocument]:
        start = (date.today() - timedelta(days=LOOKBACK_DAYS)).isoformat()
        url = self.source["discovery_url"] + "?" + urlencode(
            {"query": QUERY % start, "format": "application/sparql-results+json"})
        # Cellar braucht für 45 Tage derzeit 60-80 s (gemessen 03.12.2026); 30 s Standard reichen nicht.
        result, err = http.get(url, timeout=170)
        if err or result is None or result.status != 200:
            raise RuntimeError("Cellar-SPARQL nicht erreichbar: {}".format(err))
        return documents(json.loads(result.content)["results"]["bindings"], self.source_id)

    def fetch_url(self, d: DiscoveredDocument) -> Optional[str]:
        return None  # EUR-Lex antwortet automatisierten Abrufen mit 202

    def normalize(self, d, raw_content):
        doc = super().normalize(d, raw_content)
        doc.summary = d.extra.get("summary")
        doc.reference_number = d.extra.get("case")
        return doc
