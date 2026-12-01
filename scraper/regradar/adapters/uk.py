"""Britische Quellen (jur "UK"): FCA, Bank of England/PRA, legislation.gov.uk,
gov.uk (HM Treasury, OFSI), PSR, The Pensions Regulator, FRC, ICO und UK
Supreme Court.

Recherche 30.11.2026, nur frei abrufbare Zugänge mit dem Projekt-User-Agent:
- FCA: RSS news/rss.xml und publications/rss.xml (je 20 Einträge). robots.txt
  verbietet Adressen mit Query-String; beide Feeds haben keinen.
- Bank of England: RSS prudential-regulation-publications, publications, news.
- legislation.gov.uk: Atom "new/uksi" und "new/ukpga" (Crawl-delay 5 s).
- gov.uk: Atom der Suche (HM Treasury) und der Organisationsseite (OFSI).
- PSR, TPR, FRC: kein Feed, Listenseiten serverseitig im HTML.
- ICO: kein Feed, Sitemap plus Detailseite (Crawl-delay 6 s), nur Adressen mit
  Finanzbezug.
- UK Supreme Court: supremecourt.uk (Crown Copyright, Open Government Licence).
  NICHT Find Case Law (caselaw.nationalarchives.gov.uk): dessen Open Justice
  Licence nimmt "computational analysis" aus, ausdrücklich auch KI und die
  automatische Einordnung von Urteilen; dafür braucht es eine eigene Lizenz.
Bei Fehlern (auch 403/429) bricht der Lauf der Quelle ab, nie umgehen.

Reden, Blogs und Forschung werden schon hier verworfen (sie sollen weder in
Meldungen noch in die Aufsichtspraxis). Die fachliche Auswahl und Zuordnung
steht in regradar/ukrules.py.
"""
import html as _html
import os
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import List, Optional
from urllib.parse import urljoin, urlparse

from .. import http
from ..models import DiscoveredDocument
from ..ukrules import HMT_PREFILTER, ICO_SLUG_PREFILTER, LEGISLATION_PREFILTER
from .base import SourceAdapter
from .rss import refine_type

# Erstlauf-Fenster ohne --since: kein Altbestand in die Datenbank.
DEFAULT_DAYS = 45


def _clean(s: str) -> str:
    s = re.sub(r"<[^>]+>", " ", s or "")
    return re.sub(r"\s+", " ", _html.unescape(s)).replace("\xa0", " ").strip()


def _fetch(url: str, pause: float = 0.0) -> bytes:
    if pause:
        time.sleep(pause)
    result, err = http.get(url)
    if err or result is None or result.status != 200:
        raise RuntimeError("Abruf fehlgeschlagen: {} ({})".format(url, err or result.status))
    return result.content


def _page(url: str, pause: float = 0.0) -> str:
    return _fetch(url, pause).decode("utf-8", errors="replace")


def parse_date(value: str) -> Optional[str]:
    """RFC 822, ISO, "Monday, November 30, 2026 - 17:00" (FCA),
    "Thursday 26 November 2026" (TPR), "30/07/2026" (PSR)."""
    value = _clean(value)
    if not value:
        return None
    if re.match(r"\d{4}-\d{2}-\d{2}", value):
        return value[:10]
    for text, fmt in (
            (value, "%A, %B %d, %Y - %H:%M"),
            (value, "%d/%m/%Y"),
            (re.sub(r"^[A-Za-z]+day,? ", "", value), "%d %B %Y")):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    try:
        return parsedate_to_datetime(value).strftime("%Y-%m-%d")
    except (TypeError, ValueError, IndexError):
        return None


def doc_type(title: str, url: str = "") -> str:
    t = title or ""
    if re.match(r"(?i)(\w{2,5}\s)?(PS|FS)\d{1,2}/\d{1,2}\b|policy statement|feedback statement", t) \
            or "/policy-statements/" in url:
        return "FINAL_REPORT"
    if re.match(r"(CP|DP|GC)\d{1,3}/\d{1,2}\b", t) or re.search(r"(?i)call for (input|evidence)", t) \
            or re.search(r"/(consultations?|consultation-papers|discussion-papers|calls-input|guidance-consultations)/", url):
        return "CONSULTATION"
    if re.search(r"(?i)supervisory statement|\bSS\d{1,2}/\d{2}\b", t):
        return "SUPERVISORY_STATEMENT"
    if re.search(r"(?i)\bguidance\b", t):
        return "GUIDELINE"
    return refine_type(t, "OTHER")


def parse_feed(xml_bytes: bytes) -> list:
    """RSS 2.0 und Atom -> [{title, link, summary, date, category}]."""
    root = ET.fromstring(xml_bytes)
    out = []
    for el in root.iter():
        if el.tag.rsplit("}", 1)[-1] not in ("item", "entry"):
            continue
        f = {}
        for c in el:
            name = c.tag.rsplit("}", 1)[-1]
            if name == "link":
                # Atom: der Link ohne rel bzw. rel="alternate" vom Typ HTML
                href = c.get("href")
                if href is None:
                    f.setdefault("link", (c.text or "").strip())
                elif c.get("rel") in (None, "alternate") and c.get("type") in (None, "text/html"):
                    f.setdefault("link", href)
            elif name == "category":
                f.setdefault("category", c.get("term") or (c.text or "").strip())
            else:
                f.setdefault(name, (c.text or "").strip())
        out.append({
            "title": _clean(f.get("title", "")),
            "link": f.get("link", ""),
            "summary": _clean(f.get("description") or f.get("summary") or ""),
            "date": parse_date(f.get("pubDate") or f.get("published") or f.get("updated") or ""),
            "category": f.get("category", ""),
        })
    return [i for i in out if i["title"] and i["link"]]


class _UkAdapter(SourceAdapter):
    def doc(self, url: str, title: str, published: Optional[str], summary: str = "",
            dtype: Optional[str] = None, authority: Optional[str] = None,
            reference: Optional[str] = None) -> DiscoveredDocument:
        return DiscoveredDocument(
            source_id=self.source_id,
            external_id=urlparse(url).path.rstrip("/") or url,
            title=title[:500], detail_url=url, document_url=url,
            document_type=dtype or doc_type(title, url),
            authority=authority or self.source["authority"], jurisdiction="UK",
            publication_date=published, language="en", status="PUBLISHED",
            extra={"summary": summary[:4000], "reference": reference or uk_reference(title)})

    def cutoff(self, since: Optional[str]) -> str:
        return since or (date.today() - timedelta(days=DEFAULT_DAYS)).isoformat()

    def items(self, since: Optional[str]) -> list:
        raise NotImplementedError

    def discover(self, since: Optional[str] = None) -> List[DiscoveredDocument]:
        start, out = self.cutoff(since), {}
        for d in self.items(start):
            if d.publication_date and d.publication_date >= start:
                out.setdefault(d.external_id, d)
        return list(out.values())

    def fetch_url(self, d):
        return None   # Metadaten genügen; den Volltext holt summarize bei Bedarf

    def normalize(self, d, raw_content):
        doc = super().normalize(d, raw_content)
        doc.summary = d.extra.get("summary") or None
        doc.reference_number = d.extra.get("reference")
        return doc


def uk_reference(title: str) -> Optional[str]:
    m = re.match(r"((?:PRA |FCA )?(?:PS|CP|DP|GC|FG|FS|SS)\d{1,3}/\d{1,3})\b", title or "")
    return m.group(1) if m else None


# ------------------------------------------------------------------- FCA, BoE

FCA_FEEDS = ("https://www.fca.org.uk/news/rss.xml",
             "https://www.fca.org.uk/publications/rss.xml")
FCA_SKIP_CATEGORY = re.compile(
    r"(?i)speech|blog|research|corporate document|podcast|event|warning|decision notice|final notice")
FCA_SKIP_URL = re.compile(
    r"/news/(speeches|blogs|warnings)/|/publications/(external-research|research|corporate|"
    r"occasional-papers|research-notes|research-articles|documents/annual)|/(data|events)/")


def fca_docs(adapter, items: list) -> list:
    return [adapter.doc(i["link"], i["title"], i["date"], i["summary"]) for i in items
            if not FCA_SKIP_CATEGORY.search(i["category"]) and not FCA_SKIP_URL.search(i["link"])]


class FcaAdapter(_UkAdapter):
    def items(self, since):
        return [d for url in FCA_FEEDS for d in fca_docs(self, parse_feed(_fetch(url, 1.0)))]


BOE_PRUDENTIAL = "https://www.bankofengland.co.uk/rss/prudential-regulation-publications"
BOE_FEEDS = (BOE_PRUDENTIAL,
             "https://www.bankofengland.co.uk/rss/publications",
             "https://www.bankofengland.co.uk/rss/news")
BOE_SKIP_URL = re.compile(
    r"/(speech|working-paper|weekly-report|statistics|statistical-article|minutes|"
    r"monetary-policy-summary-and-minutes|monetary-policy-report|financial-stability-report|"
    r"financial-stability-in-focus|financial-policy-committee-record|quarterly-bulletin|"
    r"bank-overground|macro-technical-paper|events?|letter|markets|explainers|"
    r"agents-summary|regulatory-digest|inflation-attitudes-survey|credit-conditions-survey|"
    r"money-and-credit)(/|$)")


def boe_docs(adapter, items: list) -> list:
    out = []
    for i in items:
        if BOE_SKIP_URL.search(urlparse(i["link"]).path):
            continue
        out.append(adapter.doc(
            i["link"], i["title"], i["date"], i["summary"],
            authority="PRA" if "/prudential-regulation/" in i["link"] else "Bank of England"))
    return out


class BoeAdapter(_UkAdapter):
    def items(self, since):
        return [d for url in BOE_FEEDS for d in boe_docs(self, parse_feed(_fetch(url, 1.0)))]


# --------------------------------------------------------- legislation.gov.uk

LEGISLATION_FEEDS = (("https://www.legislation.gov.uk/new/ukpga/data.feed", "LAW"),
                     ("https://www.legislation.gov.uk/new/uksi/data.feed", "REGULATION"))
LEGISLATION_PAUSE = 5.0   # Crawl-delay laut robots.txt
LEGISLATION_MAX_PAGES = 15


def legislation_url(link: str) -> str:
    return re.sub(r"^http://", "https://", link or "").replace("/id/", "/")


def legislation_docs(adapter, items: list, dtype: str) -> list:
    return [adapter.doc(legislation_url(i["link"]), i["title"], i["date"], i["summary"], dtype=dtype)
            for i in items if LEGISLATION_PREFILTER.search(i["title"])]


class LegislationUkAdapter(_UkAdapter):
    def items(self, since):
        out = []
        for feed, dtype in LEGISLATION_FEEDS:
            for page in range(1, LEGISLATION_MAX_PAGES + 1):
                url = feed if page == 1 else "{}?page={}".format(feed, page)
                items = parse_feed(_fetch(url, LEGISLATION_PAUSE))
                out += legislation_docs(self, items, dtype)
                if not items or all((i["date"] or "") < since for i in items):
                    break
        return out


# --------------------------------------------------------------------- gov.uk

HMT_FEEDS = tuple(
    "https://www.gov.uk/search/{}.atom?organisations%5B%5D=hm-treasury".format(kind)
    for kind in ("policy-papers-and-consultations", "news-and-communications"))
OFSI_FEEDS = (
    "https://www.gov.uk/government/organisations/office-of-financial-sanctions-implementation.atom",)


def govuk_docs(adapter, items: list, prefilter=None) -> list:
    out = []
    for i in items:
        url = urljoin("https://www.gov.uk/", i["link"])
        if "/government/speeches/" in url:
            continue
        title = re.sub(r"^(Guidance|Press release|News story|Policy paper|Notice): ", "", i["title"])
        if prefilter and not prefilter.search("{} {}".format(title, i["summary"])):
            continue
        dtype = "CONSULTATION" if "/government/consultations/" in url else None
        out.append(adapter.doc(url, title, i["date"], i["summary"], dtype=dtype))
    return out


class HmtAdapter(_UkAdapter):
    def items(self, since):
        return [d for url in HMT_FEEDS
                for d in govuk_docs(self, parse_feed(_fetch(url, 1.0)), HMT_PREFILTER)]


class OfsiAdapter(_UkAdapter):
    def items(self, since):
        return [d for url in OFSI_FEEDS for d in govuk_docs(self, parse_feed(_fetch(url, 1.0)))]


# ----------------------------------------------------------- PSR, TPR, FRC

PSR = "https://www.psr.org.uk"
PSR_PAGES = ("/news-and-updates/latest-news/", "/publications/consultations/",
             "/publications/policy-statements/")


def parse_psr(page_html: str) -> list:
    """Karten der Nachrichtenliste und der Publikationslisten."""
    out = []
    for m in re.finditer(
            r'<a\b[^>]*href="(/news-and-updates/latest-news/news/[^"]+|'
            r'/publications/(?:consultations|policy-statements)/[^"]+)"[^>]*class="m-grid__container"[^>]*>'
            r'(.*?)</a>|<a class="m-publications__card" href="([^"]+)"[^>]*>(.*?)</a>', page_html, re.S):
        path, block = m.group(1) or m.group(3), m.group(2) or m.group(4)
        title = re.search(r'<h3 class="m-(?:grid|publications)__heading">(.*?)</h3>', block, re.S)
        when = re.search(r'(?:datetime="|m-publications__date">)\s*(\d{2}/\d{2}/\d{4})', block)
        if title and when:
            out.append({"url": PSR + path, "title": _clean(title.group(1)), "date": parse_date(when.group(1))})
    return out


class PsrAdapter(_UkAdapter):
    def items(self, since):
        out = []
        for path in PSR_PAGES:
            found = parse_psr(_page(PSR + path, 1.0))
            if not found:
                raise RuntimeError("PSR-Liste ohne Einträge (Seitenaufbau geändert?): " + path)
            out += [self.doc(i["url"], i["title"], i["date"]) for i in found]
        return out


TPR = "https://www.thepensionsregulator.gov.uk"
TPR_LIST = TPR + "/en/media-hub/press-releases"


def parse_tpr(page_html: str) -> list:
    return [{"url": TPR + m.group(1), "title": _clean(m.group(2)), "date": parse_date(m.group(3))}
            for m in re.finditer(
                r'href="(/en/media-hub/press-releases/[^"]+)">([^<]+)</a>\s*</dt>.*?'
                r'item-date-time">\s*<span>(.*?)</span>', page_html, re.S)]


class TprAdapter(_UkAdapter):
    def items(self, since):
        found = parse_tpr(_page(TPR_LIST))
        if not found:
            raise RuntimeError("TPR-Liste ohne Einträge (Seitenaufbau geändert?)")
        return [self.doc(i["url"], i["title"], i["date"]) for i in found]


FRC = "https://www.frc.org.uk"
FRC_LIST = FRC + "/news-and-events/news/"


def parse_frc(page_html: str) -> list:
    out = []
    for blk in page_html.split('class="search__results-item-content"')[1:]:
        a = re.search(r'<a href="([^"]+)" class="search__results-item-title">(.*?)</a>', blk, re.S)
        d = re.search(r'search__results-item-metadata">\s*(\d{1,2} \w+ \d{4})', blk)
        s = re.search(r'search__results-item-description">(.*?)</p>', blk, re.S)
        if a and d:
            out.append({"url": urljoin(FRC, a.group(1)), "title": _clean(a.group(2)),
                        "date": parse_date(d.group(1)), "summary": _clean(s.group(1)) if s else ""})
    return out


class FrcAdapter(_UkAdapter):
    def items(self, since):
        found = parse_frc(_page(FRC_LIST))
        if not found:
            raise RuntimeError("FRC-Liste ohne Einträge (Seitenaufbau geändert?)")
        return [self.doc(i["url"], i["title"], i["date"], i["summary"]) for i in found]


# ------------------------------------------------------------------------ ICO

ICO_SITEMAP = "https://ico.org.uk/sitemap/"
ICO_PAUSE = 6.0           # Crawl-delay laut robots.txt
ICO_MAX_PAGES = 15
ICO_NEWS = re.compile(r"/about-the-ico/(?:media-centre/news-and-blogs|ico-and-stakeholder-consultations)/"
                      r"(\d{4})/(\d{2})/([^/]+)/$")


def ico_candidates(sitemap_xml: str, since: str) -> list:
    """Neue Meldungen und Konsultationen mit Finanzbezug im Adress-Slug."""
    out = []
    for url in re.findall(r"<loc>([^<]+)</loc>", sitemap_xml):
        m = ICO_NEWS.search(url)
        if m and "{}-{}".format(m.group(1), m.group(2)) >= since[:7] \
                and ICO_SLUG_PREFILTER.search(m.group(3)):
            out.append(url)
    return sorted(out, reverse=True)


def parse_ico_page(page_html: str) -> Optional[dict]:
    t = re.search(r"<h1[^>]*>(.*?)</h1>", page_html, re.S)
    d = re.search(r"<span>Date</span>\s*<strong[^>]*>\s*(\d{1,2} \w+ \d{4})", page_html)
    if not (t and d):
        return None
    paras = [_clean(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", page_html[t.end():], re.S)]
    return {"title": _clean(t.group(1)), "date": parse_date(d.group(1)),
            "summary": " ".join(p for p in paras if len(p) > 60)[:900]}


class IcoAdapter(_UkAdapter):
    def items(self, since):
        out = []
        for url in ico_candidates(_page(ICO_SITEMAP), since)[:ICO_MAX_PAGES]:
            item = parse_ico_page(_page(url, ICO_PAUSE))
            if item:
                out.append(self.doc(url, item["title"], item["date"], item["summary"]))
        return out


# --------------------------------------------------------- UK Supreme Court

UKSC = "https://www.supremecourt.uk"
UKSC_LATEST = UKSC + "/news/latest-judgments"


def _field(page_html: str, element_id: str) -> str:
    m = re.search(r'<p id="{}"[^>]*>(.*?)</p>'.format(element_id), page_html, re.S)
    return _clean(m.group(1)) if m else ""


def parse_uksc_case(page_html: str) -> Optional[dict]:
    title = re.search(r'<h1 id="case-title"[^>]*>(.*?)</h1>', page_html, re.S)
    when = parse_date(_field(page_html, "judgment-date"))
    if not (title and when):
        return None
    press = re.search(r'href="(https://(?:www\.)?supremecourt\.uk/uploads/[^"]*press_summary[^"]*\.pdf)"',
                      page_html)
    return {"title": _clean(title.group(1)), "date": when,
            "citation": _field(page_html, "neutral-citation-number"),
            "issue": _field(page_html, "issue"), "facts": _field(page_html, "facts"),
            "press": press.group(1) if press else None}


def uksc_case_paths(page_html: str) -> list:
    return sorted(set(re.findall(r'href="(/cases/(?:uksc|ukpc)-\d{4}-\d{4})"', page_html)))


class UkscAdapter(_UkAdapter):
    """Zuletzt verkündete Urteile (meist wöchentlich, die Quelle läuft täglich).
    Ob ein Urteil Finanzinstitute betrifft, entscheidet regradar/courts.py."""

    def items(self, since):
        out = []
        for path in uksc_case_paths(_page(UKSC_LATEST)):
            case = parse_uksc_case(_page(UKSC + path, 1.0))
            if case:
                cite = case["citation"]
                out.append(self.doc(
                    UKSC + path, "UKSC, {}: {}".format(cite, case["title"]) if cite else case["title"],
                    case["date"], case["issue"], dtype="COURT_DECISION", reference=cite or None))
        return out


def _pdftotext(data: bytes) -> str:
    exe = shutil.which("pdftotext") or "/opt/homebrew/bin/pdftotext"
    if not os.path.exists(exe):
        from ..fulltext import _pdf_text
        return _pdf_text(data)
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        res = subprocess.run([exe, f.name, "-"], capture_output=True, timeout=60)
    return res.stdout.decode("utf-8", errors="replace")


def uksc_decision_text(url: str) -> str:
    """Rechtsfrage, Press Summary (Ergebnis und Gründe) und Sachverhalt."""
    res, _ = http.get(url)
    case = parse_uksc_case(res.text()) if res and res.status == 200 else None
    if not case:
        return ""
    press = ""
    if case["press"]:
        pdf, _ = http.get(case["press"])
        if pdf and pdf.status == 200:
            press = _pdftotext(pdf.content)
    return " ".join(" ".join((case["title"], case["issue"], press, case["facts"])).split())
