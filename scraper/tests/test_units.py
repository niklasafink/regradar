"""Unit-Tests für Parser, Normalizer, Typ-/Referenz-Erkennung und Pipeline-Hashing.

Ausführen:  python3 -m unittest discover -s tests -v
"""
import os
import re
import sys
import sqlite3
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from regradar.adapters.base import strip_html
from regradar.adapters.rss import _links_from_html, _parse_date, extract_reference, refine_type
from regradar.adapters.rii import _to_iso
from regradar.adapters.amla import DATE_RE, _iso
from regradar.models import CanonicalDocument
from regradar.pipeline import _normalized_hash


class TypeRefinement(unittest.TestCase):
    def test_consultation_de(self):
        self.assertEqual(refine_type("BaFin startet Konsultation 08/2026", "OTHER"), "CONSULTATION")

    def test_circular(self):
        self.assertEqual(refine_type("Rundschreiben 05/2026 (BA) – MaRisk", "OTHER"), "CIRCULAR")

    def test_guideline_en(self):
        self.assertEqual(refine_type("EBA publishes final Guidelines on loan origination", "OTHER"), "GUIDELINE")

    def test_default_kept(self):
        self.assertEqual(refine_type("Monatsbericht August", "CIRCULAR"), "CIRCULAR")


class FrameworkClassification(unittest.TestCase):
    """MaRisk (Banken), WpI MaRisk (Wertpapierinstitute) und KAMaRisk (KVGen)
    sind eigenständige Regelwerke und dürfen nicht vermischt werden."""

    def test_brubeg_kurzname_und_bgbl_titel(self):
        """BRUBEG-Dokumente (BMF-Slug, BGBl-Langtitel, Bundesbank-Aufsatz)
        gehören zu CRR III / CRD VI; Fachbeiträge zu einzelnen Regelungs-
        bereichen bleiben beim spezifischeren Rahmenwerk."""
        from regradar.webexport import _classify
        self.assertEqual(_classify("BRUBEG"), "crr3")
        self.assertEqual(_classify(
            "Gesetz zur Umsetzung der Richtlinie (EU) 2024/1619 des Europäischen Parlaments und des Rates "
            "vom 31. Mai 2024 zur Änderung der Richtlinie 2013/36/EU im Hinblick auf Aufsichtsbefugnisse, "
            "Sanktionen, Zweigstellen aus Drittländern sowie Umwelt-, Sozial- und Unternehmensführungsrisiken "
            "und zur Entlastung der Kreditinstitute von Bürokratie"), "crr3")
        self.assertEqual(_classify("Das Bankenrichtlinienumsetzungs- und Bürokratieentlastungsgesetz (BRUBEG)"), "crr3")
        self.assertEqual(_classify("Fit & Proper: Neue Anforderungen an Inhaber von Schlüsselfunktionen nach dem BRUBEG"), "fitproper")
        self.assertEqual(_classify("Institutsvergütungsverordnung 5.0 nach dem BRUBEG"), "instvergv")
        self.assertEqual(_classify("BRUBEG – Drittstaatenzweigstellen: Erlaubnispflicht nach §§ 53c ff. KWG"), "ebatcb")
        # Bundesbank-Themenseite und BaFin-Anzeigehinweise ohne den Kurznamen
        self.assertEqual(_classify("Monatsbericht: Bürokratieentlastung und neue Aufsichtsstandards für Banken umgesetzt – Bankenrichtlinie"), "crr3")
        self.assertEqual(_classify("Anzeigen für Inhaber besonderer Schlüsselfunktionen, MVP-Portal ab dem 4. Quartal 2026"), "fitproper")
        self.assertEqual(_classify("BRUBEG entlastet Pfandbriefbanken: keine halbjährliche Einreichung des Deckungsregisters mehr"), "pfandbg")

    def test_rss_link_exclude_bundesbank(self):
        """Der Bundesbank-Feed „Themen" liefert jede Seite auf Deutsch und
        Englisch; die englische Fassung wird übersprungen."""
        import re
        from regradar.registry import RSS_LINK_EXCLUDE
        pat = RSS_LINK_EXCLUDE["bundesbank"]
        self.assertTrue(re.search(pat, "https://www.bundesbank.de/en/tasks/cash-management/exchanging-dem-for-euro-61692"))
        self.assertTrue(re.search(pat, "https://www.hochschule-bundesbank.de/hochschule-en/university/events/summer-school"))
        self.assertFalse(re.search(pat, "https://www.bundesbank.de/de/aufgaben/themen/monatsbericht-buerokratieentlastung-994802"))
        self.assertFalse(re.search(pat, "https://www.bundesbank.de/resource/blob/1004140/e8e9/2026-07-30-rs-50-data.pdf"))
        self.assertFalse(re.search(pat, "https://publikationen.bundesbank.de/publikationen-de/berichte-studien/monatsberichte/monatsbericht-april-2026-990912"))

    def test_banken_marisk(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Rundschreiben 06/2026 (BA) – Mindestanforderungen an das Risikomanagement – MaRisk"), "marisk")

    def test_wpi_marisk(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Rundschreiben 09/2026 (WA) - WpI MaRisk"), "wpimarisk")

    def test_marisk_fuer_wertpapierinstitute(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Bafin veröffentlicht MaRisk für Kleine und Mittlere Wertpapierinstitute"), "wpimarisk")

    def test_ka_marisk(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Konsultation zur KAMaRisk – Mindestanforderungen an das Risikomanagement von Kapitalverwaltungsgesellschaften"), "aifmd2")

    def test_zag_marisk(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Rundschreiben 07/2024 (BA) – Mindestanforderungen an das Risikomanagement von ZAG-Instituten – ZAG-MaRisk"), "zagmarisk")
        self.assertEqual(_classify("Erstmals MaRisk für Zahlungs- und E-Geld-Institute"), "zagmarisk")

    def test_zag_merkblatt_vor_psd3(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Merkblatt – Hinweise zum Zahlungsdiensteaufsichtsgesetz (ZAG)"), "zag")
        self.assertEqual(_classify("PSD3: Rat legt Verhandlungsposition zur Zahlungsdiensterichtlinie fest"), "psd3")

    def test_zkg_beschwerde_lieferkette(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("BaFin: Anspruch auf ein Basiskonto nach dem Zahlungskontengesetz"), "zkg")
        self.assertEqual(_classify("BaFin aktualisiert Rundschreiben 06/2018 zum Beschwerdemanagement"), "complaints")
        self.assertEqual(_classify("Bundestag berät Änderung des Lieferkettensorgfaltspflichtengesetzes"), "lksg")
        self.assertEqual(_classify("Kommission veröffentlicht Bericht zur Interchange Fee Regulation für Kartenzahlungen"), "interchange")
        self.assertEqual(_classify("EBA final report on IFR own funds requirements for investment firms"), "ifr")

    def test_macomp_und_sanktionen(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("BaFin aktualisiert MaComp-Rundschreiben"), "macomp")
        self.assertEqual(_classify("EU beschließt 19. Sanktionspaket gegen Russland"), "sanctions")

    def test_absfinag_irrd_taxonomie(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Formular für Kreditgeber zum Antrag auf Registrierung nach dem AbsFinAG"), "absfinag")
        self.assertEqual(_classify("Entscheidungsbaum zu Registrierungs- und Meldepflichten nach dem Absatzfinanzierungsaufsichtsgesetz"), "absfinag")
        self.assertEqual(_classify("Consultation on the proposal for Guidelines on criteria for the identification of critical functions - IRRD"), "irrd")
        # Abwicklungsfähigkeit ist seit den Kind-Rahmenwerken eine eigene EBA-Leitlinie.
        self.assertEqual(_classify("EBA consults on resolvability under BRRD"), "ebaresolvability")
        # Seit 03.09.2026 eigenes Rahmenwerk "taxonomy" (vorher unter SFDR).
        self.assertEqual(_classify("Consultation on the review of insurance disclosures under the Taxonomy Disclosures Delegated Act"), "taxonomy")

    def test_neue_rahmenwerke_2026(self):
        """Gap-Analyse 03.09.2026: Spezialregime greifen vor den generischen Mustern."""
        from regradar.webexport import _classify
        cases = [
            ("Retail Investment Strategy: Council endorses final compromise text", "ris"),
            ("Kleinanlegerstrategie: Parlament stimmt über Value for Money ab", "ris"),
            ("Commission publishes Market Integration and Supervision Package", "misp"),
            ("Council agrees position on MISP: ESMA to supervise significant crypto-asset service providers", "misp"),
            ("Delegated act on simplification of the EU Taxonomy published", "taxonomy"),
            ("ESMA statement on ESG rating providers transition period", "esgrating"),
            ("ESMA registers first external reviewers under the European Green Bond Regulation", "greenbond"),
            ("European Parliament backs negotiating mandate on the digital euro", "digieuro"),
            ("BaFin veröffentlicht Neufassung der MaGo für Versicherer", "mago"),
            ("EBA final Guidelines on the management of ESG risks", "ebaesg"),
            ("ECON adopts position on the securitisation framework review", "securitisation"),
            ("Commission publishes guidance on the Cyber Resilience Act reporting obligations", "cra"),
            ("BaFin: Erlaubnisverfahren nach dem Kreditzweitmarktgesetz", "krzwmg"),
            ("ECB announces main milestones for roll-out of Integrated Reporting Framework", "iref"),
            ("ICMA updates SFTR reporting recommendations", "sftr"),
            ("EBA Guidelines on loan origination and monitoring: compliance table", "loanorig"),
            ("EBA and ESMA consult on revised joint Guidelines on the suitability of members of the management body", "fitproper"),
            ("Commission consultation on the Mortgage Credit Directive review", "mcd"),
            ("Pfandbriefgesetz: Änderung der Beleihungswertermittlungsverordnung", "pfandbg"),
            ("Data Act: Commission guidance on cloud switching", "dataact"),
            # Bestehende Zuordnungen bleiben stabil.
            ("EBA reporting framework 4.1 – Taxonomy package published", "itsrep"),
            ("The EBA releases the final technical package for its 4.3 reporting framework", "itsrep"),
            ("The EBA seeks feedback on the 4.4 draft technical package of its reporting and disclosure framework", "itsrep"),
            # Generisches "reporting framework" ohne EBA-Kontext gehört nicht ins Meldewesen.
            ("ESMA consults on reporting framework for clearing activity at recognised third-country CCPs under EMIR", "emir"),
            ("EBA Q&A: validation rule on template C 34.03 of the reporting framework", "itsrep"),
            ("EIOPA publishes second public working draft of the Solvency II 2.10.0 DPM and taxonomy", "solvency"),
            ("ESMA guidelines on MiFID II suitability requirements", "mifid"),
            ("EBA consults on LCR and NSFR treatment under the banking package", "crr3"),
        ]
        for text, expected in cases:
            self.assertEqual(_classify(text), expected, text)

    def test_cssf_quellenregeln(self):
        """CSSF-Dokumente werden ausschließlich den luxemburgischen Rahmenwerken
        zugeordnet; EU-Weiterleitungen (DORA, ESMA) entfallen."""
        from regradar.webexport import _classify
        self.assertEqual(_classify("Circular CSSF 26/910 – ESMA Guidelines on Liquidity Management Tools", source_id="cssf"), "lulmt")
        self.assertEqual(_classify("Circular CSSF 24/856 – Protection of investors in case of NAV calculation error", source_id="cssf"), "cssf24856")
        self.assertEqual(_classify("Circular CSSF 22/806 (as amended) on outsourcing arrangements", source_id="cssf"), "cssf18698")
        self.assertEqual(_classify("FAQ on AML/CFT asset due diligence obligations in accordance with CSSF Regulation No 12-02", source_id="cssf"), "cssfaml")
        self.assertEqual(_classify("Communication to the investment fund industry – Law of 3 March 2026", source_id="cssf"), "luaifm")
        self.assertIsNone(_classify("Application of the Digital Operational Resilience Act (DORA) to third-country branches", source_id="cssf"))
        self.assertIsNone(_classify("Public consultation by ESMA on simplifying EU Taxonomy disclosure framework", source_id="cssf"))
        # Welle 21.11.2026: Berichtswesen, ManCo, Vertrieb, ESG, OGAW-Produkte, Spezialfonds.
        self.assertEqual(_classify("Circular CSSF 25/894 – non-authorised funds", source_id="cssf"), "cssfreport")
        self.assertEqual(_classify("Circular CSSF 22/811 on UCI administrators", source_id="cssf"), "cssfmanco")
        self.assertEqual(_classify("Communication on management notifications with a European passport for IFMs", source_id="cssf"), "cssfdistr")
        self.assertEqual(_classify("CSSF FAQ on Sustainable Finance Disclosure Regulation (SFDR)", source_id="cssf"), "cssfesg")
        self.assertEqual(_classify("Circular CSSF 26/911 stress test scenarios money market funds", source_id="cssf"), "cssfucits")
        self.assertEqual(_classify("FAQ concerning SIFs and SICARs that do not qualify as AIFs", source_id="cssf"), "cssfspecial")
        # AML-Texte, die SIF/SICAR nur nennen, bleiben bei cssfaml.
        self.assertEqual(_classify("FAQ on AML/CFT obligations for SIFs and SICARs", source_id="cssf"), "cssfaml")
        # Banken-Fragebogen und ESG-Ratings-Anbieter sind kein Fondsthema.
        self.assertIsNone(_classify("Self-assessment questionnaire (revised Long Form Report)", source_id="cssf"))
        self.assertIsNone(_classify("Application of the ESG Ratings Regulation and the new disclosure requirements under the SFDR", source_id="cssf"))
        # Ohne Quellenkontext greifen die Lux-Regeln nicht.
        self.assertEqual(_classify("ESMA Guidelines on Liquidity Management Tools of UCITS and open-ended AIFs"), "aifmd2")

    def test_umgangssprachliche_begriffe(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Kommission veröffentlicht Leitlinien zum EU AI Act für Hochrisiko-KI"), "aiact")
        self.assertEqual(_classify("EBA publishes KYC guidance on beneficial owners"), "gwg")
        self.assertEqual(_classify("Bundesbank informiert über neues Sanktionspaket – Sanktionen gegen Russland"), "sanctions")
        self.assertEqual(_classify("ESMA statement on greenwashing risks"), "sfdr")
        self.assertEqual(_classify("EIOPA opinion on ORSA supervision of insurance undertakings"), "solvency")
        self.assertEqual(_classify("EBA consults on LCR and NSFR treatment under the banking package"), "crr3")
        self.assertEqual(_classify("Bafin: Widerrufsrecht bei Verbraucherdarlehen"), "consumer")
        self.assertEqual(_classify("Payment Services Regulation: Rat einigt sich auf PSR-Text"), "psd3")

    def test_midas_digital_finance_zu_mica(self):
        """MIDAS + 'Digital Finance and Innovation' = MiCA-Reporting (Art. 92–96),
        nicht MAR-Transaktionsmeldung. Entspricht ESMA-Library-Metadaten-Muster."""
        from regradar.webexport import _classify
        self.assertEqual(
            _classify("Reporting instructions - MIDAS system "
                      "Reference — Digital Finance and Innovation, Market Abuse"),
            "mica")
        # Reines MIDAS ohne Digital-Finance-Kontext bleibt bei MAR.
        self.assertEqual(_classify("MIDAS system update for market abuse reporting"), "mar")


class ReferenceExtraction(unittest.TestCase):
    def test_eba_reference(self):
        self.assertEqual(extract_reference("Final report EBA/GL/2026/05 published"), "EBA/GL/2026/05")

    def test_bafin_rundschreiben(self):
        self.assertEqual(extract_reference("Rundschreiben 05/2026 (BA)"), "05/2026")

    def test_none(self):
        self.assertIsNone(extract_reference("Allgemeine Meldung ohne Referenz"))


class DateParsing(unittest.TestCase):
    def test_rfc822(self):
        self.assertEqual(_parse_date("Mon, 24 Aug 2026 10:00:00 +0200"), "2026-08-24")

    def test_german(self):
        self.assertEqual(_parse_date("24.08.2026"), "2026-08-24")

    def test_rii_german_to_iso(self):
        self.assertEqual(_to_iso("19.08.2026"), "2026-08-19")

    def test_desc_date_fallback_esma(self):
        # ESMA-Feed hat kein pubDate; Datum steckt im <time>-Tag der Description.
        from regradar.adapters.rss import DESC_DATE_RE
        desc = ('<span class="field--name-created"><time datetime="2026-08-14T10:54:44+02:00" '
                'class="datetime">14 August 2026</time></span>')
        m = DESC_DATE_RE.search(desc)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), "2026-08-14")

    def test_amla_english_date(self):
        m = DATE_RE.search("Published on 3 July 2026 by AMLA")
        self.assertIsNotNone(m)
        self.assertEqual(_iso(m.group(1), m.group(2), m.group(3)), "2026-07-03")


class HtmlHandling(unittest.TestCase):
    def test_strip_html_removes_nav_and_tags(self):
        html = "<nav>Menu</nav><p>Artikel&nbsp;1 &amp; 2</p><script>x()</script>"
        text = strip_html(html)
        self.assertNotIn("Menu", text)
        self.assertNotIn("x()", text)
        self.assertIn("Artikel 1 & 2", text)

    def test_links_from_html(self):
        frag = '&lt;a href="https://x.eu/doc"&gt;&lt;b&gt;Final  Report&lt;/b&gt;&lt;/a&gt;'
        pairs = _links_from_html(frag)
        self.assertEqual(pairs, [("https://x.eu/doc", "Final Report")])


class NormalizedHashing(unittest.TestCase):
    def _doc(self, **kw):
        base = dict(source_id="s", external_id="e", title="T", document_type="LAW",
                    authority="A", jurisdiction="DE", canonical_url="u")
        base.update(kw)
        return CanonicalDocument(**base)

    def test_same_content_same_hash(self):
        self.assertEqual(_normalized_hash(self._doc(full_text="abc")),
                         _normalized_hash(self._doc(full_text="abc")))

    def test_changed_text_changes_hash(self):
        self.assertNotEqual(_normalized_hash(self._doc(full_text="abc")),
                            _normalized_hash(self._doc(full_text="abd")))

    def test_irrelevant_field_ignored(self):
        a = self._doc(full_text="abc")
        b = self._doc(full_text="abc")
        b.canonical_url = "https://andere-url.example"     # nicht Teil der fachlichen Basis
        self.assertEqual(_normalized_hash(a), _normalized_hash(b))


class Rss10Rdf(unittest.TestCase):
    """BIS liefert RSS 1.0/RDF: Items im RSS-1.0-Namespace, Datum in dc:date."""
    FEED = (
        '<rdf:RDF xmlns="http://purl.org/rss/1.0/" '
        'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        '<item rdf:about="https://www.bis.org/bcbs/publ/d611.htm">'
        '<title>ICT risk management</title>'
        '<link>https://www.bis.org/bcbs/publ/d611.htm</link>'
        '<dc:date>2026-06-02T08:00:00Z</dc:date></item></rdf:RDF>')

    def test_namespaced_items_found(self):
        import xml.etree.ElementTree as ET
        from regradar.adapters.rss import _childtext, _iter_items
        items = list(_iter_items(ET.fromstring(self.FEED)))
        self.assertEqual(len(items), 1)
        self.assertEqual(_childtext(items[0], "title"), "ICT risk management")
        self.assertEqual(_parse_date(_childtext(items[0], "date")), "2026-06-02")


class EbaQnaParsing(unittest.TestCase):
    def test_published_status_and_date(self):
        from regradar.adapters.ebaqna import PUBLISHED_RE
        m = PUBLISHED_RE.search('<b>Published as Rejected Q&amp;A: </b> 05/08/2026')
        self.assertEqual(m.group(1).strip(), "Rejected Q&amp;A")
        self.assertEqual((m.group(4), m.group(3), m.group(2)), ("2026", "08", "05"))


class IoscoParsing(unittest.TestCase):
    ITEM = ('<li> <strong>FR/05/2026 World Investor Week 2025</strong>, Report of IOSCO '
            'Committee <br /> <span style="color: 0D314B;"> 09 Jul 2026 </span> - '
            '<a href="/library/pubdocs/pdf/IOSCOPD827.pdf" target="_blank">View Report</a> </li>')

    def test_item_regex(self):
        from regradar.adapters.iosco import ITEM_RE, REF_RE
        m = ITEM_RE.search(self.ITEM)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(7), "IOSCOPD827")
        self.assertEqual((m.group(3), m.group(4), m.group(5)), ("09", "Jul", "2026"))
        self.assertEqual(REF_RE.match("FR/05/2026 World Investor Week").group(1), "FR/05/2026")

    MEDIA = ('<li>\n        <strong><a href="/news/pdf/IOSCONEWS800.pdf" target="_blank" class="text-reset">'
             'IOSCO publishes Report on Supervisory Technology (SupTech)</a></strong>\n'
             '        <br />\n        18 Jun 2026 \n'
             '            - <a href="/news/pdf/IOSCONEWS800.pdf" target="_blank">View Release</a>\n'
             '        \n    </li>')

    def test_media_release_regex(self):
        from regradar.adapters.iosco import MEDIA_RE
        m = MEDIA_RE.search(self.MEDIA)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(2), "IOSCONEWS800")
        self.assertEqual((m.group(4), m.group(5), m.group(6)), ("18", "Jun", "2026"))


class BisParsing(unittest.TestCase):
    """BIS-Publikationslisten (Drupal-Karten, seit 09/2026; alte RSS-Feeds 404)."""

    CARD = (
        '<div class="card-wrapper">\n'
        '  <a href="/publications/202610-standards-amendments-g-sib-framework-address-window-dressing"'
        ' class="card-link">\n<div class="card"><div class="card-body"><div class="card-header">\n'
        '<span\n class="badge d-inline-flex bg-secondary basic-secondary"\n>\n Publication\n </span>\n'
        '<span\n class="badge d-inline-flex bg-secondary basic-secondary"\n>\n Standards\n </span>\n'
        '<span class="card-date fs-sm">16 Oct 2026</span></div>\n'
        '<h5 class="card-heading">Amendments to G-SIB framework to address window dressing</h5>\n'
        '<div class="card-description">The Basel Committee has finalised amendments &amp; more.</div>\n'
        '<div class="card-topic"><span class="badge basic-secondary"> Macroprudential </span></div>\n'
        '</div></div></a></div>')

    def test_card_is_parsed(self):
        from regradar.adapters.bis import parse_cards
        cards = parse_cards(self.CARD)
        self.assertEqual(len(cards), 1)
        c = cards[0]
        self.assertEqual(c["slug"], "202610-standards-amendments-g-sib-framework-address-window-dressing")
        self.assertEqual(c["series"], "Standards")
        self.assertEqual(c["date"], "2026-10-16")
        self.assertEqual(c["title"], "Amendments to G-SIB framework to address window dressing")
        self.assertEqual(c["teaser"], "The Basel Committee has finalised amendments & more.")
        self.assertEqual(c["badges"][2:], ["Macroprudential"])

    def test_detail_page_marks_consultation(self):
        # QA-Prüfung 09.11.2026: neue Konsultationen haben auf der Liste noch
        # kein Serien-Badge; Status und Frist stehen auf der Detailseite.
        from regradar.adapters.bis import parse_detail
        page = ('<dt>Status</dt><dd>Consultative</dd><p>The Committee welcomes comments '
                'on the proposed changes set out in the consultative document by '
                'Monday 21 December 2026.</p>')
        self.assertEqual(parse_detail(page), {"consultative": True, "deadline": "2026-12-21"})
        page2 = 'Status Consultative … welcomes comments … by 9 February 2027.'
        self.assertEqual(parse_detail(page2)["deadline"], "2027-02-09")
        final = ('Previous consultation Consultative 26 Feb 2026 … Status : Closed '
                 'This version Type Publication Status Current')
        self.assertEqual(parse_detail(final), {"consultative": False, "deadline": None})

    def test_card_without_date_is_skipped(self):
        from regradar.adapters.bis import parse_cards
        self.assertEqual(parse_cards(self.CARD.replace("16 Oct 2026", "n/a")), [])

    def test_layout_change_raises(self):
        from unittest import mock
        from regradar.adapters import bis
        from regradar import http

        class R:
            status = 200
            def text(self):
                return "<html><body>umgebaut</body></html>"

        src = {"source_id": "bis", "authority": "BCBS", "jurisdiction": "INT",
               "discovery_url": "https://www.bis.org/committees/bcbs/publications"}
        with mock.patch.object(http, "get", return_value=(R(), None)):
            with self.assertRaises(RuntimeError):
                bis.BisAdapter(src).discover()

    def test_discover_maps_types_and_skips_working_papers(self):
        from unittest import mock
        from regradar.adapters import bis
        from regradar import http

        def card(slug, series, date, title):
            return self.CARD.replace(
                "202610-standards-amendments-g-sib-framework-address-window-dressing", slug
            ).replace("Standards\n </span>", series + "\n </span>").replace(
                "16 Oct 2026", date).replace(
                "Amendments to G-SIB framework to address window dressing", title)

        page = "".join([
            card("a", "Consultative", "10 Oct 2026", "Consultation A"),
            card("b", "BCBS Working Papers", "09 Oct 2026", "Working paper B"),
            card("c", "Implementation reports", "01 Jan 2026", "Report C"),
        ])

        class R:
            status = 200
            def text(self):
                return page

        src = {"source_id": "bis", "authority": "BCBS", "jurisdiction": "INT",
               "discovery_url": "https://www.bis.org/committees/bcbs/publications"}
        with mock.patch.object(http, "get", return_value=(R(), None)):
            docs = bis.BisAdapter(src).discover(since="2026-06-01")
        self.assertEqual([d.external_id for d in docs], ["a"])
        self.assertEqual(docs[0].document_type, "CONSULTATION")
        self.assertEqual(docs[0].document_url, "https://www.bis.org/publications/a.pdf")
        self.assertEqual(docs[0].publication_date, "2026-10-10")


class BisClassification(unittest.TestCase):
    """BIS-Dokumente landen im Rahmenwerk bcbs; Auslandsbewertungen entfallen."""

    def _cls(self, title, source_id="bis"):
        from regradar.webexport import _classify
        return _classify(title.lower(), source_id=source_id, title=title)

    def test_basel_documents_go_to_bcbs(self):
        for sid in ("bis", "bis_cpmi", "bis_fsi", "bis_press"):
            self.assertEqual(self._cls("Principles for the sound management of third-party risk", sid), "bcbs")

    def test_foreign_rcap_assessments_are_dropped(self):
        self.assertIsNone(self._cls(
            "Regulatory Consistency Assessment Programme (RCAP): Assessment of Basel Committee's "
            "leverage ratio framework - Canada"))
        self.assertIsNone(self._cls(
            "Basel Committee finds Australia, Japan, Korea, Switzerland compliant, and Canada, "
            "United Kingdom largely compliant", "bis_press"))

    def test_eu_rcap_assessment_is_kept(self):
        self.assertEqual(self._cls(
            "RCAP: Assessment of Basel Committee's large exposures framework - European Union"), "bcbs")

    def test_monitoring_report_is_dropped(self):
        self.assertIsNone(self._cls("Basel III monitoring report"))

    def test_bcbs239_from_other_sources_maps_to_bcbs(self):
        self.assertEqual(self._cls("ECB guide on effective risk data aggregation and risk reporting", "ecb"), "bcbs")
        self.assertEqual(self._cls("BCBS 239: Umsetzungsstand", "bafin"), "bcbs")

    def test_plain_basel_mention_stays_with_crr3(self):
        self.assertEqual(self._cls("Kommission verschiebt FRTB gegenüber Basel III", "ecfin"), "crr3")

    def test_press_feed_filter(self):
        import re
        from regradar.registry import RSS_LINK_EXCLUDE
        rx = RSS_LINK_EXCLUDE["bis_press"]
        base = "https://www.bis.org/media-releases/"
        self.assertFalse(re.search(rx, base + "20261016-basel-committee-finalises-measures-address-window-dressing"))
        self.assertTrue(re.search(rx, base + "20260628-global-economic-pressure-points-call-policy-discipline-bis"))


class Big4MatchWindow(unittest.TestCase):
    def test_window(self):
        from regradar.big4 import _within_window
        self.assertTrue(_within_window("2026-07-20", "2026-07-28"))
        self.assertTrue(_within_window("2026-08-10", "2026-07-28"))   # +13 Tage
        self.assertFalse(_within_window("2026-08-12", "2026-07-28"))  # +15 Tage
        self.assertFalse(_within_window("2024-07-12", "2026-07-28"))  # 2 Jahre
        self.assertFalse(_within_window(None, "2026-07-28"))          # ohne Artikeldatum
        self.assertTrue(_within_window(None, None))                   # ohne Meldungsdatum
        self.assertFalse(_within_window("kaputt", "2026-07-28"))


class DsNewsParsing(unittest.TestCase):
    BLOCK = ('<article class="ecl-content-item"><div>'
             '<ul class="ecl-content-block__primary-meta-container">'
             '<li class="ecl-content-block__primary-meta-item">Press release</li>'
             '<li class="ecl-content-block__primary-meta-item">31 July 2026</li></ul>'
             '<div class="ecl-content-block__title"><a\n'
             '  href="/en/news/commission-starts-enforcing-ai-act-rules" class="ecl-link"\n'
             '   data-ecl-title-link\n'
             '><span>Commission starts enforcing AI Act rules</span></a></div></div></article>')

    def test_block_regexes(self):
        from regradar.adapters.dsnews import DATE_RE, META_ITEM_RE, META_RE, TITLE_RE
        tm = TITLE_RE.search(self.BLOCK)
        self.assertEqual(tm.group(1), "/en/news/commission-starts-enforcing-ai-act-rules")
        self.assertEqual(tm.group(2), "Commission starts enforcing AI Act rules")
        items = META_ITEM_RE.findall(META_RE.search(self.BLOCK).group(1))
        self.assertEqual(items, ["Press release", "31 July 2026"])
        dm = DATE_RE.search(items[1])
        self.assertEqual((dm.group(1), dm.group(2), dm.group(3)), ("31", "July", "2026"))


class PraxisSummary(unittest.TestCase):
    """Satz-Kürzung für Praxis-Kurztexte: Punkte in Zahlen (Tausenderpunkt)
    sind keine Satzgrenzen — Regression für den Wise-Europe-Fall, bei dem
    aus '… 16.000 Euro festgesetzt' nur '000 Euro festgesetzt' übrig blieb."""

    LONG_TAIL = (" Noch ein weiterer Satz, der deutlich über das Limit"
                 " hinausführt und deshalb bei der Kürzung wegfallen muss,"
                 " damit der Grenzfall überhaupt eintritt und die Kürzung"
                 " auf ganze Sätze sichtbar wird und wirklich greift.")

    def test_thousands_separator_not_a_sentence_end(self):
        from regradar.webexport import _praxis_summary
        text = ("Die Finanzaufsicht Bafin hat Bußgelder in Höhe von insgesamt "
                "16.000 Euro festgesetzt. Grund dafür sind unterlassene "
                "Meldungen an den Bafin-Kontenvergleich." + self.LONG_TAIL * 3)
        out = _praxis_summary(text, limit=200)
        self.assertTrue(out.startswith("Die Finanzaufsicht"))
        self.assertIn("16.000 Euro", out)
        self.assertTrue(out.endswith("Bafin-Kontenvergleich."))

    def test_short_text_unchanged(self):
        from regradar.webexport import _praxis_summary
        self.assertEqual(_praxis_summary("Kurzer Text.", limit=200),
                         "Kurzer Text.")

    def test_suspicious_start_heuristic(self):
        from regradar.qacheck import _suspicious_start
        self.assertTrue(_suspicious_start("000 Euro festgesetzt."))
        self.assertTrue(_suspicious_start("und weitere Verstöße."))
        self.assertFalse(_suspicious_start("Die BaFin hat ein Bußgeld "
                                           "festgesetzt."))
        self.assertFalse(_suspicious_start("„Zitat“ am Anfang."))

    def test_metadata_only_text_dropped(self):
        from regradar.webexport import _praxis_summary
        self.assertEqual(_praxis_summary("Speech — CCP, Speeches"), "")

    def test_repair_must_be_verbatim(self):
        from unittest import mock
        from regradar import qacheck
        raw = "Navigation Die Bafin hat ein Bußgeld von 16.000 Euro festgesetzt. Mehr"
        with mock.patch.object(qacheck, "_chat", return_value=(
                "Die Bundesnetzagentur hat heute Ergebnisse veröffentlicht.")):
            self.assertIsNone(qacheck._repair("m", "k", raw))
        with mock.patch.object(qacheck, "_chat", return_value=(
                "Die Bafin hat ein Bußgeld von 16.000 Euro festgesetzt.")):
            self.assertEqual(qacheck._repair("m", "k", raw),
                             "Die Bafin hat ein Bußgeld von 16.000 Euro festgesetzt.")


class CliRunDisabledSource(unittest.TestCase):
    """Eine deaktivierte Quelle (enabled=0) liefert aus run_source nur
    {"status": "DISABLED"} – cmd_run darf daran nicht scheitern (KeyError
    'discovered' hat vom 02.–05.09.2026 jeden Stundenlauf abgebrochen)."""

    def test_disabled_source_does_not_crash(self):
        import io
        import contextlib
        from unittest import mock
        from regradar import cli

        def fake_run_source(conn, sid, since=None, fetch_content=True, force=False):
            if sid == "bis":
                return {"source_id": sid, "status": "DISABLED"}
            return {"source_id": sid, "discovered": 3, "fetched": 1, "new": 1,
                    "changed": 0, "http_errors": 0, "parse_errors": 0,
                    "status": "OK", "error": None}

        out = io.StringIO()
        with mock.patch.object(cli, "run_source", fake_run_source), \
                mock.patch.object(cli, "SOURCES", [{"source_id": "bis"}, {"source_id": "fsb"}]), \
                contextlib.redirect_stdout(out):
            cli.cmd_run(None, "all", fetch=True)
        text = out.getvalue()
        self.assertIn("übersprungen (Quelle deaktiviert)", text)
        self.assertIn("fsb", text)
        self.assertIn("DISABLED", text)


class ScopeGuards(unittest.TestCase):
    """Leitplanken beim Export der Anforderungsanalysen (Befunde 11.11.2026)."""

    FWS = {"marisk": {"jur": "DE"}, "gwg": {"jur": "DE"}, "lksg": {"jur": "EU+DE"}, "mar": {"jur": "EU"},
           "ecspr": {"jur": "EU"}, "greenbond": {"jur": "EU"}, "sanctions": {"jur": "EU"}, "macomp": {"jur": "DE"}}
    ARTS = {"ki_crr", "ki", "wpi", "fdi", "versicherer_leben", "versicherer_schaden", "finanzholding"}

    def _run(self, fw, groups, src=""):
        from regradar.scope import apply_guards
        s = {"art": "pflicht", "adressaten": [{"alle": list(g)} for g in groups], "fragen": []}
        out = apply_guards(s, fw, self.FWS, self.ARTS, src)
        return out, {tuple(g["alle"]) for g in out["adressaten"]}

    def test_cssfdistr_ohne_vertriebserlaubnis(self):
        self.FWS["cssfdistr"] = {"jur": "LU", "parent": "cbdf"}
        _, ids = self._run("cssfdistr", [["kvg_ogaw", "sitz_lu", "lic_fonds_vertrieb"]])
        self.assertEqual(ids, {("kvg_ogaw", "sitz_lu")})

    def test_uk_recht_bekommt_taetig_uk(self):
        self.FWS["ukmar"] = {"jur": "UK"}
        _, ids = self._run("ukmar", [["ki_crr", "sitz_de"], ["wpi"], ["wpi", "sitz_uk"]])
        self.assertEqual(ids, {("ki_crr", "taetig_uk"), ("wpi", "taetig_uk")})

    def test_anbieterrecht_keine_institute(self):
        self.FWS["doraoversight"] = {"jur": "EU", "parent": "dora"}
        out, ids = self._run("doraoversight", [["ki_crr"], ["wpi"]])
        self.assertEqual((out["art"], ids), ("keine_institute", set()))

    def test_aiact_nur_mit_ki_systeme(self):
        self.FWS["aiact"] = {"jur": "EU"}
        _, ids = self._run("aiact", [["ki_crr"], ["wpi", "ki_systeme"]])
        self.assertEqual(ids, {("ki_crr", "ki_systeme"), ("wpi", "ki_systeme")})

    def test_priips_ohne_bausparkassen(self):
        self.FWS["priips"] = {"jur": "EU"}
        out, _ = self._run("priips", [["ki_crr", "privatkunden"]])
        self.assertIn({"alle": ["bausparkasse"]}, out["ausschluesse"])

    def test_marisk_ohne_wertpapierinstitute(self):
        _, ids = self._run("marisk", [["ki_crr", "sitz_de"], ["wpi", "sitz_de"]])
        self.assertEqual(ids, {("ki_crr", "sitz_de")})

    def test_gwg_nur_lebensversicherer(self):
        _, ids = self._run("gwg", [["versicherer_leben", "taetig_de"], ["versicherer_schaden", "taetig_de"],
                                   ["versicherungsvertrieb", "taetig_de"], ["ki_crr", "taetig_de"]])
        self.assertEqual(ids, {("versicherer_leben", "taetig_de"), ("ki_crr", "taetig_de")})

    def test_lksg_braucht_beschaeftigtenschwelle(self):
        out, ids = self._run("lksg", [["ki_crr", "sitz_de"]])
        self.assertEqual(ids, {("ki_crr", "sitz_de", "beschaeftigte_ab_1000")})
        self.assertEqual(out["fragen"][0]["merkmal"], "beschaeftigte_ab_1000")

    def test_emittenten_unabhaengig_von_der_institutsart(self):
        _, ids = self._run("mar", [["ki_crr", "kapitalmarktorientiert"], ["wpi", "lic_eigenhandel"]])
        self.assertIn(("kapitalmarktorientiert",), ids)

    def test_schwarmfinanzierung_nur_mit_zulassung(self):
        _, ids = self._run("ecspr", [["lic_kredit", "sitz_de"], ["lic_anlagevermittlung", "sitz_de"]])
        self.assertEqual(ids, {("ecsp",)})

    def test_freiwilliger_standard_ist_keine_pflicht(self):
        out, ids = self._run("greenbond", [["lic_emission", "sitz_de"]])
        self.assertEqual(out["art"], "keine_institute")
        self.assertEqual(ids, set())

    def test_eu_quelle_ohne_deutschland_bezug(self):
        _, ids = self._run("sanctions", [["ki_crr", "taetig_de"], ["ki_crr"], ["taetig_de"]], src="eur-lex.europa.eu")
        self.assertEqual(ids, {("ki_crr",), ("taetig_de",)})
        _, national = self._run("sanctions", [["ki_crr", "taetig_de"]], src="bafin.de")
        self.assertEqual(national, {("ki_crr", "taetig_de")})

    def test_deutsches_recht_braucht_deutschland_bezug(self):
        _, ids = self._run("macomp", [["wpi"], ["ki_crr", "sitz_de"]])
        self.assertEqual(ids, {("wpi", "taetig_de"), ("ki_crr", "sitz_de")})


class DoraKwgExtension(unittest.TestCase):
    """DORA gilt über § 1a Abs. 2a KWG entsprechend auch für KWG-Institute außerhalb von Art. 2."""

    def _scope(self, normen, groups, art="pflicht"):
        return {"art": art, "normen": normen, "adressaten": [{"alle": g} for g in groups]}

    def test_dora_spiegelt_fdi_und_crr(self):
        from regradar.scope import extend_dora_kwg
        s = extend_dora_kwg(self._scope(["VO (EU) 2022/2554 (DORA)"], [["ki_crr", "taetig_de"], ["fdi", "taetig_de"]]))
        ids = {tuple(g["alle"]) for g in s["adressaten"]}
        self.assertIn(("leasing_factoring", "taetig_de"), ids)
        self.assertIn(("ki", "taetig_de"), ids)

    def test_idempotent(self):
        from regradar.scope import extend_dora_kwg
        s = extend_dora_kwg(self._scope(["DORA"], [["fdi"]]))
        n = len(s["adressaten"])
        self.assertEqual(len(extend_dora_kwg(s)["adressaten"]), n)

    def test_luxemburg_und_keine_institute_bleiben(self):
        from regradar.scope import extend_dora_kwg
        lu = extend_dora_kwg(self._scope(["DORA"], [["sitz_lu", "fdi"]]))
        self.assertEqual(len(lu["adressaten"]), 1)
        k = extend_dora_kwg(self._scope(["DORA"], [], art="keine_institute"))
        self.assertEqual(k["adressaten"], [])

    def test_nis2_bekommt_zeitvermerk(self):
        from regradar.scope import extend_dora_kwg
        s = extend_dora_kwg(self._scope(["RL (EU) 2022/2555 (NIS-2)"], [["sitz_de", "leasing_factoring"]]))
        self.assertIn("01.01.2027", s["adressaten"][0]["hinweis"])



class LinkCheck(unittest.TestCase):
    def test_dead_unknown_and_ok(self):
        from linkcheck import classify
        u = "https://x.de/a/b"
        self.assertEqual(classify(404, u, u, "")[0], "dead")
        self.assertEqual(classify(200, u, "https://x.de/", "Start")[0], "dead")
        self.assertEqual(classify(200, u, u, "Seite nicht gefunden")[0], "dead")
        for code in (0, 202, 403, 429, 503):
            self.assertEqual(classify(code, u, u, "")[0], "unknown", code)
        self.assertEqual(classify(200, u, "https://x.de/login?next=a", "")[0], "unknown")
        self.assertEqual(classify(200, u, u, "Rundschreiben 4040")[0], "ok")

    def test_many_links_redirected_to_one_page(self):
        from linkcheck import shared_targets
        blog = "https://kpmg.com/de/de/themen/ueber-den-kpmg-blog.html"
        state = {"https://k.de/%d" % i: {"res": "ok", "final": blog} for i in range(3)}
        state["https://x.de/a"] = {"res": "ok", "final": "https://x.de/a/"}
        self.assertEqual(sorted(shared_targets(state)), ["https://k.de/0", "https://k.de/1", "https://k.de/2"])

    def test_portion_respects_month_and_host_limit(self):
        import datetime as dt
        from linkcheck import pick, PER_HOST
        now = dt.datetime(2026, 11, 29)
        urls = {"https://a.de/%02d" % i for i in range(20)} | {"https://b.de/1"}
        got = pick(urls, {"https://b.de/1": {"at": "2026-11-20T00:00:00"}}, now, False)
        self.assertEqual(len(got), PER_HOST)
        self.assertNotIn("https://b.de/1", got)


class NoticeDatesAndValidity(unittest.TestCase):
    def test_fedlex_changes_show_old_and_new_text(self):
        from richpages import fedlex_changes, fedlex_lines
        old = fedlex_lines("<p>Art. 1 Zweck</p><p>Frist<sup>1</sup> 30 Tage</p>")
        new = fedlex_lines('<p>Art. 1 Zweck</p><p>Frist<sup>7</sup> 60 Tage</p><div class="footnotes">AS 2026</div>')
        self.assertEqual(fedlex_changes(old, new), "Stelle: Art. 1 Zweck\nvorher: Frist 30 Tage\nnachher: Frist 60 Tage")

    def test_future_source_date_becomes_notice_date(self):
        from regradar.webexport import notice_date
        self.assertEqual(notice_date("2027-09-26", "2026-11-28T00:00:00Z"), "2026-11-28")
        self.assertEqual(notice_date("2026-06-18", "2026-11-28T00:00:00Z"), "2026-06-18")
        self.assertEqual(notice_date(None, "2026-11-28T00:00:00Z"), "2026-11-28")

    def test_fedlex_names_are_official(self):
        from regradar.adapters.ch import FEDLEX_ACTS, FEDLEX_NAMES, fedlex_display
        self.assertFalse({n for _, n in FEDLEX_ACTS.values()} - set(FEDLEX_NAMES))
        d = fedlex_display("FINMAG (SR 956.1): neue Fassung gilt ab 1.1.2027")
        self.assertIn("Finanzmarktaufsichtsgesetz", d["ti"]["de"])
        self.assertEqual(d["eff"], "01.01.2027")

    def test_expired_swiss_items(self):
        from regradar.webexport import ch_expired
        today = "2026-11-29"
        self.assertTrue(ch_expired("COVID-19: Erleichterungen", "2020-10-02", today))
        self.assertTrue(ch_expired("Vernehmlassung zur Praxismitteilung", "2024-11-28", today))
        self.assertFalse(ch_expired("Anhörung Rundschreiben", "2026-11-04", today))
        self.assertFalse(ch_expired("Weisung W 02/2013", "2013-04-23", today))

    def test_content_pairs_include_curated_across_urls(self):
        from regradar.samepub import content_pairs
        new = {"d": "10.11.2026", "url": "de.pdf", "ti": {"de": "Aufsichtsmitteilung 06/2026 zum Rundschreiben"}, "s": {"de": ""}}
        cur = {"d": "10.11.2026", "url": "en.pdf", "ti": "FINMA erläutert Rundschreiben 2011/1", "s": ""}
        self.assertEqual(len(content_pairs({"chgwg": [new]}, {"chgwg": [cur]}, {"de.pdf"})), 1)
        self.assertEqual(content_pairs({"chgwg": [new]}, {"chgwg": [cur]}, set()), [])


class RepublicationAndXbrl(unittest.TestCase):
    def test_cssf_republication_drops_in_favour_of_original(self):
        from regradar.webexport import republications
        def row(i, src, title, day):
            return ({"document_id": i, "source_id": src, "title": title, "publication_date": day,
                     "first_seen_at": "2026-11-28T00:00:00Z"}, "x", "")
        t = ("Draft Guidelines on outsourcing, reliance on customer due diligence performed by "
             "another obliged entity and other third-party arrangements")
        sel = [row(1, "amla", "Consultation on the " + t, "2026-11-26"),
               row(2, "cssf", "Public consultation " + t, "2026-11-27"),
               row(3, "cssf", "Circular on the annual AML questionnaire", "2026-11-27")]
        self.assertEqual(republications(sel), {2})
        self.assertEqual(republications(sel[1:]), set())

    def test_xbrl_reporting_taxonomy_is_not_eu_taxonomy(self):
        from regradar.webexport import _classify
        t = "Bafin_VA_NB_XBRL-Taxonomie_1.2.0.zip"
        # Seit 29.11.2026 eigenes Rahmenwerk: nationales Berichtswesen, nicht Solvency II.
        self.assertEqual(_classify(t, title=t, source_id="bafin"), "vubericht")

    def test_show_all_fallback_drops_warning_titles(self):
        from regradar.webexport import _classify
        t = "wertixmarkets(.)com: Bafin warnt vor Website"
        self.assertIsNone(_classify(t, forced="sonstige", source_id="bafin", title=t))



class MappingReview20261130(unittest.TestCase):
    """QS 30.11.2026: Zuordnung neuer Rahmenwerke."""

    def check(self, cases):
        from regradar.webexport import _classify
        for title, source, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(_classify(title, title=title, source_id=source), expected)

    def test_ucits_and_cbdf_have_rules(self):
        self.check([
            ("ESMA consults on UCITS eligible assets directive review", "esma", "ucits"),
            ("ESMA guidelines on marketing communications under the Regulation on cross-border distribution of funds", "esma", "cbdf"),
            ("ESMA final report on liquidity management tools of UCITS and open-ended AIFs", "esma", "aifmd2"),
            ("Directive (EU) 2024/927 amending Directives 2011/61/EU and 2009/65/EC", "esma", "aifmd2"),
        ])

    def test_luxembourg_omnibus_laws_follow_main_purpose(self):
        self.check([
            ("Loi du 13 juillet 2007 relative aux marchés d’instruments financiers et portant modification de la loi "
             "relative à la lutte contre le blanchiment", "legilux", None),
            ("Loi du 17 décembre 2010 concernant les organismes de placement collectif et modifiant la loi relative aux "
             "fonds d’investissement spécialisés", "legilux", "luaifm"),
            ("Loi du 26 mars 2012 portant modification de la loi du 13 février 2007 relative aux fonds d’investissement "
             "spécialisés", "legilux", "cssfspecial"),
            ("Règlement grand-ducal relatif à la taxe d’abonnement des fonds d’investissement spécialisés", "legilux", None),
        ])

    def test_cssf_aml_before_fund_manager_rule(self):
        self.check([
            ("FAQ regarding the AML/CFT Market Entry Form (Funds and IFMs)", "cssf", "cssfaml"),
            ("Circular CSSF 22/805 Revised EBA Guidelines on outsourcing arrangements", "cssf", "cssf18698"),
        ])

    def test_cssf_amla_crypto_report_not_luxembourg(self):
        self.check([
            ("AMLA Crypto Report: Assessing ML/TF risks in the EU crypto-assets sector", "cssf", None),
            ("FAQ regarding the AML/CFT Market Entry Form (Funds and IFMs)", "cssf", "cssfaml"),
        ])

    def test_switzerland(self):
        self.check([
            ("FINMA-Aufsichtsmitteilung 05/2020: Meldepflicht von Cyber-Attacken gemäss Art. 29 Abs. 2 FINMAG", "finma_docs", "chict"),
            ('2020/01 FINMA-Rundschreiben "Rechnungslegung – Banken"', "finma_docs", "chbankrs"),
            ('2017/02 FINMA-Rundschreiben "Corporate Governance – Versicherer"', "finma_docs", "chvag"),
            ("OAK BV Weisung W 04/2013: Prüfung und Berichterstattung der Revisionsstelle", "oak_bv", None),
        ])

    def test_bafin_digest_and_warning_pages(self):
        from regradar.webexport import SHOW_ALL_TEXT_NOISE, _classify
        self.assertIsNone(_classify("Kompakt Oktober 2026", forced="sonstige", source_id="bafin"))
        self.assertIsNone(_classify(
            "x", forced="sonstige", source_id="bafin",
            url="https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Verbrauchermitteilung/unerlaubte/2026/m.html"))
        self.assertTrue(SHOW_ALL_TEXT_NOISE.search("sagt der Bafin-Präsident in seiner Rede beim Bankentag"))

    def test_consultation_and_circular_numbers_stay_apart(self):
        from regradar.webexport import _circular_keys
        self.assertEqual(_circular_keys("Konsultation 11/2026 - Rundschreiben 11/2026"),
                         {("konsultation", "11/2026"), ("rundschreiben", "11/2026")})

    def test_one_consultation_number_can_cover_several_drafts(self):
        from regradar.webexport import _circular_duplicates
        seen = "2026-10-31T00:00:00Z"
        five = [(1, "2021-12-03", i, seen) for i in range(5)]
        self.assertEqual(_circular_duplicates({("konsultation", "21/2021"): five}), set())
        pair = [(0, "2026-11-18", "meldung", seen), (2, "2026-11-18", "download", seen)]
        self.assertEqual(_circular_duplicates({("konsultation", "12/2026"): pair}), {"download"})

    def test_overrides_point_to_known_frameworks(self):
        import re
        from regradar import webexport as w
        with open(os.path.join(os.path.dirname(w.WEB_LIVE_PATH), "data.ts"), encoding="utf-8") as f:
            ids = set(re.findall(r'id:\s*"([a-z0-9_]+)",\s*jur', f.read())) | {"sonstige", "desonstige", "atsonstige"}
        overrides = w.load_overrides()
        self.assertTrue(overrides)
        self.assertEqual({v for v in overrides.values() if v} - ids, set())


class Courts(unittest.TestCase):
    def test_rii_date_is_parsed(self):
        from regradar.adapters.rii import _to_iso
        self.assertEqual(_to_iso("20261108"), "2026-11-08")

    def test_cjeu_titles_and_case_numbers(self):
        from regradar.adapters.cjeu import documents
        b = lambda lang, t: {"celex": {"value": "62025CJ0325"}, "date": {"value": "2026-11-26"},
                             "lang": {"value": lang}, "title": {"value": t}}
        d = documents([b("ENG", "Judgment.#A v B.#x"),
                       b("DEU", "Urteil vom 26. November 2026.#A gegen B.#Vorlage – Verbraucherkredit#Rechtssache C-325/25.")])
        self.assertEqual(len(d), 1)
        self.assertEqual(d[0].title, "EuGH, C-325/25: A gegen B.")
        self.assertIn("Verbraucherkredit", d[0].extra["summary"])
        self.assertIn("/DE/TXT/", d[0].detail_url)

    def test_court_answer_unknown_framework_and_rii_url(self):
        from regradar.courts import parse, web_url
        got = parse('{"1":{"relevant":true,"framework":"erfunden","title":"T"},"2":{"relevant":"ja"}}', [1, 2], {"psd3": "x"})
        self.assertEqual(got, {1: {"relevant": True, "framework": "sonstige", "title": "T"}})
        self.assertIn("docid=JURE1&", web_url("https://www.rechtsprechung-im-internet.de/jportal/docs/bsjrs/jb-JURE1.zip"))


class ImpactTest(unittest.TestCase):
    def setUp(self):
        import sqlite3
        from regradar import impact
        self.impact = impact
        self.conn = sqlite3.connect(":memory:")
        self.chat = impact._chat

    def tearDown(self):
        self.impact._chat = self.chat

    def row(self, i):
        return self.conn.execute("select impact, model from llm_impact where document_id=?", (i,)).fetchone()

    def test_fallback_wird_gespeichert_und_erneut_versucht(self):
        def kaputt(*a):
            raise RuntimeError("Kontingent leer")
        self.impact._chat = kaputt
        self.assertEqual(self.impact.assess(self.conn, [(1, "x")]), {1: "medium"})
        self.assertEqual(self.row(1), ("medium", "fallback"))
        self.assertEqual(self.conn.execute("select count(*) from llm_impact_failures").fetchone()[0], 1)
        self.impact._chat = lambda *a: self.impact.parse('```json {"1":{"impact":"hoch","grund":"g"}} ```', [1])
        self.assertEqual(self.impact.assess(self.conn, [(1, "x")]), {1: "high"})
        self.assertEqual(self.row(1), ("high", "haiku"))

    def test_mehrere_json_objekte(self):
        got = self.impact.parse('{"1":{"impact":"low"}}\n{"2":{"impact":"high"}} fertig', [1, 2])
        self.assertEqual([got[1]["impact"], got[2]["impact"]], ["low", "high"])

    def test_altes_urteil_bleibt_bei_fehlschlag(self):
        self.impact._ensure_table(self.conn)
        self.conn.execute("insert into llm_impact values (1,'low','r','alt','t',1)")
        self.impact._chat = lambda *a: {}
        self.assertEqual(self.impact.assess(self.conn, [(1, "x")]), {1: "low"})
        self.assertEqual(self.row(1), ("low", "alt"))



class FrameworkPlanTest(unittest.TestCase):
    def test_article_numbers_and_split(self):
        import framework_deepen as fd
        self.assertEqual(fd.article_numbers("Art. 20 Abs. 1 Buchst. g, Art. 42, 44 bis 46"), [20, 42, 44, 45, 46])
        self.assertEqual(fd.article_numbers("Art. 9, Art. 10, Anh. I bis III"), [9, 10])
        self.assertEqual(fd.article_numbers("Art. 22 Abs. 1 und 3 bis 6, Art. 23 Abs. 1 bis 3, Art. 51 bis 53"), [22, 23, 51, 52, 53])
        self.assertEqual(fd.article_numbers("Art. 2 Abs. 1 Nr. 34 bis 36, Art. 42"), [2, 42])
        self.assertEqual(fd.article_numbers("Art. 62 bis 64 (ohne Art. 67 Abs. 4), Art. 68"), [62, 63, 64, 68])
        text = "Artikel 1 Gegenstand siehe Artikel 2 Absatz 3. Artikel 2 Begriffe. Geschehen zu Brüssel"
        self.assertEqual(sorted(fd.split_articles(text)), [1, 2])

    def test_new_child_messages_are_pending_once(self):
        import framework_overview as fo
        ts = '{ id:"amlrts", jur:"EU", parent:"amla",\n n:1 },\n{ id:"dorarmf", jur:"EU", parent:"dora",'
        scope = fo.scope_of("amla", ts)
        self.assertEqual(scope, {"amla", "amlrts"})
        rich = {"amlrts-2026-11-02-b": {}, "amla-2026-11-01-a": {}, "dora-2026-11-01-c": {}}
        self.assertEqual(fo.pending({}, scope, rich), ["amla-2026-11-01-a", "amlrts-2026-11-02-b"])
        self.assertEqual(fo.pending({"processed": ["amla-2026-11-01-a"]}, scope, rich), ["amlrts-2026-11-02-b"])
        ok = {"slug": "a", "package": "P", "status": "final", "obligations": ["x"]}
        self.assertEqual(len(fo.valid_additions([ok, {**ok, "slug": "fremd"}, {**ok, "status": "?"}], {}, ["a"])), 1)

if __name__ == "__main__":
    unittest.main()


class PollIntervalDue(unittest.TestCase):
    """Poll-Intervall: fehlgeschlagene Quellen im nächsten Stundenlauf erneut."""

    @staticmethod
    def _ago(minutes):
        import datetime
        t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)
        return t.strftime("%Y-%m-%dT%H:%M:%SZ")

    def test_successful_source_waits_for_interval(self):
        from regradar.pipeline import _is_due
        ts = self._ago(120)
        self.assertFalse(_is_due({"poll_interval_minutes": 720,
                                  "last_checked_at": ts, "last_success_at": ts}))

    def test_failed_source_retries_next_hourly_run(self):
        from regradar.pipeline import _is_due
        self.assertTrue(_is_due({"poll_interval_minutes": 1440,
                                 "last_checked_at": self._ago(57),
                                 "last_success_at": self._ago(3000)}))
        self.assertFalse(_is_due({"poll_interval_minutes": 1440,
                                  "last_checked_at": self._ago(5),
                                  "last_success_at": None}))

    def test_tolerance_covers_start_offset_of_hourly_run(self):
        from regradar.pipeline import _is_due
        ts = self._ago(357)
        self.assertTrue(_is_due({"poll_interval_minutes": 360,
                                 "last_checked_at": ts, "last_success_at": ts}))


class QaSweepSept2026(unittest.TestCase):
    """Befunde der Oberflächenprüfung vom 03.09.2026."""

    def test_offtopic_legislation(self):
        from regradar.webexport import _classify
        for title in (
            "Anordnung zur Übertragung der Zuständigkeit für Widerspruchsbescheide aus dem Beamtenverhältnis Verbraucherschutz",
            "Gesetz zur Änderung des Energiewirtschaftsrechts zur Stärkung des Verbraucherschutzes im Energiebereich",
            "Gesetz zur Änderung des Agrarstatistikgesetzes und des Agrarorganisationen-und-Lieferketten-Gesetzes",
        ):
            self.assertIsNone(_classify(title, source_id="bgbl"), title)
        # Finanzrecht bleibt zugeordnet; andere Quellen unberührt.
        self.assertEqual(_classify("Gesetz zur Umsetzung der Richtlinie (EU) 2023/2225 über Verbraucherkreditverträge", source_id="bgbl"), "consumer")
        self.assertEqual(_classify("Lieferkettensorgfaltspflichten: EU-Kommission zum Omnibus", source_id="ec_fisma"), "lksg")
        # Fachfremd-Filter nur auf den Titel: Teaser des ZKG nennt Asylsuchende.
        self.assertEqual(_classify("Zahlungskontengesetz: Basiskonto auch für Asylsuchende und Geduldete", source_id="dip", title="Gesetz zur Umsetzung der Zahlungskontenrichtlinie"), "zkg")

    def test_eba_qna_insurance_holdings_is_crr(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Exemption from the deduction of holdings in insurance undertakings under Article 471 CRR", source_id="eba_qna"), "crr3")
        self.assertEqual(_classify("Validation rule v90317_m COREP C 16.02", source_id="eba_qna"), "itsrep")

    def test_cssf_only_luxembourg_frameworks(self):
        """CSSF-Dokumente landen nur in luxemburgischen Rahmenwerken; EU-Weiter-
        leitungen (DORA, MiCA, FATF/EBA) entfallen, die kommen über die EU-Quellen."""
        from regradar.webexport import _classify
        self.assertIsNone(_classify("Public Consultation on AML/CFT and Financial Inclusion - Updated FATF Guidance", source_id="cssf"))
        self.assertIsNone(_classify("The European Banking Authority consults on new rules related to the anti-money laundering package", source_id="cssf"))
        # 21.11.2026: 25/893 ist luxemburgisches Recht (Meldung großer IKT-Vorfälle) und gehört zu cssfict.
        self.assertEqual(_classify("Circular CSSF 25/893 Reporting of major ICT-related incidents under DORA", source_id="cssf"), "cssfict")
        self.assertIsNone(_classify("Notification of white papers under Title II of MiCAR", source_id="cssf"))
        self.assertEqual(_classify("Circular CSSF 12-02 on money laundering", source_id="cssf"), "cssfaml")
        self.assertEqual(_classify("Circular CSSF 26/910 on liquidity management tools", source_id="cssf"), "lulmt")
        # Andere Quellen behalten den Fallback auf die generischen Regeln.
        self.assertEqual(_classify("Reporting of major ICT-related incidents under DORA", source_id="esma"), "doraincident")

    def test_dora_third_country_branches(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("Application of the Digital Operational Resilience Act (DORA) to third-country branches"), "dora")
        self.assertEqual(_classify("Guidelines on the authorisation of third-country branches under CRD VI"), "ebatcb")

    def test_eba_guidelines_from_single_rulebook_dashboard(self):
        """EBA-Leitlinien aus dem Single-Rulebook-Dashboard (Ergänzung
        30.10.2026) landen bei ihrem Kind-Rahmenwerk, nicht beim Rechtsakt."""
        from regradar.webexport import _classify
        cases = {
            "Guidelines on PD estimation, LGD estimation and the treatment of defaulted exposures": "ebairb",
            "Guidelines on management of non-performing and forborne exposures": "ebanpe",
            "EBA consults on revised Guidelines on limits on exposures to shadow banking entities": "ebalargeexp",
            "Guidelines on credit institutions' credit risk management practices and accounting for expected credit losses": "ebaecl",
            "Guidelines on proportionate retail diversification methods under the standardised approach": "ebaretaildiv",
            "Guidelines on Stressed Value-At-Risk (Stressed VaR)": "ebamarket",
            "Guidelines on materiality, proprietary and confidentiality and on disclosure frequency": "ebadisclosure",
            "Guidelines on harmonised definitions and templates for funding plans of credit institutions": "ebareporting",
            "Guidelines on redemption plans under Articles 47 and 55 of Regulation (EU) 2023/1114": "ebamicaart",
            "Joint Guidelines on the suitability assessment of shareholders with qualifying holdings in issuers of asset-referenced tokens and in crypto-asset service providers": "ebamicaholdings",
            "Guidelines on fraud reporting under PSD2": "ebapsdfraud",
            "Guidelines on the limited network exclusion under PSD2": "ebapsdexempt",
            "Guidelines on arrears and foreclosure": "ebaarrears",
            "Guidelines on remuneration policies and practices related to the sale and provision of retail banking products": "ebasalesrem",
            "Guidelines on sound remuneration policies under Directive (EU) 2019/2034 for investment firms": "ebaifrem",
            "Guidelines on sound remuneration policies under Directive 2013/36/EU": "ebarem",
            "Guidelines on the application of the group capital test for investment firm groups": "ebaifprud",
            "Joint Guidelines on the prudential assessment of acquisitions of qualifying holdings in the banking sector": "ebaqualholdings",
            "Guidelines on institutions' stress testing": "ebastresstest",
            "Guidelines on the STS criteria for on-balance-sheet securitisation": "ebasts",
            "Guidelines on significant risk transfer for securitisation transactions": "ebasrt",
            "Guidelines on the conditions for the provision of group financial support": "ebagroupsupport",
            "Guidelines on instruments available for third country branches for the capital endowment requirement": "ebatcb",
            "Guidelines on the range of scenarios to be used in recovery plans": "ebarecovery",
        }
        for title, fw in cases.items():
            self.assertEqual(_classify(title), fw, title)
        # Versicherungsaufsicht ist keine Inhaberkontrolle nach CRD
        self.assertNotEqual(_classify("Consultation on Supervisory Statement for (Re-)Insurance Undertakings and qualifying holdings"), "ebaqualholdings")

    def test_reply_form_is_noise(self):
        from regradar.webexport import _classify
        self.assertIsNone(_classify("Consultation paper on the reporting framework under EMIR - Reply form"))

    def test_sanctions_listing_updates_are_noise(self):
        """Nutzerentscheidung 02.11.2026: reine Listen-Änderungen zu Sanktions-
        regimen sind kein Update, neue Pakete (Verordnung des Rates) schon."""
        from regradar.webexport import _classify
        for title in (
            "Durchführungsverordnung (EU) 2026/2384 der Kommission vom 21. Oktober 2026 zur 363. Änderung "
            "der Verordnung (EG) Nr. 881/2002 des Rates über die Anwendung bestimmter spezifischer "
            "restriktiver Maßnahmen gegen bestimmte Personen und Organisationen, die mit den ISIL "
            "(Da’esh)- und Al-Qaida-Organisationen in Verbindung stehen",
            "Durchführungsverordnung (EU) 2026/2388 der Kommission vom 21. Oktober 2026 zur Änderung der "
            "Verordnung (EG) Nr. 1210/2003 des Rates über bestimmte spezifische Beschränkungen in den "
            "wirtschaftlichen und finanziellen Beziehungen zu Irak",
            "Durchführungsverordnung (EU) 2026/2313 des Rates vom 13. Oktober 2026 zur Durchführung der "
            "Verordnung (EG) Nr. 765/2006 über restriktive Maßnahmen angesichts der Lage in Belarus",
        ):
            self.assertIsNone(_classify(title, source_id="eurlex", title=title), title)
        package = ("Verordnung (EU) 2026/506 des Rates vom 23. April 2026 zur Änderung der Verordnung "
                   "(EU) Nr. 833/2014 über restriktive Maßnahmen angesichts der Handlungen Russlands, "
                   "die die Lage in der Ukraine destabilisieren")
        self.assertIsNotNone(_classify(package, source_id="eurlex", title=package))

    def test_flight_ban_list_judgment_is_noise(self):
        from regradar.webexport import _classify
        self.assertIsNone(_classify(
            "Judgment of the Court in Case C-482/24 P Global 8 Airlines v Commission "
            "Restrictive measures: the inclusion, by the Commission, of aircraft on a flight ban "
            "list is an act that may be challenged before the EU Courts", source_id="curia"))

    def test_third_party_consultation_answer_is_noise(self):
        """QA-Prüfung 02.11.2026: CSSF-Dokument mit der Konsultationsantwort
        eines Verbands (IMMFA) stand als Update im Newsletter."""
        from regradar.webexport import _classify
        self.assertIsNone(_classify(
            "Answer to the public consultation - Institutional Money Market Funds Association (IMMFA)",
            source_id="cssf",
            url="https://www.cssf.lu/en/Document/answer-to-the-public-consultation-institutional-money-market-funds-association-immfa/"))

    def test_eba_qna_insurance_holdings_and_ccyb(self):
        """QA-Prüfung 07.11.2026: EBA-Q&As zu Art. 495a CRR und zum
        antizyklischen Kapitalpuffer standen bei Abwicklungsfähigkeit bzw.
        Verbriefung."""
        from regradar.webexport import _classify
        t = ("2026_7945 Consolidated application and intragroup transferability of the permanent "
             "exemption from deduction of equity holdings in an insurance company from CET1")
        self.assertEqual(_classify(t, source_id="eba", title=t), "crr3")
        t = ("2026_7830 Geographical allocation of exposures arising from synthetic securitisations "
             "for the purposes of the Countercyclical Capital Buffer (CCB)")
        self.assertEqual(_classify(t, source_id="eba", title=t), "ebaownfunds")
        # Gewöhnliche Verbriefungs-Q&As bleiben bei der Verbriefung.
        t = "2026_7000 Due diligence requirements for investors in STS securitisations"
        self.assertEqual(_classify(t, source_id="eba", title=t), "securitisation")

    def test_esa_advice_to_commission_is_noise(self):
        """QA-Prüfung 07.11.2026: EIOPA-Advice zur Taxonomie-Offenlegung der
        Versicherer erschien als Update."""
        from regradar.webexport import _classify
        for t in ("EIOPA publishes its final advice on enhancements to insurers' corporate "
                  "disclosures under the EU Taxonomy",
                  "Final report on Technical Advice on selected KPIs under the Taxonomy Disclosures Delegated Act"):
            self.assertIsNone(_classify(t, title=t))
        t = "Public consultation on the draft technical advice on minimum common standards for insurance guarantee schemes"
        from regradar.webexport import NOISE
        self.assertIsNone(NOISE.search(t))

    def test_bafin_twin_decisions_share_a_key(self):
        """07.11.2026: Teilwiderruf Nachhandelstransparenz erschien zweimal
        (Handelsplätze und OTC-Geschäfte, gleicher Tag)."""
        from regradar.webexport import _twin_key
        base = ("Allgemeinverfügung zum Teilwiderruf der Allgemeinverfügung bezüglich der "
                "Nachhandelstransparenzanforderungen für {} im Hinblick auf Schuldverschreibungen")
        self.assertEqual(_twin_key(base.format("Handelsplätze")), _twin_key(base.format("OTC-Geschäfte")))
        self.assertNotEqual(_twin_key("Rundschreiben 05/2026"), _twin_key("Rundschreiben 06/2026"))

    def test_treaty_notices_are_not_updates(self):
        """07.11.2026: BGBl.-II-Bekanntmachung zum Europarats-Übereinkommen
        (Vorbehalt Schwedens) stand unter GwG."""
        from regradar.webexport import _classify, TREATY_LAW
        t = ("Bekanntmachung zu dem Übereinkommen des Europarats über Geldwäsche sowie Ermittlung, "
             "Beschlagnahme und Einziehung von Erträgen aus Straftaten")
        self.assertIsNone(_classify(t, source_id="bgbl", title=t))
        self.assertTrue(TREATY_LAW.search("Bekanntmachung über den Geltungsbereich des Übereinkommens zur Errichtung"))
        self.assertIsNone(TREATY_LAW.search("Bekanntmachung der Neufassung des Kreditwesengesetzes"))

    def test_bafin_hearing_superseded_by_decision(self):
        """07.11.2026: BaFin-Anhörung entfällt, sobald die Allgemeinverfügung
        zum selben Gegenstand erschienen ist; andere Kontrakte bleiben."""
        from regradar.webexport import _superseded_hearings
        def row(i, iso, title):
            return {"document_id": i, "source_id": "bafin_search", "publication_date": iso,
                    "first_seen_at": iso, "title": title}
        rows = [
            row(1, "2026-02-18", "Anhörung zum Teilwiderruf der Allgemeinverfügung bezüglich der "
                "Nachhandelstransparenzanforderungen für Handelsplätze im Hinblick auf Nichteigenkapitalinstrumente"),
            row(2, "2026-02-27", "Allgemeinverfügung zum Teilwiderruf der Allgemeinverfügung bezüglich der "
                "Nachhandelstransparenzanforderungen für Handelsplätze im Hinblick auf Schuldverschreibungen"),
            row(3, "2026-02-18", "Anhörung zur Festsetzung eines Positionslimits für French Power Future Kontrakte"),
            row(4, "2026-03-01", "Allgemeinverfügung zur Festsetzung eines Positionslimits für Italian Power Future Kontrakte"),
            row(5, "2026-03-01", "Anhörung zur Anerkennung eines in Norwegen angeordneten Kapitalpuffers"),
        ]
        self.assertEqual(_superseded_hearings(rows), {1})

    def test_individual_bafin_measure_is_not_a_framework_update(self):
        """BaFin-Einzelfall-Anordnungen gegen ein namentlich genanntes Institut
        (§ 60b KWG u. Ä.) sind kein CRR3-Update für alle Institute, sondern
        ausschließlich ein Praxis-Signal (s. PRAXIS_RULES/_praxis_category,
        die dieselbe URL bereits korrekt als "massnahme" erkennen). Befund
        vom 10.09.2026: Anordnung gegen die Landwirtschaftliche Rentenbank
        erschien fälschlich als allgemeines CRR3-Update, weil der Titel keine
        Bußgeld-/Zwangsgeld-/Verwarnung-Wörter enthält."""
        from regradar.webexport import _classify, _praxis_category
        title = ("Landwirtschaftliche Rentenbank: Bafin ordnet Sicherstellung der "
                  "ordnungsgemäßen Geschäftsorganisation und zusätzliche "
                  "Eigenmittelanforderungen an")
        url = ("https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Massnahmen/"
               "60b_KWG_84_WpIG_und_57_GwG/meldung_2026_09_08_landwirtschaftliche_rentenbank.html")
        self.assertIsNone(_classify(title, source_id="bafin", url=url))
        self.assertEqual(_praxis_category(title, url), "massnahme")

    def test_significant_benchmark_notice_is_noise(self):
        """ESMA-Erklärungen zu einzelnen Benchmark-Administratoren, die den
        Signifikanz-Schwellenwert erreichen (Art. 24 Abs. 2 BMR), betreffen
        nur EIN Unternehmen und ändern das Rahmenwerk selbst nicht — kein
        Update. Befund vom 10.09.2026: SIX Index AG erschien fälschlich als
        allgemeines BMR-Update."""
        from regradar.webexport import _classify
        self.assertIsNone(_classify(
            "Erklärung zu signifikanten Benchmarks der SIX Index AG gemäß BMR (ESMA81-1841807023-1139)",
            source_id="esma"))
        self.assertIsNone(_classify(
            "Statement on Significant benchmarks notified under Article 24(2) of the Benchmark Regulation",
            source_id="esma"))

    def test_title_key_ignores_suffixes(self):
        from regradar.webexport import _title_key
        self.assertEqual(_title_key("ESMA authorises EuroCTP - Press release"), _title_key("ESMA authorises EuroCTP"))
        self.assertEqual(_title_key("Circular CSSF 25/882 (Updated)"), _title_key("Circular CSSF 25/882"))

    def test_praxis_excludes_bilanzkontrolle(self):
        from regradar.webexport import PRAXIS_EXCLUDE
        for t in ("Zalando SE: Bafin macht Fehler im Konzernabschluss bekannt",
                  "pferdewetten.de AG: Bafin setzt Geldbuße fest Halbjahresfinanzbericht nicht rechtzeitig veröffentlicht",
                  "Dermapharm: Bafin leitet Prüfung des Konzernabschlusses 2025 ein",
                  "Brown Capital: Geldbuße wegen unterlassener Stimmrechtsmitteilungen",
                  "TeamViewer SE: Geldbuße, Insiderinformation nicht rechtzeitig als Ad-hoc-Mitteilung veröffentlicht"):
            self.assertTrue(PRAXIS_EXCLUDE.search(t), t)
        for t in ("bunq B. V.: Bafin setzt Bußgeld fest, unterlassene Meldungen an den Kontenvergleich",
                  "Nord/LB: Bafin ordnet Mängelbeseitigung in der Geldwäscheprävention an",
                  "Effecta GmbH: Geldbuße wegen Verstoß gegen die PRIIPs-VO"):
            self.assertFalse(PRAXIS_EXCLUDE.search(t), t)

    def test_esma_library_shadow_of_news(self):
        from regradar.webexport import _is_shadow, _title_tokens
        news = [("2026-08-18", _title_tokens("ESMA consults on reporting framework for clearing activity at recognised third-country CCPs"))]
        self.assertTrue(_is_shadow("Consultation paper on the reporting framework under EMIR for clearing activity at recognised third-country CCPs", "2026-08-18", news))
        self.assertTrue(_is_shadow("ESMA authorises EuroCTP as the Consolidated Tape Provider - Press release", "2026-07-28",
                                   [("2026-07-27", _title_tokens("ESMA authorises EuroCTP as the Consolidated Tape Provider for shares and exchange-traded funds"))]))
        self.assertFalse(_is_shadow("Guidelines on MiFID II suitability requirements", "2026-08-18", news))
        self.assertFalse(_is_shadow("Consultation paper on the reporting framework under EMIR", "2026-09-18", news))

    def test_praxis_sources(self):
        from regradar.webexport import PRAXIS_SOURCES
        self.assertIn("bafin", PRAXIS_SOURCES)
        self.assertNotIn("bgbl", PRAXIS_SOURCES)

    def test_praxis_rede_matches_speeches_and_interviews(self):
        from regradar.webexport import PRAXIS_REDE
        for t in ("Frank Elderson: Fireside chat",
                  "Sharon Donnery: Interview with Central Banking",
                  "Verena Ross' keynote speech at the European Capital Markets Dialogue",
                  "AMLA Executive Director Nicolas Vasse speaks at ACPR's Rencontres Anti-Blanchiment"):
            self.assertTrue(PRAXIS_REDE.search(t), t)
        # Zufällige Erwähnung von "interview" im Fließtext einer regulären
        # Meldung ist kein Anlass, die Meldung als Rede einzustufen (der Export
        # prüft PRAXIS_REDE nur gegen den Titel, nicht die Zusammenfassung).
        for t in ("CSSF communiqué concerning certain CNC publications",
                  "BaFin veröffentlicht Merkblatt zu Auslagerungen"):
            self.assertFalse(PRAXIS_REDE.search(t), t)

    def test_unusable_llm_summary(self):
        from regradar.summarize import usable
        self.assertFalse(usable("Der Text enthält keine Informationen über den Inhalt der Meldung."))
        self.assertFalse(usable("Der Text enthält lediglich einen Titel."))
        self.assertTrue(usable("Die BaFin hat die 9. MaRisk-Novelle veröffentlicht."))

    def test_eiopa_page_date(self):
        from regradar.adapters.eiopa import page_publication_date
        html = '<time datetime="2025-04-29T12:00:00Z">29 April 2025</time> <time datetime="2025-07-31T21:59:59Z">31 July</time>'
        self.assertEqual(page_publication_date(html), "2025-04-29")
        self.assertIsNone(page_publication_date("<p>kein Datum</p>"))


class HealthHeartbeat(unittest.TestCase):
    """Herzschlag der Scraper-Überwachung: Argument-Parsing, Schritt-Stände
    und die Zustandssammlung aus einer leeren Test-Datenbank."""

    def test_parse_step_args(self):
        from regradar.health import parse_step_args
        steps, rc, started, dry = parse_step_args(
            ["--step=crawl=ok", "--step=push=skipped", "--step=bogus=ok",
             "--exit=1", "--started=2026-09-05T10:00:00Z", "--dry"])
        self.assertEqual(steps, {"crawl": "ok", "push": "skipped"})
        self.assertEqual(rc, 1)
        self.assertEqual(started, "2026-09-05T10:00:00Z")
        self.assertTrue(dry)

    def test_record_steps_and_collect_state(self):
        import os
        import tempfile
        from regradar import db as dbmod
        from regradar.health import collect_state, record_steps
        from regradar.registry import SOURCES
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "steps.json")
            data = record_steps({"crawl": "ok", "export": "failed", "push": "skipped"}, 1,
                                "2026-09-05T10:00:00Z", path=path)
            self.assertIn("crawl", data["lastOk"])
            self.assertIn("push", data["lastOk"])      # skipped = kein Fehler
            self.assertNotIn("export", data["lastOk"])
            self.assertEqual(data["run"]["exitCode"], 1)
            self.assertEqual(data["run"]["startedAt"], "2026-09-05T10:00:00Z")

            conn = dbmod.connect(os.path.join(tmp, "t.db"))
            src = SOURCES[0]
            dbmod.upsert_source(conn, src)
            conn.execute("UPDATE sources SET last_success_at='2026-09-05T09:00:00Z' WHERE source_id=?",
                         (src["source_id"],))
            conn.execute(
                """INSERT INTO crawl_runs (source_id, started_at, finished_at, status, error_message)
                   VALUES (?, datetime('now','-1 hour'), datetime('now','-1 hour'), 'ERROR', 'Feed nicht erreichbar')""",
                (src["source_id"],))
            conn.commit()
            state = collect_state(conn, data)
            conn.close()
            self.assertEqual(state["v"], 1)
            self.assertEqual(state["stepsLastOk"].keys(), {"crawl", "push"})
            s = state["sources"][0]
            self.assertEqual(s["id"], src["source_id"])
            self.assertEqual(s["name"], src["name"])
            self.assertEqual(s["lastSuccessAt"], "2026-09-05T09:00:00Z")
            self.assertEqual(s["lastRunStatus"], "ERROR")
            self.assertEqual(s["lastError"], "Feed nicht erreichbar")
            self.assertEqual(s["errorsLast7d"], 1)


class Big4Status(unittest.TestCase):
    """Abruf-Zustand der Kanzlei-Scraper (Grundlage des Big4-Alarms)."""

    def _conn(self):
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        from regradar import big4
        big4.ensure_tables(conn)
        return conn

    def test_success_failure_and_recovery(self):
        from regradar.big4 import _note_status
        conn = self._conn()
        _note_status(conn, "KPMG", [])
        row = conn.execute("SELECT * FROM big4_status WHERE firm='KPMG'").fetchone()
        self.assertIsNotNone(row["last_success_at"])
        self.assertIsNone(row["last_error"])
        ok_at = row["last_success_at"]
        _note_status(conn, "KPMG", ["Layout geändert"])
        row = conn.execute("SELECT * FROM big4_status WHERE firm='KPMG'").fetchone()
        self.assertEqual(row["last_success_at"], ok_at)  # Fehler überschreibt den Erfolg nicht
        self.assertEqual(row["last_error"], "Layout geändert")
        _note_status(conn, "KPMG", [])
        self.assertIsNone(conn.execute("SELECT last_error FROM big4_status").fetchone()[0])

    def test_first_failure_never_succeeded(self):
        from regradar.big4 import _note_status
        conn = self._conn()
        _note_status(conn, "X", ["HTTP 404"])
        row = conn.execute("SELECT * FROM big4_status WHERE firm='X'").fetchone()
        self.assertIsNone(row["last_success_at"])
        self.assertIsNotNone(row["tracked_since"])

    def test_layout_change_counts_as_failure(self):
        from unittest import mock
        from regradar import big4
        conn = self._conn()
        with mock.patch.object(big4, "_fetch", return_value=("<html>leer</html>", None)):
            big4._scrape_kpmg(conn)
        row = conn.execute("SELECT * FROM big4_status WHERE firm='KPMG'").fetchone()
        self.assertIsNone(row["last_success_at"])
        self.assertIn("kein Artikel erkannt", row["last_error"])

    def test_kpmg_sitemap_uses_editorial_date_and_moves_old_links(self):
        from unittest import mock
        from regradar import big4
        conn = self._conn()
        base = "https://kpmg.com/de/de/themen/finance-und-risk/regulatory-update-"
        big4._upsert(conn, "KPMG", "https://" + big4.KPMG_DEAD + "regulatory-update/alt/", "Alter Beitrag", None, "2026-07-07")
        pages = {big4.KPMG_SITEMAP: "<loc>{0}alt.html</loc><loc>{0}neu.html</loc><loc>https://kpmg.com/de/de/themen/x/anderes.html</loc>".format(base)}
        for slug, title in (("alt", "Alter Beitrag"), ("neu", "Neuer Beitrag")):
            pages[base + slug + ".html"] = ('<meta property="og:title" content="%s"/>"datePublished" : "2026-11-23"'
                                            '<span id="heroCsiMonth">18-08-2025</span>' % title)
        with mock.patch.object(big4, "_fetch", side_effect=lambda u: (pages[u], None)):
            self.assertEqual(big4._scrape_kpmg(conn), 1)
        rows = {r["url"]: r["published"] for r in conn.execute("SELECT url, published FROM big4_articles")}
        self.assertEqual(rows, {base + "alt.html": "2026-07-07", base + "neu.html": "2025-08-18"})
        self.assertIsNone(conn.execute("SELECT last_error FROM big4_status").fetchone()[0])


class GapReportRelevance(unittest.TestCase):
    """Der Lücken-Report nutzt einen eigenen, strengen Relevanz-Prompt
    (nur Finanzaufsichtsrecht) und verwirft gecachte Urteile älterer
    Prompt-Versionen."""

    def _conn(self):
        import sqlite3
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        return conn

    def _rows(self, conn, items):
        conn.execute("CREATE TEMP TABLE arts (article_id INTEGER, title TEXT, teaser TEXT)")
        conn.executemany("INSERT INTO arts VALUES (?,?,?)", items)
        return conn.execute("SELECT * FROM arts ORDER BY article_id").fetchall()

    def test_prompt_excludes_tax_and_requires_financial_regulation(self):
        from regradar import gapreport
        from regradar.llmfilter import SYSTEM_PROMPT
        self.assertNotEqual(gapreport.GAP_RELEVANCE_PROMPT, SYSTEM_PROMPT)
        for word in ("Steuer", "Energie", "Arbeits", "Finanzaufsichts", "Im Zweifel: false"):
            self.assertIn(word, gapreport.GAP_RELEVANCE_PROMPT)

    def test_old_table_is_migrated_and_old_verdicts_ignored(self):
        from regradar import gapreport
        conn = self._conn()
        # Bestand vor der Versionierung: drei Spalten, Steuerartikel als relevant gecacht
        conn.execute("CREATE TABLE big4_gap_relevance (article_id INTEGER PRIMARY KEY, relevant INTEGER NOT NULL, checked_at TEXT NOT NULL)")
        conn.execute("INSERT INTO big4_gap_relevance VALUES (1, 1, '2026-09-05T00:00:00Z')")
        gapreport.ensure_tables(conn)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(big4_gap_relevance)")}
        self.assertIn("fmt", cols)
        self.assertEqual(conn.execute("SELECT fmt FROM big4_gap_relevance WHERE article_id=1").fetchone()[0], 1)

        calls = []
        def fake_chat(system, payload):
            calls.append((system, payload))
            return {"1": False, "2": True}
        orig = gapreport._chat_json
        gapreport._chat_json = fake_chat
        try:
            rows = self._rows(conn, [
                (1, "Bundeskabinett beschließt Einkommensteuerreform 2027", "Steuerpaket"),
                (2, "Fit & Proper: Neue Anforderungen nach dem BRUBEG", "§ 25e KWG"),
            ])
            kept = gapreport._relevant_only(conn, rows)
        finally:
            gapreport._chat_json = orig

        # Altes Urteil (fmt=1) wird nicht übernommen: beide Artikel neu bewertet
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], gapreport.GAP_RELEVANCE_PROMPT)
        self.assertEqual(sorted(i["id"] for i in calls[0][1]), [1, 2])
        self.assertEqual([r["article_id"] for r in kept], [2])
        stored = conn.execute("SELECT article_id, relevant, fmt FROM big4_gap_relevance ORDER BY article_id").fetchall()
        self.assertEqual([tuple(r) for r in stored],
                         [(1, 0, gapreport.GAP_RELEVANCE_FORMAT), (2, 1, gapreport.GAP_RELEVANCE_FORMAT)])

    def test_cached_current_verdict_skips_llm(self):
        from regradar import gapreport
        conn = self._conn()
        gapreport.ensure_tables(conn)
        conn.execute("INSERT INTO big4_gap_relevance (article_id, relevant, checked_at, fmt) VALUES (5, 0, 'x', ?)",
                     (gapreport.GAP_RELEVANCE_FORMAT,))
        orig = gapreport._chat_json
        gapreport._chat_json = lambda *a: self.fail("LLM darf bei gecachtem Urteil nicht befragt werden")
        try:
            rows = self._rows(conn, [(5, "Steuerurteil", "…")])
            self.assertEqual(gapreport._relevant_only(conn, rows), [])
        finally:
            gapreport._chat_json = orig


class GapReportKnownFramework(unittest.TestCase):
    """Scraper-Kandidaten, deren Thema bereits einem Rahmenwerk der
    Bibliothek entspricht (FRAMEWORK_RULES), dürfen nie 'neue-quelle'
    empfohlen bekommen — Regression zur NIS2-Fehlmeldung vom 02.09.2026,
    bei der Rahmenwerk ('nis2') und Quelle ('bsi') längst existierten."""

    def test_known_framework_detected_and_rahmenwerk_hint_cleared(self):
        from regradar import gapreport
        group = {
            "thema": "NIS2-Richtlinie",
            "rahmenwerk": "NIS2-Richtlinie – RL (EU) 2022/2555 vom 14.12.2026",
            "artikel": [{"title": "NIS2 - Network Information Service and what came about"}],
        }
        gapreport._tag_known_framework(group)
        self.assertEqual(group["known_fw"], "nis2")
        self.assertEqual(group["rahmenwerk"], "")

    def test_unknown_topic_stays_untagged(self):
        from regradar import gapreport
        group = {"thema": "Neues EU-Rahmenwerk für Weltraumfinanzierung",
                 "rahmenwerk": "", "artikel": [{"title": "Space Finance Act angekündigt"}]}
        gapreport._tag_known_framework(group)
        self.assertNotIn("known_fw", group)

    def test_recommendations_force_abgedeckt_without_asking_llm(self):
        from regradar import gapreport
        known_group = {"thema": "NIS2-Richtlinie", "known_fw": "nis2",
                       "relevanz": "hoch", "aktualitaet": "", "artikel": []}
        open_group = {"thema": "Neues Thema ohne Rahmenwerk", "relevanz": "mittel",
                     "aktualitaet": "", "artikel": [{"title": "Beitrag X"}]}

        calls = []
        def fake_chat(system, payload):
            calls.append(payload)
            return {"empfehlungen": [{"id": "s2", "empfehlung": "ignorieren", "grund": "Testgrund"}]}
        orig = gapreport._chat_json
        gapreport._chat_json = fake_chat
        try:
            out = gapreport._recommendations([], [], [known_group, open_group])
        finally:
            gapreport._chat_json = orig

        self.assertEqual(out["s1"]["empfehlung"], "abgedeckt")
        self.assertIn("nis2", out["s1"]["grund"])
        self.assertEqual(out["s2"]["empfehlung"], "ignorieren")
        # Der bereits bekannte Kandidat (s1) wurde dem LLM gar nicht erst vorgelegt.
        sent_ids = {item["id"] for item in calls[0]["punkte"]}
        self.assertNotIn("s1", sent_ids)
        self.assertIn("s2", sent_ids)


class LlmRelevanceFilter(unittest.TestCase):
    """Der Web-Export-Relevanzfilter (llmfilter.py) verwirft rein verfahrens-
    rechtliche EuGH-Meldungen und unverbindliche Standardsetzer-Nischenberichte;
    alte Cache-Urteile unterhalb der aktuellen FORMAT-Version zählen nicht."""

    def _conn(self):
        import sqlite3
        conn = sqlite3.connect(":memory:")
        return conn

    def test_prompt_excludes_procedural_rulings_and_niche_int_reports(self):
        from regradar.llmfilter import SYSTEM_PROMPT
        for phrase in ("Verfahrens- oder Kostenentscheidungen",
                       "Schlussanträge des Generalanwalts",
                       "Nischenberichte internationaler Standardsetzer"):
            self.assertIn(phrase, SYSTEM_PROMPT)

    def test_prompt_excludes_individual_entity_actions_and_confirmatory_rulings(self):
        """Befund vom 10.09.2026: Einzelfall-Anordnung (Rentenbank), Einzel-
        Administrator-Mitteilung (SIX Index AG) und ein bestätigendes Urteil
        ohne verallgemeinerbare Auslegung (Microsoft Edge/Torwächter) wurden
        fälschlich als Rahmenwerk-Updates behandelt. Der Prompt muss diese
        drei Fallgruppen explizit als NICHT RELEVANT nennen."""
        from regradar.llmfilter import SYSTEM_PROMPT
        for phrase in ("einzelnes, namentlich genanntes Institut",
                       "einzelnen Benchmark-Administrator",
                       "Torwächter-/Gatekeeper-Dienst"):
            self.assertIn(phrase, SYSTEM_PROMPT)

    def test_old_table_is_migrated_and_old_verdicts_ignored(self):
        from regradar import llmfilter
        conn = self._conn()
        # Bestand vor der Versionierung: vier Spalten, IOSCO-Bericht als relevant gecacht.
        conn.execute("CREATE TABLE llm_relevance (document_id INTEGER PRIMARY KEY, "
                     "relevant INTEGER NOT NULL, model TEXT NOT NULL, checked_at TEXT NOT NULL)")
        conn.execute("INSERT INTO llm_relevance VALUES (1, 1, 'old-model', '2026-09-05T00:00:00Z')")
        llmfilter._ensure_table(conn)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(llm_relevance)")}
        self.assertIn("fmt", cols)
        self.assertEqual(conn.execute("SELECT fmt FROM llm_relevance WHERE document_id=1").fetchone()[0], 1)

        orig_key = llmfilter.api_key
        orig_chat = llmfilter._chat
        llmfilter.api_key = lambda: "test-key"
        llmfilter._chat = lambda model, key, items: {i: False for i, _ in items}
        try:
            result = llmfilter.classify(conn, [(1, "IOSCOPD828 – Drittanbieter-Abhängigkeit von FMIs")])
        finally:
            llmfilter.api_key = orig_key
            llmfilter._chat = orig_chat

        # Altes Urteil (fmt=1) wird nicht übernommen: Dokument wird neu bewertet.
        self.assertEqual(result, {1: False})
        stored = conn.execute("SELECT relevant, fmt FROM llm_relevance WHERE document_id=1").fetchone()
        self.assertEqual(tuple(stored), (0, llmfilter.FORMAT))

    def test_cached_current_verdict_skips_llm(self):
        from regradar import llmfilter
        conn = self._conn()
        llmfilter._ensure_table(conn)
        conn.execute("INSERT INTO llm_relevance (document_id, relevant, model, checked_at, fmt) "
                     "VALUES (7, 0, 'm', 'x', ?)", (llmfilter.FORMAT,))
        orig_key = llmfilter.api_key
        orig_chat = llmfilter._chat
        llmfilter.api_key = lambda: "test-key"
        llmfilter._chat = lambda *a, **k: self.fail(
            "LLM darf bei gecachtem Urteil nicht befragt werden")
        try:
            result = llmfilter.classify(conn, [(7, "Schlussanträge des Generalanwalts …")])
        finally:
            llmfilter.api_key = orig_key
            llmfilter._chat = orig_chat
        self.assertEqual(result, {7: False})


class NewsletterCheckOct2026(unittest.TestCase):
    """Befunde aus der Newsletter-Prüfung vom 07.10.2026."""

    def test_fine_with_currency_before_amount(self):
        from regradar.webexport import _classify
        title = ("The Irish Data Protection Commission fines Google EUR 403 000 000 "
                 "following Inquiry into Google’s processing of location data")
        self.assertIsNone(_classify(title + " GDPR", forced="dsgvo", title=title))
        guide = "Guidelines on the calculation of administrative fines under the GDPR"
        self.assertEqual(_classify(guide, forced="dsgvo", title=guide), "dsgvo")

    def test_hys_planned_initiative_is_not_an_update(self):
        from regradar.webexport import HYS_NOT_YET
        self.assertTrue(HYS_NOT_YET.search("Verfahrensstand: Init Planned"))
        self.assertFalse(HYS_NOT_YET.search("Verfahrensstand: Opc Launched"))
        self.assertFalse(HYS_NOT_YET.search("Verfahrensstand: Adoption Workflow"))

    def test_list_of_consultations_is_not_a_consultation(self):
        from regradar.webexport import NOT_A_CONSULTATION
        self.assertTrue(NOT_A_CONSULTATION.search(
            "SRB publishes the list of consultations and simplifies its requests"))
        self.assertFalse(NOT_A_CONSULTATION.search(
            "Consultation on draft RTS for establishing a central AML/CFT database"))
        # QA-Prüfung 09.11.2026: Bezug auf abgeschlossene Konsultation.
        self.assertTrue(NOT_A_CONSULTATION.search(
            "The EBA outlines next steps on supervisory reporting simplification and "
            "extends implementation timelines following consultation feedback on the ITS"))
        self.assertFalse(NOT_A_CONSULTATION.search(
            "EBA consults on amendments to the ITS on supervisory reporting"))

    def test_bafin_circular_rank_prefers_notice(self):
        from regradar.webexport import _bafin_circular_rank as rank
        base = "https://www.bafin.de/SharedDocs/"
        self.assertLess(
            rank(base + "Veroeffentlichungen/DE/Meldung/2026/meldung_x.html"),
            rank(base + "Veroeffentlichungen/DE/Rundschreiben/2026/rs_14_2026.html"))
        self.assertLess(
            rank(base + "Veroeffentlichungen/DE/Rundschreiben/2026/rs_14_2026.html"),
            rank(base + "Downloads/DE/Rundschreiben/rs_14_2026.html"))


class NewsletterCheck14Oct2026(unittest.TestCase):
    """Befunde aus der Newsletter-Prüfung vom 14.10.2026."""

    def test_tax_laws_are_out_of_scope(self):
        from regradar.webexport import _classify
        t = "Gesetz zum Schließen einer Gerechtigkeitslücke bei der Besteuerung von Kryptowerten"
        self.assertIsNone(_classify(t, source_id="dip", title=t))
        # Steuer-MELDEpflichten der Institute bleiben (Rahmenwerk crs).
        t = "Kryptowerte-Steuertransparenzgesetz (KStTG): DAC8 umgesetzt"
        self.assertEqual(_classify(t, title=t), "crs")
        # Steuerhinterziehung als Geldwäsche-Vortat ist kein Steuerrecht.
        t = "Gesetz zur Stärkung der Verfolgung von Geldwäsche und Steuerhinterziehung"
        self.assertEqual(_classify(t, source_id="dip", title=t), "gwg")

    def test_treaty_laws_are_not_updates(self):
        from regradar.webexport import _classify
        for t in ("Gesetz zu der Mehrseitigen Vereinbarung vom 8. Juni 2023 zwischen den "
                  "zuständigen Behörden über den automatischen Austausch von Informationen "
                  "nach dem Melderahmen für Kryptowerte",
                  "Gesetz zu der Zusatzvereinbarung vom 8. Juni 2023 zur Mehrseitigen "
                  "Vereinbarung vom 29. Oktober 2014 zwischen den zuständigen Behörden über "
                  "den automatischen Austausch von Informationen über Finanzkonten"):
            self.assertIsNone(_classify(t, source_id="dip", title=t))

    def test_carf_is_crs_not_mica(self):
        from regradar.webexport import _classify
        self.assertEqual(_classify("OECD Melderahmen für Kryptowerte (CARF)"), "crs")
        self.assertEqual(_classify("ESMA Q&A on MiCA crypto-asset service providers"), "mica")

    def test_eba_resolution_templates_are_brrd(self):
        from regradar.webexport import _classify
        t = ("2026_7912 Definition of “Substitutability” of CCPs and the connected reporting "
             "of “Alternative Providers” for the purpose of the template Z 09.04 (RESOL II).")
        self.assertEqual(_classify(t, source_id="eba", title=t), "brrd")
        t = "2026_7823 Template Z09.01: EBA Taxonomy alignment with ITS Requirements -Annex II instructions"
        self.assertEqual(_classify(t, source_id="eba", title=t), "brrd")
        t = "2026_7844 Reporting template RESOL 2 – Z.08.02"
        self.assertEqual(_classify(t, source_id="eba", title=t), "brrd")

    def test_eba_feed_qna_keeps_qna_type(self):
        from regradar.webexport import _doc_type
        r = {"document_type": "ITS", "consultation_deadline": None,
             "title": "2026_7823 Template Z09.01: EBA Taxonomy alignment with ITS Requirements",
             "canonical_url": "https://www.eba.europa.eu/single-rule-book-qa/qna/view/publicId/2026_7823"}
        self.assertEqual(_doc_type(r), "Q_AND_A")

    def test_overlong_german_titles_get_display_title(self):
        from regradar.summarize import needs_title
        self.assertTrue(needs_title(
            "Durchführungsverordnung (EU) 2026/2281 des Rates vom 12. Oktober 2026 zur "
            "Durchführung der Verordnung (EU) Nr. 269/2014 über restriktive Maßnahmen angesichts "
            "von Handlungen, die die territoriale Unversehrtheit der Ukraine untergraben"))
        self.assertFalse(needs_title("Konsultation zur Sachkunde bei Verbraucherdarlehen"))

    def test_samepub_pairs_only_same_source_fw_and_news(self):
        from regradar import samepub
        from regradar.webexport import _clean, _days_apart, _doc_type

        def row(i, src, typ, d, seen="2026-10-09T05:00:00Z"):
            return {"document_id": i, "source_id": src, "document_type": typ,
                    "publication_date": d, "first_seen_at": seen, "title": "t%d" % i,
                    "summary": "", "consultation_deadline": None,
                    "canonical_url": "https://x/%d" % i}
        conn = sqlite3.connect(":memory:")
        sel = [(row(1, "eiopa", "CONSULTATION", "2026-10-08"), "idd", "08.10.2026"),
               (row(2, "eiopa", "OTHER", "2026-10-08"), "idd", "08.10.2026"),
               (row(3, "eiopa", "CONSULTATION", "2026-10-08"), "solvency", "08.10.2026"),
               (row(4, "eba", "Q_AND_A", "2026-10-08"), "crr3", "08.10.2026"),
               (row(5, "eba", "Q_AND_A", "2026-10-08"), "crr3", "08.10.2026")]
        conn.execute("CREATE TABLE IF NOT EXISTS llm_samepub (doc_a INTEGER, doc_b INTEGER, "
                     "same INTEGER, model TEXT, checked_at TEXT, fmt INTEGER, "
                     "PRIMARY KEY (doc_a, doc_b))")
        conn.execute("INSERT INTO llm_samepub VALUES (1,2,1,'m','x',?)", (samepub.FORMAT,))
        with unittest.mock.patch.object(samepub, "api_key", return_value=None):
            drop = samepub.duplicates(conn, sel, _doc_type, _days_apart, _clean)
        # Die Pressemitteilung entfällt, die Konsultation bleibt; Q&A-Paare
        # (kein OTHER) und andere Rahmenwerke werden gar nicht geprüft.
        self.assertEqual(drop, {2})


class FrameworkQa14Oct2026(unittest.TestCase):
    """Befunde aus der Rahmenwerk-Prüfung vom 14.10.2026 (Fehlzuordnungen)."""

    def c(self, title, summary="", **kw):
        from regradar.webexport import _classify
        return _classify("{} {}".format(title, summary), title=title, **kw)

    def test_third_party_risk_guidelines_are_outsourcing_not_dora(self):
        self.assertEqual(self.c("The EBA publishes its final Guidelines on the management of "
                                "third-party risk, delivering a more proportionate and consistent "
                                "framework aligned with DORA"), "outsourcing")

    def test_frontier_ai_ict_risks_are_dora(self):
        self.assertEqual(self.c("ESAs' statement toward a consistent and risk-based approach "
                                "for ICT risks from frontier AI models"), "dora")

    def test_insurer_pre_emptive_recovery_is_irrd(self):
        self.assertEqual(self.c("Consultation on the proposal for Guidelines to specify further "
                                "the range of scenarios in pre-emptive recovery planning"), "irrd")

    def test_eba_reporting_package_is_itsrep_not_tcb(self):
        self.assertEqual(self.c("The EBA releases the final technical package for its 4.3 reporting "
                                "framework to support Third-Country Branches reporting and AML "
                                "Authority risk assessment data collection"), "itsrep")

    def test_cancer_survivors_is_consumer_not_derisking(self):
        self.assertEqual(self.c("Commission launches targeted consultation on fair access to "
                                "financial services for cancer survivors"), "consumer")
        self.assertEqual(self.c("Guidelines on ML/TF risk management and access to financial services"),
                         "ebaderisking")

    def test_amla_without_hyphen_and_non_financial_sector(self):
        self.assertEqual(self.c("Methodology for calculating fees levied by the Anti Money "
                                "Laundering Authority"), "amla")
        self.assertIsNone(self.c("Consultation on the draft RTS on the assessment of the inherent and "
                                 "residual risk profile of obliged entities in the non-financial sector",
                                 forced="amla", source_id="amla"))

    def test_mica_in_title_beats_tokenisation_in_teaser(self):
        self.assertEqual(self.c("ESMA calls for changes to make MiCA clearer, safer and ready for "
                                "emerging services", "tokenisation and DLT"), "mica")
        self.assertEqual(self.c("Verordnung zur Konkretisierung von Mitteilungspflichten zur Offenlegung "
                                "von Insiderinformationen nach § 36 des Kryptomärkteaufsichtsgesetzes"),
                         "kmag")  # seit 13.11.2026 eigenes Kind-Rahmenwerk von MiCA

    def test_srb_documents_are_brrd(self):
        self.assertEqual(self.c("SRB clarifies guidance on Banks' Communication", "resolvability",
                                source_id="srb"), "brrd")

    def test_p2g_is_srep(self):
        self.assertEqual(self.c("Aufsichtsmitteilung 08/2026 (BA): Methodik zur Eigenmittelempfehlung "
                                "(EME) ab 2026"), "srep")

    def test_misc_noise(self):
        self.assertIsNone(self.c("ESMA authorises EuroCTP as the Consolidated Tape Provider for "
                                 "shares and exchange-traded funds"))
        self.assertIsNone(self.c("IRSG Response to EIOPA Consultation Paper on Proportional Reinsurance"))
        self.assertIsNone(self.c("BfDI fordert Bundestransparenzgesetz"))
        self.assertIsNone(self.c("Public hearing on Solvency II", url="https://www.eiopa.europa.eu/"
                                 "media/events/public-hearing-2026-07-16_en"))
        # NIS-2-Gesetz nennt die Bundesverwaltung, bleibt aber ein Update.
        self.assertEqual(self.c("Gesetz zur Umsetzung der NIS-2-Richtlinie und Informationssicherheits"
                                "management in der Bundesverwaltung"), "nis2")

    def test_eltif_without_european_and_taxonomy_criteria(self):
        self.assertEqual(self.c("Long Term Investment Funds – Review of EU rules"), "eltif")
        self.assertEqual(self.c("Commission seeks feedback on revision of criteria for sustainable "
                                "economic activities"), "taxonomy")

    def test_transparency_manual_and_tick_size_are_mifid_not_emir(self):
        # QA-Prüfung 23.10.2026: Transparenzhandbuch/Tick-Größen = MiFIR, obwohl
        # der Teaser "OTC-Derivate" nennt (griff sonst über die emir-Regel).
        self.assertEqual(self.c("ESMA updates transparency manual for OTC derivatives and "
                                "tick-size regime"), "mifid")
        self.assertEqual(self.c("ESMA aktualisiert Transparenzhandbuch für OTC-Derivate und "
                                "Tick-Größen-Regime"), "mifid")
        # Echtes EMIR-Clearing bleibt unberührt.
        self.assertEqual(self.c("Final report on RTS for post-trade risk reduction services "
                                "and the clearing obligation under EMIR"), "emir")


class LinkedInDigestTests(unittest.TestCase):
    """Tages-Post: Posttage/Fenster und Datumsprüfung der LLM-Texte."""

    def test_window(self):
        import datetime as dt
        from regradar.linkedin import next_post_day, post_window
        d = dt.date
        self.assertEqual(post_window(d(2026, 10, 14)), [d(2026, 10, 13)])  # Mi: Di
        self.assertEqual(post_window(d(2026, 10, 12)),
                         [d(2026, 10, 9), d(2026, 10, 10), d(2026, 10, 11)])  # Mo: Fr–So
        self.assertEqual(post_window(d(2026, 10, 17)), [])  # Sa: kein Post
        self.assertEqual(next_post_day(d(2026, 10, 10)), d(2026, 10, 12))
        self.assertEqual(next_post_day(d(2026, 10, 15)), d(2026, 10, 16))

    def test_bad_dates(self):
        from regradar.linkedin import _bad_dates
        items = [{"u": {"s": {"de": "Stellungnahmen bis 27. Oktober 2026, gilt ab 20.11.2026."},
                        "ti": {"de": "Konsultation (09/2026)"}, "d": "13.10.2026"}}]
        self.assertEqual(_bad_dates("bis 27.10.2026, ab 20.11.2026", items), [])
        self.assertEqual(_bad_dates("bis 09.2026", items), ["09.2026"])
        self.assertEqual(_bad_dates("bis 28.10.2026", items), ["28.10.2026"])


class RadarDecisions(unittest.TestCase):
    """Entscheidungspunkte der Checklisten-Mail (Buttons, Dubletten-Auflösung)."""

    CASE = {"group_key": "k", "kind": "document", "titel": "TransRe Europe S.E.",
            "eintraege": [{"id": 11, "quelle": "BaFin", "datum": "2026-09-15", "url": "https://a.example/1"},
                          {"id": 22, "quelle": "BaFin", "datum": "2026-10-20", "url": "https://a.example/2"}]}

    def test_items_and_button(self):
        from regradar import gapreport
        recos = {"d1": {"empfehlung": "dublette-behalte-a", "grund": "älter"}}
        items = gapreport._radar_items([], [], [self.CASE], recos)
        self.assertEqual(items[0]["kind"], "dublette")
        self.assertEqual(items[0]["meta"]["ids"], [11, 22])
        self.assertEqual(items[0]["recommendation"]["code"], "dublette-behalte-a")
        ids = {i["id"].split("-", 1)[1]: i["id"] for i in items}
        html = gapreport._render_email([], [], [self.CASE], recos, {items[0]["id"]: "https://x.example/r"}, ids)
        self.assertIn("Im Browser entscheiden", html)
        self.assertNotIn("Im Browser entscheiden",
                         gapreport._render_email([], [], [self.CASE], recos))

    def test_suppress_duplicate(self):
        import radar_actions
        from regradar import dedup
        class Keep(sqlite3.Connection):
            def close(self):  # Verbindung für die Prüfung offen lassen
                pass
        conn = sqlite3.connect(":memory:", factory=Keep)
        item = {"id": "x-d1", "meta": {"dedup_kind": "document", "ids": [11, 22]}}
        with unittest.mock.patch.object(radar_actions.dbmod, "connect", return_value=conn):
            ok, _ = radar_actions.suppress_duplicate(item, "dublette-behalte-a")
        self.assertTrue(ok)
        row = conn.execute("SELECT item_id, canonical_id FROM dedup_suppressed").fetchone()
        self.assertEqual(row, (22, 11))
        ok, _ = radar_actions.suppress_duplicate({"id": "y", "meta": {}}, "dublette-behalte-b")
        self.assertFalse(ok)


class BafinSearch(unittest.TestCase):
    """BaFin-Expertensuche (bafin_search, 31.10.2026): Trefferliste parsen,
    Download-Doppel zusammenführen, RSS-Fassung hat Vorrang."""

    @staticmethod
    def _hit(url, title, pub, teaser="", changed=None):
        return (
            '<div class="c-teaser-search-result" data-qa-teaser-search-result="">'
            '<a href="{}" class="c-teaser-search-result__link-main"><span class="is-text">'
            '<h3 class="c-teaser-search-result__headline">{}</h3></span></a>'
            '<p class="c-topline"><span class="c-topline__element is-date">{}</span> | Konsultation</p>'
            '<p class="c-teaser-search-result__topic">Thema <a class="c-teaser-search-result__topic-link" href="#">Banken</a></p>'
            '{}<div class="c-teaser-search-result__text"><p>{}</p></div></div>'
        ).format(url, title, pub,
                 '<p class="c-teaser-search-result__date"><span class="c-topline__element is-date">'
                 'geändert am: {}</span></p>'.format(changed) if changed else "", teaser)

    def test_parse_results(self):
        from regradar.adapters.bafinsearch import parse_results
        page = self._hit(
            "https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Auslegungsentscheidung/WA/ae_x.html?nn=1",
            'Rundschreiben 14/2026 (<abbr title="Bankenaufsicht">BA</abbr>)', "24.06.2013",
            "Text", "01.10.2026")
        [it] = parse_results(page, "ADMINISTRATIVE_PRACTICE")
        self.assertEqual(it["title"], "Rundschreiben 14/2026 (BA)")
        self.assertEqual(it["pub"], "2013-06-24")
        self.assertEqual(it["changed"], "2026-10-01")
        self.assertEqual(it["topic"], "Banken")
        self.assertTrue(it["url"].endswith("ae_x.html"))

    def test_download_twin_merged_with_deadline(self):
        from regradar.adapters.bafinsearch import BafinSearchAdapter
        page = (self._hit("https://www.bafin.de/SharedDocs/Downloads/DE/Konsultation/2026/dl_kon_11_2026.html",
                          "Konsultation 11/2026 – Rundschreiben XX/2026", "28.10.2026",
                          "Stellungnahme bis zum 25.11.2026 per E-Mail.")
                + self._hit("https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Konsultation/2026/kon_11_2026.html",
                            "Konsultation 11/2026 - Rundschreiben XX/2026", "28.10.2026", "Konsultation 11/2026")
                + self._hit("https://www.bafin.de/SharedDocs/Downloads/DE/Konsultation/2025/dl_stn.html",
                            "Stellungnahme ZIA zu Konsultation 17/2025", "14.08.2026"))
        src = {"source_id": "bafin_search", "authority": "BaFin", "jurisdiction": "DE"}
        result = unittest.mock.Mock(status=200, text=lambda: page)
        with unittest.mock.patch("regradar.adapters.bafinsearch.FORMATS", [("konsultation", "CONSULTATION")]), \
                unittest.mock.patch("regradar.adapters.bafinsearch.http.get", return_value=(result, None)):
            adapter = BafinSearchAdapter(src)
            [d] = adapter.discover()
        self.assertIn("/Veroeffentlichungen/", d.detail_url)
        doc = adapter.normalize(d, None)
        self.assertEqual(doc.consultation_deadline, "2026-11-25")
        self.assertEqual(doc.reference_number, "Konsultation 11/2026")

    def test_rss_version_wins(self):
        from regradar.webexport import _bafin_search_overlaps

        def row(i, src, title, url, pub, summary=""):
            return {"document_id": i, "source_id": src, "title": title, "summary": summary,
                    "canonical_url": url, "publication_date": pub, "first_seen_at": pub + "T00:00:00Z"}
        rows = [
            row(1, "bafin", "Aufsichtsmitteilung 08/2026 (BA): Methodik zur EME",
                "https://www.bafin.de/SharedDocs/Downloads/DE/Anlage/dl_am_08.2026.html", "2026-10-08"),
            row(2, "bafin_search", "Aufsichtsmitteilung 08/2026 (BA): Methodik zur Eigenmittelempfehlung (EME) ab 2026",
                "https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Aufsichtsmitteilung/am_08.html", "2026-10-08"),
            # Gleiche Nummer, anderes Jahr: kein Doppel.
            row(3, "bafin_search", "Aufsichtsmitteilung 08/2025 (BA): Anderes Thema",
                "https://www.bafin.de/x.html", "2025-10-08"),
            # Neues Dokument ohne RSS-Gegenstück.
            row(4, "bafin_search", "Hinweise zur Geldtransferverordnung",
                "https://www.bafin.de/y.html", "2018-12-20"),
        ]
        self.assertEqual(_bafin_search_overlaps(rows), {2})

    def test_dedup_prefers_rss(self):
        from regradar.dedup import _doc_canonical
        cluster = [
            {"id": "a", "source": "bafin_search", "has_pubdate": True, "summary": "langer Teaser " * 10},
            {"id": "b", "source": "bafin", "has_pubdate": True, "summary": "kurz"},
        ]
        self.assertEqual(_doc_canonical(cluster)["id"], "b")

    def test_download_siblings_stay_separate(self):
        from regradar.adapters.bafinsearch import BafinSearchAdapter
        base = "Allgemeinverfügung zur Anordnung einer Meldepflicht bei Geschäftsbeziehungen und Transaktionen mit Bezug zu"
        page = (self._hit("https://www.bafin.de/SharedDocs/Downloads/DE/Aufsichtsrecht/dl_iran.html",
                          base + " Iran", "13.05.2020")
                + self._hit("https://www.bafin.de/SharedDocs/Downloads/DE/Aufsichtsrecht/dl_nk.html",
                            base + " Nordkorea", "13.05.2020"))
        src = {"source_id": "bafin_search", "authority": "BaFin", "jurisdiction": "DE"}
        result = unittest.mock.Mock(status=200, text=lambda: page)
        with unittest.mock.patch("regradar.adapters.bafinsearch.FORMATS", [("verfuegung", "GENERAL_DECISION")]), \
                unittest.mock.patch("regradar.adapters.bafinsearch.http.get", return_value=(result, None)):
            docs = BafinSearchAdapter(src).discover()
        self.assertEqual(len(docs), 2)

    def test_anlage_only_interpretation_folder(self):
        from regradar.adapters.bafinsearch import BafinSearchAdapter
        ae = "https://www.bafin.de/SharedDocs/Downloads/DE/Auslegungsentscheidung/"
        page = (self._hit(ae + "dl-ae-auas-2025-gw.html",
                          "Auslegungs- und Anwendungshinweise zum Geldwäschegesetz (AuA AT)", "29.11.2024")
                + self._hit("https://www.bafin.de/SharedDocs/Downloads/DE/Formular/dl_antrag.html",
                            "Antrag auf Erlaubnis", "01.10.2024")
                + self._hit(ae + "dl_anlage3.html",
                            "Anlage 3 - Muster eines Vorratsbeschlusses", "17.09.2021")
                + self._hit(ae + "dl_vgl.html",
                            "Auslegungshilfe zum Abschirmungsgesetz - Vergleichsversion", "06.08.2020"))
        src = {"source_id": "bafin_search", "authority": "BaFin", "jurisdiction": "DE"}
        result = unittest.mock.Mock(status=200, text=lambda: page)
        with unittest.mock.patch("regradar.adapters.bafinsearch.FORMATS", [("anlage", "ADMINISTRATIVE_PRACTICE")]), \
                unittest.mock.patch("regradar.adapters.bafinsearch.http.get", return_value=(result, None)):
            docs = BafinSearchAdapter(src).discover()
        self.assertEqual([d.detail_url for d in docs], [ae + "dl-ae-auas-2025-gw.html"])

    def test_repealed_skipped(self):
        from regradar.adapters.bafinsearch import SKIP_TITLE
        self.assertTrue(SKIP_TITLE.search("Mindestanforderungen an die Sicherheit von Internetzahlungen (MaSI) – aufgehoben"))
        self.assertFalse(SKIP_TITLE.search("Rundschreiben 1/2001 - Hinweise … (teilweise aufgehoben)"))

    def test_repealed_teaser_skipped(self):
        from regradar.adapters.bafinsearch import SKIP_TEASER
        self.assertTrue(SKIP_TEASER.search("[mit Ablauf des 16.01.2025 aufgehoben] Versicherungsaufsichtliche Anforderungen an die IT (VAIT)"))
        self.assertTrue(SKIP_TEASER.search("An alle Zahlungsdienstleister Das Rundschreiben 4/2015 (BA) wurde am 04.11.2021 aufgehoben"))
        self.assertFalse(SKIP_TEASER.search("Hinweis: Abschnitt II. 2. des Rundschreibens wurde am 20.10.2010 aufgehoben"))
        self.assertFalse(SKIP_TEASER.search("Rundschreiben 4/98 (Punkt II. Nr. 2 am 7.4.2009 aufgehoben)"))

    def test_download_merges_into_single_page_of_day(self):
        from regradar.adapters.bafinsearch import BafinSearchAdapter
        page = (self._hit("https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Merkblatt/WA/mb_240910.html",
                          "Geschäftsleitung von Wertpapierinstituten: BaFin veröffentlicht Merkblatt", "11.09.2024")
                + self._hit("https://www.bafin.de/SharedDocs/Downloads/DE/Merkblatt/WA/dl_100924.html",
                            "Merkblatt 01/2024 (WA)", "11.09.2024"))
        src = {"source_id": "bafin_search", "authority": "BaFin", "jurisdiction": "DE"}
        result = unittest.mock.Mock(status=200, text=lambda: page)
        with unittest.mock.patch("regradar.adapters.bafinsearch.FORMATS", [("merkblatt", "ADMINISTRATIVE_PRACTICE")]), \
                unittest.mock.patch("regradar.adapters.bafinsearch.http.get", return_value=(result, None)):
            [d] = BafinSearchAdapter(src).discover()
        self.assertIn("/Veroeffentlichungen/", d.detail_url)

    def test_framework_rules(self):
        """Zuordnung der BaFin-Suchtreffer (Prüfung 31.10.2026)."""
        from regradar.webexport import _classify
        cases = [
            ("Allgemeinverfügung zur Neufestsetzung von Positionslimits für TTF natural gas Future", "", "mifid"),
            ("Aufsichtsmitteilung 05/2026 (WA): Inkrafttreten des Payment for Order Flow (PFOF)-Verbots in Deutschland", "", "mifid"),
            ("Konsultation 04/2026: Rundschreiben zur Übernahme der EBA-Leitlinien zu den ADC-Risikopositionen", "", "ebaadc"),
            ("Erläuternde Aussagen zur Solvabilitätsverordnung (Operationelles Risiko)", "", "crr3"),
            ("Hinweise zu einigen Auslegungsfragen zum Versicherungsvertragsgesetz (VVG)", "", "solvency"),
            ("Rundschreiben 08/2017 (VA) – Derivative Finanzinstrumente und strukturierte Produkte", "", "solvency"),
            ("Rundschreiben 4/2010 (WA) - MaComp", "", "macomp"),
            ("Merkblatt zur Eignung von Geschäftsleitern nach dem KAGB", "", "fitproper"),
            ("Merkblatt Zulassungsanforderungen bzgl. ART und EMT nach MiCAR", "", "mica"),
            ("Konsultation 09/2026 – Entwurf einer Verordnung zur Änderung der Immobiliar-Darlehensvergabe-Sachkundeverordnung", "", "mcd"),
            ("Konsultation 20/2021: Entwurf für ein Rundschreiben N/2021(BA)",
             "zu weiteren Anforderungen an eigene LGD-Schätzungen — Thema: Eigenmittel", "ebairb"),
            ("Steuerbescheinigungen: BaFin erwartet Ausstellung bis Ende Juni des Folgejahres", "", None),
            ("Freistellung des E-Geld-Produkts „EDEKA-Gutscheinkarte“ der paybox Bank AG", "", None),
        ]
        for title, summary, expected in cases:
            self.assertEqual(_classify("{} {}".format(title, summary), source_id="bafin_search", title=title),
                             expected, title)

    def test_bausparkassen_framework(self):
        """Rahmenwerk bspkg (31.10.2026): BaFin-Suche und andere Quellen."""
        from regradar.webexport import _classify
        for title in ("Allgemeinverfügung bezüglich des kollektiven Lageberichts von Bausparkassen",
                      "Tarifgenehmigung gem. § 9 Abs. 1 BSpKG"):
            self.assertEqual(_classify(title, source_id="bafin_search", title=title), "bspkg")
        title = "Verordnung zur Änderung der Bausparkassen-Verordnung"
        self.assertEqual(_classify(title, source_id="bgbl", title=title), "bspkg")


class SwissSources(unittest.TestCase):
    """Schweizer Quellen (Welle 10, 28.11.2026): Parser mit kleinen Fixtures
    und Zuordnung auf die ch*-Rahmenwerke."""

    def test_finma_dokumentenliste(self):
        from regradar.adapters.ch import parse_finma_items
        payload = {"Items": [
            {"Title": "2026/01 FINMA-Rundschreiben \"Naturbezogene Finanzrisiken\" (12.12.2024)",
             "Description": "Management der klima- und weiteren naturbezogenen Finanzrisiken",
             "Link": "/de/~/media/finma/dokumente/dokumentencenter/myfinma/rundschreiben/finma-rs-2026-01.pdf?sc_lang=de&hash=3C48",
             "Date": "12.12.2024"},
            {"Title": "FINMA-Aufsichtsmitteilung 07/2026", "Description": "Zweistufige Aufsicht über Vermögensverwalter",
             "Link": "/de/~/media/finma/x/20261119-finma-aufsichtsmitteilung-07-2026.pdf?sc_lang=de&hash=91", "Date": "19.11.2026"},
            {"Title": "ohne Datum", "Link": "/de/x.pdf", "Date": ""},
        ]}
        docs = parse_finma_items(payload, "CIRCULAR", "finma_docs", "FINMA")
        self.assertEqual(len(docs), 2)
        # Hash-Parameter entfallen: kuratierte Einträge in data.ts führen die URL ohne Query.
        self.assertEqual(docs[0].detail_url,
                         "https://www.finma.ch/de/~/media/finma/dokumente/dokumentencenter/myfinma/rundschreiben/finma-rs-2026-01.pdf")
        self.assertEqual(docs[0].publication_date, "2024-12-12")
        self.assertEqual(docs[0].extra["reference"], "RS 2026/01")
        self.assertEqual(docs[0].jurisdiction, "CH")
        self.assertTrue(docs[1].title.startswith("FINMA-Aufsichtsmitteilung 07/2026: Zweistufige"))

    def test_review_befunde_zuordnung(self):
        """Review 28.11.2026: Fedlex-Kurzname mit Doppelpunkt, zu breite Drop-Wörter,
        Mischteaser Banken und Versicherungen."""
        from regradar import webexport as w
        c = lambda t, src="finma": w._classify(t, source_id=src)  # noqa: E731
        self.assertEqual(c("TJPG: neue Fassung gilt ab 1.1.2027", "fedlex"), "chgwg")
        self.assertEqual(c("ISG: neue Fassung gilt ab 1.4.2025", "fedlex"), "chict")
        self.assertEqual(c("FINMA Rundschreiben 2026/3: Die ausgewählte Methode zum Steuern von Risiken. Eigenmittel Banken"), "chbankrs")
        self.assertEqual(c("FINMA beaufsichtigt Banken und Versicherungen: Eigenmittel Zinsrisiken"), "chbankrs")
        self.assertIsNone(c("Neuer Direktor gewählt zum Leiter Asset Management"))

    def test_finma_anhoerungen_html(self):
        from regradar.adapters.ch import parse_finma_anhoerungen
        page = ('<div class="document-teaser-box"><a class="document-teaser-box-title" title="x" '
                'href="/de/~/media/finma/a/20261104-rs19-02.pdf?sc_lang=de&amp;hash=1">Entwurf: Revision des FINMA-Rundschreibens 2019/2</a>'
                '<span>Zuletzt geändert: 04.11.2026</span></div>'
                '<div class="document-teaser-box"><a class="document-teaser-box-title" '
                'href="/de/~/media/finma/a/erlaeuterung.pdf">Erl&#228;uterungsbericht</a><span>Zuletzt geändert: 04.11.2026</span></div>')
        items = parse_finma_anhoerungen(page)
        self.assertEqual(len(items), 1)   # Erläuterungsbericht ist kein eigener Eintrag
        self.assertEqual(items[0]["date"], "2026-11-04")
        self.assertNotIn("?", items[0]["url"])

    def test_finma_feed_ausschluss(self):
        from regradar.registry import RSS_LINK_EXCLUDE
        rx = re.compile(RSS_LINK_EXCLUDE["finma"])
        self.assertTrue(rx.search("https://www.finma.ch/de/news/2026/11/20261123-sr-946-231-08/"))
        self.assertTrue(rx.search("https://www.finma.ch/de/news/2026/09/aktualisierte-sanktionsmeldung_isil/"))
        self.assertTrue(rx.search("https://www.finma.ch/de/news/older/20261118-rede-marlene-amstad-x/"))
        self.assertFalse(rx.search("https://www.finma.ch/de/news/2026/11/20261106-sanktionen-russland-belarus/"))
        self.assertFalse(rx.search("https://www.finma.ch/de/news/2026/11/20261110-mm-gwv-finma/"))

    def test_news_service_bund(self):
        from regradar.adapters.ch import parse_nsb
        xml = """<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>Ukraine: Der Bundesrat setzt das 21. Sanktionspaket um</title><link>https://www.admin.ch/de/newnsb/KsmEWk4E-bHM</link>
          <description>Sanktionen</description><pubDate>2026-11-04</pubDate><author>Der Schweizerische Bundesrat</author></item>
        <item><title>Öffentliche Warnung: Falsches Verbrauchsdatum bei Coop</title><link>https://www.admin.ch/de/newnsb/f8O15</link>
          <description>Rückruf</description><pubDate>2026-11-27</pubDate><author>BLV</author></item>
        <item><title>Tourismus Forum Schweiz 2026</title><link>https://www.admin.ch/de/newnsb/zzz</link>
          <description>Finanzmarkt</description><pubDate>2026-11-26</pubDate><author>SECO</author></item>
        <item><title>Dritter Bericht zu Geldwäscherei</title><link>https://www.admin.ch/de/newnsb/Amio6</link>
          <description>x</description><pubDate>2026-10-14</pubDate><author>EFD</author></item>
        </channel></rss>""".encode()
        docs = parse_nsb(xml, "ch_admin")
        self.assertEqual([d.external_id for d in docs], ["KsmEWk4E-bHM", "Amio6"])
        self.assertEqual(docs[0].publication_date, "2026-11-04")
        self.assertEqual(docs[0].jurisdiction, "CH")

    def test_six_regulatory_communications(self):
        from regradar.adapters.ch import parse_six
        payload = {"results": [
            {"title": "Mitteilung des Regulatory Board Nr. 2/2026", "description": "Anpassung Richtlinie Ad hoc-Publizität",
             "url": "https://www.ser-ag.com/dam/downloads/regulation/listing/communiques-regulatory-board/com202602-de.pdf",
             "publicationDate": 1790855580000, "abbreviation": "COM202602"},
            {"title": "Dekotierung Leclanché SA, Yverdon-les-Bains", "url": "https://www.ser-ag.com/x.html",
             "publicationDate": 1792101600000},
        ]}
        docs = parse_six(payload, "SUPERVISORY_STATEMENT", "six_regulation", "SIX Exchange Regulation")
        self.assertEqual(len(docs), 1)   # Dekotierung eines Emittenten = Einzelfall
        self.assertEqual(docs[0].external_id, "COM202602")
        self.assertEqual(docs[0].publication_date, "2026-10-01")
        self.assertIn("Ad hoc-Publizität", docs[0].title)

    def test_oak_karten(self):
        from regradar.adapters.ch import parse_oak
        page = ('<div><h3>Mindestanforderungen für Rechtsgeschäfte der Vorsorgeeinrichtung</h3>'
                '<p>W – 01/2026</p><p>Erstversion</p><p>22.04.2026</p>'
                '<a href="/de/weisungen-w-01-2026">Mehr über «Mindestanforderungen»</a></div>')
        items = parse_oak(page)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["ref"], "W – 01/2026")
        self.assertEqual(items[0]["date"], "2026-04-22")
        self.assertEqual(items[0]["href"], "/de/weisungen-w-01-2026")

    def test_amas_medienmitteilung(self):
        from regradar.adapters.ch import parse_amas
        page = ('<h3>AMAS wächst weiter</h3><p><strong>Basel, 19. November 2026 – Die AMAS verzeichnet fünf Neumitglieder.</strong></p>')
        items = parse_amas(page)
        self.assertEqual(items[0]["date"], "2026-11-19")
        self.assertEqual(items[0]["title"], "AMAS wächst weiter")

    def test_fedlex_fassungen(self):
        from regradar.adapters.ch import parse_fedlex
        payload = {"results": {"bindings": [{
            "work": {"value": "https://fedlex.data.admin.ch/eli/cc/2019/758"},
            "c": {"value": "https://fedlex.data.admin.ch/eli/cc/2019/758/20261001"},
            "app": {"value": "2026-10-01"}, "created": {"value": "2026-06-19T09:04:56"},
            "pubdate": {"value": "2026-06-18"}}]}}
        docs = parse_fedlex(payload, "fedlex", "Fedlex")
        self.assertEqual(docs[0].title, "FIDLEG (SR 950.1): neue Fassung gilt ab 1.10.2026")
        self.assertEqual(docs[0].external_id, "2019/758/20261001")
        self.assertEqual(docs[0].publication_date, "2026-06-18")
        self.assertEqual(docs[0].extra["reference"], "SR 950.1")

    def test_fedlex_erlass_liste_ohne_sanktionslisten(self):
        """Ukraine-/Belarus-Verordnung erzeugen mit jeder Listenänderung eine Fassung."""
        from regradar.adapters.ch import FEDLEX_ACTS
        self.assertNotIn("2022/151", FEDLEX_ACTS)
        self.assertNotIn("2022/172", FEDLEX_ACTS)

    def test_zuordnung_finma_und_bund(self):
        from regradar.webexport import _classify
        cases = [
            ("FINMA verabschiedet teilrevidiertes Rundschreiben 2016/7 \"Video- und Online-Identifizierung\"", "finma", "chident"),
            ("FINMA veröffentlicht die teilrevidierte Geldwäschereiverordnung-FINMA", "finma", "chgwg"),
            ("FINMA eröffnet Anhörung zum teilrevidierten Rundschreiben 2019/2 «Zinsrisiken – Banken»", "finma", "chbankrs"),
            ("FINMA eröffnet Anhörung zum teilrevidierten Rundschreiben 2017/6 «Direktübermittlung»", "finma", "chfinmag"),
            ("FINMA-Aufsichtsmitteilung 05/2026: Quantum Computing", "finma_docs", "chict"),
            ("FINMA-Aufsichtsmitteilung 01/2026: Verwahrung von kryptobasierten Vermögenswerten", "finma_docs", "chcrypto"),
            ("FINMA-Aufsichtsmitteilung 07/2026: Aufsicht über die Vermögensverwalter und Trustees", "finma_docs", "chfidleg"),
            # Stellungnahme der Aufsicht zu laufendem Verfahren: kein Update (QS 30.11.2026).
            ("FINMA begrüsst die Vernehmlassungsvorlagen des Bundesrates zum Gesetzespaket zur Stärkung des TBTF-Dispositivs", "finma", None),
            ("Sanktionen: Russland und Belarus", "finma", "chsanktion"),
            ("Ukraine: Der Bundesrat setzt das 21. Sanktionspaket um", "ch_admin", "chsanktion"),
            ("Der Bundesrat beschliesst eine Anhebung des Mindestzinssatzes auf 2%", "ch_admin", "chbvg"),
            ("Transparenzregister nimmt den Betrieb auf", "ch_admin", "chgwg"),
            ("OAK BV Weisung W 01/2026 (Erstversion): Mindestanforderungen für Rechtsgeschäfte", "oak_bv", "chbvg"),
            ("Mitteilung des Regulatory Board Nr. 2/2026: Anpassung Richtlinie Ad hoc-Publizität", "six_regulation", "chsix"),
            ("GwG (SR 955.0): neue Fassung gilt ab 1.10.2026 Konsolidierte Fassung von GwG", "fedlex", "chgwg"),
            ("BVV 2 (SR 831.441.1): neue Fassung gilt ab 1.1.2027", "fedlex", "chbvg"),
            ("LiqV (SR 952.06): neue Fassung gilt ab 1.1.2027", "fedlex", "chbankrs"),
            ("RVV-FINMA (SR 952.034.1): neue Fassung gilt ab 1.1.2027", "fedlex", "chbankrs"),
            ("InsV-FINMA (SR 952.05): neue Fassung gilt ab 1.1.2027", "fedlex", "chbankrs"),
            ("FINIV-FINMA (SR 954.111): neue Fassung gilt ab 1.1.2027", "fedlex", "chfidleg"),
            ("FinfraV-FINMA (SR 958.111): neue Fassung gilt ab 1.1.2027", "fedlex", "chsix"),
            ("AVO-FINMA (SR 961.011.1): neue Fassung gilt ab 1.1.2027", "fedlex", "chvag"),
            ("KKV-FINMA (SR 951.312): neue Fassung gilt ab 1.1.2027", "fedlex", "chkag"),
            ("Aufsichtsprüfverordnung FINMA (SR 956.161.1): neue Fassung gilt ab 1.1.2027", "fedlex", "chfinmag"),
        ]
        for title, src, expected in cases:
            self.assertEqual(_classify(title, source_id=src, title=title), expected, title)

    def test_einzelfaelle_und_fachfremdes_entfallen(self):
        from regradar.webexport import _classify
        for title, src in [
            ("FINMA schliesst Enforcementverfahren gegen Julius Bär ab", "finma"),
            ("FINMA-Geschäftsleitung: Alexandra Karg verlässt die FINMA", "finma"),
            ("FINMA beurteilt die Krisenvorbereitung der UBS", "finma"),
            ("FINMA genehmigt ersten Schweizer Bitcoin-ETF", "finma"),
            ("Aktualisierte Sanktionsmeldung: Taliban", "finma"),
            ("Bundesrat genehmigt Partnerstaaten für den automatischen Informationsaustausch über Kryptowerte", "ch_admin"),
            ("Cyberangriff auf Softwarelieferanten: Publica lässt Umgang mit Personendaten prüfen", "ch_admin"),
            ("Dekotierung Leclanché SA", "six_regulation"),
            ("AMAS wächst weiter und stärkt mit Apollo und Blackstone ihre Kompetenz", "amas"),
            ("Prämienwachstum der Krankenversicherung", "ch_admin"),
        ]:
            self.assertIsNone(_classify(title, source_id=src, title=title), title)

    def test_schweizer_quellen_sind_exklusiv(self):
        """Kein Rückfall auf EU-Rahmenwerke: ein FINMA-Text mit DORA-Stichwort bleibt Schweizer Recht."""
        from regradar.webexport import _classify, EXCLUSIVE_SOURCES, CURATED_DEDUP_SOURCES, CH_SOURCES
        self.assertTrue(CH_SOURCES <= EXCLUSIVE_SOURCES)
        self.assertTrue(CH_SOURCES <= CURATED_DEDUP_SOURCES)    # kuratierte URLs aus data.ts unterdrücken
        self.assertIsNone(_classify("EU Verordnung DORA und MiCA im Überblick", source_id="finma"))

    def test_scope_schweiz_ohne_deutschlandbezug(self):
        from regradar.scope import apply_guards
        fws = {"chgwg": {"id": "chgwg", "jur": "CH"}, "gwg": {"id": "gwg", "jur": "DE"}}
        out = apply_guards({"art": "institute", "adressaten": [{"alle": ["ki", "taetig_de"]}]}, "chgwg", fws, set(), "finma.ch")
        self.assertNotIn("taetig_de", out["adressaten"][0]["alle"])
        self.assertIn("ki", out["adressaten"][0]["alle"])
        # Deutsches Recht verlangt weiter den Deutschland-Bezug.
        de = apply_guards({"art": "institute", "adressaten": [{"alle": ["ki"]}]}, "gwg", fws, set(), "bafin.de")
        self.assertIn("taetig_de", de["adressaten"][0]["alle"])

    def test_llm_prompt_schweiz(self):
        from regradar.llmfilter import SYSTEM_PROMPT
        self.assertIn("[CH]", SYSTEM_PROMPT)


class UkSources(unittest.TestCase):
    """Britische Quellen (30.11.2026): Parser, Zuordnung an echten Titeln, Trennung von EU/DE."""

    def test_dates(self):
        from regradar.adapters.uk import parse_date
        for value in ("Monday, November 30, 2026 - 17:00", "Monday 30 November 2026", "30 November 2026",
                      "30/11/2026", "Mon, 30 Nov 2026 09:30:00 Z", "2026-11-30T09:30:25+00:00"):
            self.assertEqual(parse_date(value), "2026-11-30", value)
        self.assertIsNone(parse_date("soon"))

    def test_feeds_rss_and_atom(self):
        from regradar.adapters.uk import parse_feed
        rss = (b"<rss><channel><item><title>PS26/25: Rules</title><link>https://x/a</link>"
               b"<description>d</description><category>Policy statements</category>"
               b"<pubDate>Wednesday, November 25, 2026 - 10:00</pubDate></item></channel></rss>")
        atom = (b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>The Libya (Sanctions) Regulations 2026</title>'
                b'<link rel="self" href="http://www.legislation.gov.uk/id/uksi/2026/1"/>'
                b'<link href="http://www.legislation.gov.uk/uksi/2026/1/made"/>'
                b'<link rel="alternate" type="application/pdf" href="http://x/data.pdf"/>'
                b'<published>2026-11-26T10:00:00Z</published><summary>s</summary></entry></feed>')
        self.assertEqual(parse_feed(rss)[0]["date"], "2026-11-25")
        self.assertEqual(parse_feed(atom)[0]["link"], "http://www.legislation.gov.uk/uksi/2026/1/made")

    def test_adapter_prefilters(self):
        from regradar.adapters.uk import FcaAdapter, LegislationUkAdapter, fca_docs, legislation_docs
        row = {"source_id": "uk_fca", "authority": "FCA"}
        item = {"title": "T", "link": "https://www.fca.org.uk/news/speeches/x", "summary": "", "date": "2026-11-25",
                "category": "Speeches"}
        self.assertEqual(fca_docs(FcaAdapter(row), [item]), [])
        leg = LegislationUkAdapter({"source_id": "uk_legislation", "authority": "legislation.gov.uk"})
        docs = legislation_docs(leg, [
            {"title": "The Aviation Security (Smaller Aerodromes) Order 2026", "link": "http://x/1",
             "summary": "", "date": "2026-11-30"},
            {"title": "The Libya (Sanctions) (EU Exit) (Amendment) Regulations 2026",
             "link": "http://www.legislation.gov.uk/id/uksi/2026/2", "summary": "", "date": "2026-11-26"}],
            "REGULATION")
        self.assertEqual([(d.jurisdiction, d.detail_url) for d in docs],
                         [("UK", "https://www.legislation.gov.uk/uksi/2026/2")])

    def test_html_lists(self):
        from regradar.adapters.uk import parse_frc, parse_psr, parse_tpr, parse_ico_page, ico_candidates
        psr = ('<a class="m-publications__card" href="/publications/consultations/cp263-x/" title="t">'
               '<h3 class="m-publications__heading">CP26/3 - Access</h3><p class="m-publications__date">15/10/2026</p></a>'
               '<a href="/news-and-updates/latest-news/news/y/" class="m-grid__container" title="Read article">'
               '<h3 class="m-grid__heading">Fraud &#xA3;</h3><time datetime="09/07/2026" class="d">09/07/2026</time></a>')
        self.assertEqual([i["date"] for i in parse_psr(psr)], ["2026-10-15", "2026-07-09"])
        tpr = ('<a class="govuk-link" href="/en/media-hub/press-releases/2026-press-releases/db">TPR consults</a>\n</dt>'
               '<dd><div class="item-date-time"><span>\n Thursday 26 November 2026\n </span></div></dd>')
        self.assertEqual(parse_tpr(tpr)[0]["date"], "2026-11-26")
        frc = ('<div class="search__results-item-content"><a href="/news-and-events/news/2026/11/a/" '
               'class="search__results-item-title">UK Stewardship Code</a>'
               '<p class="search__results-item-metadata"> 10 November 2026 </p></div>')
        self.assertEqual(parse_frc(frc)[0]["date"], "2026-11-10")
        base = "https://ico.org.uk/about-the-ico/media-centre/news-and-blogs/"
        xml = "".join("<loc>{}{}/</loc>".format(base, p) for p in (
            "2026/11/guidance-for-banks-on-data-sharing", "2026/11/home-office-reprimanded",
            "2026/09/old-banks-item"))
        self.assertEqual(ico_candidates(xml, "2026-10-15"), [base + "2026/11/guidance-for-banks-on-data-sharing/"])
        page = '<h1 class="x">Title</h1><ul><li><span>Date</span> <strong class="y">24 November 2026</strong></li></ul>'
        self.assertEqual(parse_ico_page(page)["date"], "2026-11-24")

    def test_supreme_court_case_page(self):
        from regradar.adapters.uk import parse_uksc_case, uksc_case_paths
        page = ('<h1 id="case-title" class="a">A (Appellant) v B Bank (Respondent)</h1>'
                '<p id="judgment-date" class="p">28 October 2026</p>'
                '<p id="neutral-citation-number" class="p">[2026] UKSC 36</p><p id="issue" class="p">Is it?</p>'
                '<a href="https://supremecourt.uk/uploads/uksc_2025_0034_press_summary_1.pdf">x</a>')
        case = parse_uksc_case(page)
        self.assertEqual((case["date"], case["citation"], case["issue"]), ("2026-10-28", "[2026] UKSC 36", "Is it?"))
        self.assertIn("press_summary", case["press"])
        self.assertEqual(uksc_case_paths('<a href="/cases/uksc-2025-0119">'), ["/cases/uksc-2025-0119"])

    def check(self, cases):
        from regradar.webexport import _classify
        for title, source, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(_classify(title, title=title, source_id=source), expected)

    def test_mapping_real_titles(self):
        self.check([
            ("PS21/26 – Reforms to securitisation requirements", "uk_boe", "uksecuritisation"),
            ("PS20/26 – Amendments to the Large Exposures Framework – Part 2", "uk_boe", "uklargeexp"),
            ("2026 Other Systemically Important Institutions (O-SIIs) buffer rates", "uk_boe", "ukicaap"),
            ("CP17/26 and GC26/9 – Cyber risk and resilience management", "uk_boe", "ukcyber"),
            ("Near-final Statement of Policy: The Bank of England’s approach to permissions in relation to CCP rules "
             "(disclosure, outsourcing)", "uk_boe", "ukccp"),
            ("DP2/26 – Credit Unions: Supporting sustainable growth and resilience", "uk_boe", "ukcreditunion"),
            ("PS26/23: Client categorisation and conflicts of interest", "uk_fca", "ukcobs"),
            ("PS26/24: Simplifying the financial promotions rules for consumer credit", "uk_fca", "ukconsumercredit"),
            ("DP26/4: Reforming the UK benchmarks regime", "uk_fca", "ukbmr"),
            ("Motor finance compensation scheme calculation", "uk_fca", "ukmotorfinance"),
            ("Review of the Investment Firms Prudential Regime (IFPR)", "uk_fca", "ukmifidpru"),
            ("Call for input: Reforming the Disclosure and Transparency Rules sourcebook", "uk_fca", "uklisting"),
            ("The Financial Services and Markets Act 2000 (Cryptoassets) (Miscellaneous Amendments) Regulations 2026",
             "uk_legislation", "ukcrypto"),
            ("The Pension Schemes Act 2026 (Commencement No. 2 and Transitional Provisions) Regulations 2026",
             "uk_legislation", "ukpsa2026"),
            ("The Data (Use and Access) Act 2025 (Commencement No. 10) Regulations 2026", "uk_legislation", "ukgdpr"),
            ("The Libya (Sanctions) (EU Exit) (Amendment) Regulations 2026", "uk_legislation", "uksanctions"),
            ("The Collective Investment Schemes (Amendment etc.) (EU Exit) (Amendment) Regulations 2026",
             "uk_legislation", "ukcoll"),
            ("Government commits to safeguard face-to-face banking", "uk_hmt", "ukcash"),
            ("OFSI General Licence INT/2026/11404204", "uk_ofsi", "uksanctions"),
            ("PS26/2 Specific Direction 17 (Confirmation of Payee) - Removing the expiry date", "uk_psr", "ukcop"),
            ("TPR launches consultation on DB surplus guidance", "uk_tpr", "ukpensions"),
            ("Value of UK Corporate Governance Code flexibility highlighted in latest reporting review",
             "uk_frc", "ukcgc"),
        ])

    def test_drops_individual_cases_warnings_people_events_tax(self):
        self.check([(t, s, None) for t, s in (
            ("Bank Sepah International Plc intention to enter administration", "uk_fca"),
            ("Kandoo Car Credit Ltd enters administration", "uk_fca"),
            ("FCA charges individual with money laundering", "uk_fca"),
            ("FCA fines Example Bank plc £10m for anti-money laundering failings", "uk_fca"),
            ("Geordie Shore star and illegal finfluencer sentenced for promoting high-risk investments", "uk_fca"),
            ("Check the firm before you invest, FCA warns, as AI scams rise", "uk_fca"),
            ("CP26/41: Regulatory fees and levies: policy proposals for 2027/28", "uk_fca"),
            ("Daniel E. Pinto appointed to the Bank of England’s Financial Policy Committee", "uk_boe"),
            ("Government reappoints AI Champions to drive next phase of AI in financial services", "uk_hmt"),
            ("HM Treasury Market Engagement Group summary minutes – November 2026", "uk_hmt"),
            ("The Bank Levy (Definitions and Amendments) Regulations 2026", "uk_legislation"),
            ("The Proceeds of Crime Act 2002 (References to Financial Investigators) (Amendment) Order 2026",
             "uk_legislation"),
            ("The State Pension Revaluation for Transitional Pensions Order 2026", "uk_legislation"),
            ("UK Financial Sanctions FAQs", "uk_ofsi"),
            ("Financial sanctions notice: Russia", "uk_ofsi"),
            ("FRC publishes 2027 UK and Irish digital reporting taxonomies", "uk_frc"),
        )])

    def test_uk_and_other_jurisdictions_stay_apart(self):
        from regradar import webexport as w, ukrules
        from regradar.courts import frameworks
        uk_ids = set(frameworks("UK"))
        targets = {fw for fw, _ in ukrules.RULES + ukrules.LEGISLATION_FALLBACK} | {
            d for _, d in ukrules.NARROW.values() if d}
        self.assertEqual(targets - uk_ids, set())
        self.assertEqual(uk_ids - targets, set())     # jedes Rahmenwerk hat eine Regel
        others = {fw for rules in list(w.SOURCE_RULES.values()) + [w.FRAMEWORK_RULES, w.TITLE_RULES]
                  for fw, _ in rules}
        self.assertEqual(others & uk_ids, set())
        # DORA-Titel aus UK-Quelle fällt nie in ein EU-Rahmenwerk, und umgekehrt.
        self.check([("DORA: critical ICT third-party providers", "uk_fca", None),
                    ("MiCA: crypto-asset service providers", "uk_fca", "ukcrypto")])
        self.assertNotIn(w._classify("Reforms to securitisation requirements", source_id="eba"), uk_ids)
        self.assertTrue(ukrules.SOURCES <= w.EXCLUSIVE_SOURCES)
        self.assertTrue(ukrules.SOURCES <= w.CURATED_DEDUP_SOURCES)
        self.assertFalse(ukrules.SOURCES & w.SHOW_ALL_SOURCES)

    def test_curated_urls_match_all_views_of_an_act(self):
        from regradar.ukrules import url_key
        keys = {url_key(u) for u in (
            "https://www.legislation.gov.uk/uksi/2026/682/made",
            "http://www.legislation.gov.uk/id/uksi/2026/682",
            "https://www.legislation.gov.uk/uksi/2026/682/contents/made")}
        self.assertEqual(keys, {"legislation.gov.uk/uksi/2026/682"})
        self.assertNotEqual(url_key("https://www.fca.org.uk/a/made"), url_key("https://www.fca.org.uk/a"))

    def test_court_without_framework_is_not_shown(self):
        from regradar.courts import SOURCES, parse
        got = parse('{"1": {"relevant": true, "framework": "sonstige", "title": "t"},'
                    ' "2": {"relevant": true, "framework": "ukfsma", "title": "t"}}', [1, 2], {"ukfsma": "FSMA"}, "")
        self.assertEqual((got[1]["relevant"], got[2]["relevant"]), (False, True))
        self.assertIn("uk_courts", SOURCES)

    def test_registry_switch_and_llm_prompt(self):
        from regradar.adapters import ADAPTERS
        from regradar.llmfilter import FORMAT, SYSTEM_PROMPT
        from regradar.registry import SOURCES, UK_ENABLED
        from regradar.ukrules import SOURCES as UK
        rows = [s for s in SOURCES if s["jurisdiction"] == "UK"]
        self.assertEqual({s["source_id"] for s in rows}, UK)
        self.assertEqual({s["enabled"] for s in rows}, {UK_ENABLED})
        self.assertTrue(all(s["adapter"] in ADAPTERS for s in rows))
        self.assertIn("[UK]", SYSTEM_PROMPT)
        self.assertEqual(FORMAT, 4)
