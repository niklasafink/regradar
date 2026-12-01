# Regulatory Radar – Scraper

Python-Backend (nur Standardbibliothek, Python ≥ 3.9), das 26 regulatorische
Primärquellen überwacht und daraus Dokumente, Versionen und Regulatory Events
in SQLite erzeugt.

## Schnellstart

```bash
cd scraper
python3 -m regradar init          # DB anlegen, Source Registry seeden
python3 -m regradar run all       # alle Quellen crawlen
python3 -m regradar run bafin     # einzelne Quelle
python3 -m regradar run all --no-fetch   # nur Discovery, keine Inhalte
python3 -m regradar sources       # Quellen-Status
python3 -m regradar report 30     # neueste Regulatory Events
python3 -m regradar export data/export.json
python3 -m regradar big4         # Big-4-Fachbeiträge einsammeln (PwC, KPMG, Deloitte …)
python3 -m regradar export-web   # schreibt web/lib/live.json für das Frontend
python3 -m regradar gap-report   # Big4-Artikel ohne Primärquelle per Mail melden
python3 -m regradar heartbeat --dry   # Zustand für die Scraper-Überwachung anzeigen
```

## Frontend-Anbindung

`export-web` ordnet die gescrapten Dokumente per Schlüsselwort-Mapping den
Rahmenwerken der Web-App zu (`regradar/webexport.py`, `FRAMEWORK_RULES`) und
schreibt `web/lib/live.json` — nur High-Level-Felder: Datum, Typ, Titel
(Originalsprache), Behörde, ggf. Frist und der Link zur Primärquelle.
Rauschen (Anbieterwarnungen, Bußgelder, Veranstaltungen, Newsletter) wird
über die `NOISE`-Regel ausgefiltert; zusätzlich prüft ein LLM-Filter
(`regradar/llmfilter.py`, OpenRouter) jede Kandidaten-Meldung auf
regulatorische Relevanz. Dafür `OPENROUTER_API_KEY` in `scraper/.env`
eintragen (wird von der CLI automatisch geladen) oder exportieren (optional
`OPENROUTER_MODEL`, Default `google/gemini-2.5-flash-lite`); Ergebnisse
werden in der Tabelle `llm_relevance` gecacht, ohne Key läuft der Export
unverändert nur mit der Regex-Regel. Zusätzlich beurteilt ein LLM je
exportiertem Update den Impact für die Zielgruppe (`regradar/impact.py`,
Regelwerk in `scraper/IMPACT.md`, Cache `llm_impact`, optional
`OPENROUTER_IMPACT_MODEL`); das Urteil landet als Feld `imp`
(high/medium/low) in `live.json`, ohne Urteil greift im Frontend die
Dokumenttyp-Heuristik. Die App mischt die Live-Updates in die
bestehenden Zeitleisten (`web/lib/live.ts`); Aktualisierung = `run all` +
`big4` + `export-web`, danach lädt Next.js die neue JSON automatisch.

**LLM-Zusammenfassungen** (`regradar/summarize.py` + `regradar/fulltext.py`):
für jedes exportierte Update lädt der Export den Volltext der Original-Meldung
(HTML per Tag-Stripping; bei dünnen Dokumentseiten à la ESMA zusätzlich das
verlinkte PDF, PDF-Extraktion best effort über FlateDecode, Cache
`doc_fulltext`) und lässt daraus eine Zusammenfassung in bis zu 3 Absätzen
schreiben (Inhalt / Relevanz / Fristen, Titel passender Big4-Beiträge als
Kontext, Cache `llm_summary`, optional `OPENROUTER_SUMMARY_MODEL`). Die
Konstante `FORMAT` in `summarize.py` versioniert den Cache: bei
Prompt-Änderungen hochzählen, dann regeneriert der nächste Lauf alle
Zusammenfassungen. Ohne API-Key oder wenn die Extraktion nichts Brauchbares
liefert (JS-Seiten, gescannte PDFs), fällt das Update auf den bereinigten
Original-Teaser zurück.

**Big-4-Kommentare** (`regradar/big4.py`, Befehl `big4`): sammelt Fachbeiträge
von PwC (fünf WordPress-Blogs per RSS), PwC Legal (HTML-Listing), KPMG
Klardenker Financial-Services-Hub (HTML-Listing), Deloitte Legal (Sitemap
`sitemap_dl_de.xml` + og:title/description der Artikelseiten, Fetch-Budget
15/Lauf) und dem Blog „Wald vor lauter Normen" (RSS) in die Tabelle
`big4_articles`. Ein Regex-Vorfilter (dieselben `FRAMEWORK_RULES`) ordnet
jeden Artikel einem Rahmenwerk zu; beim `export-web` entscheidet dann das
LLM pro Behörden-Update, welche Artikel genau diese Meldung kommentieren
(Cache in `big4_matches`, ohne `OPENROUTER_API_KEY` keine Zuordnung). Die
Treffer landen als `adv`-Feld am Update in `live.json` und erscheinen im
Frontend auf Update- und Rahmenwerk-Detailseiten („So kommentieren die
Big 4"). EY pflegt kein scrapebares deutsches Regulatory-Angebot und fehlt
deshalb bewusst.

**Gap-Report** (`regradar/gapreport.py`, Befehl `gap-report`): meldet dem
Betreiber per Mail (Resend, max. 1×/Tag) Big4-/Kanzlei-Artikel der letzten
14 Tage, die trotz strenger LLM-Prüfung keinem gescrapten Behörden-Dokument
zuzuordnen sind — Kandidaten für neue Scraper-Quellen. Vier Stufen:
big4_matches, Relevanzfilter (Cache `big4_gap_relevance`), Abgleich gegen
Dokumente der letzten 180 Tage (im Zweifel „abgedeckt"), ohne
`OPENROUTER_API_KEY` keine Meldung. Jeder Artikel wird nur einmal gemeldet
(`big4_gap_reported`); `--force` übergeht die Tages-Sperre (`big4_gap_runs`).
Läuft am Ende von `run_hourly.sh`.

Für **DIP** (Bundestag) den frei publizierten API-Key von
[dip.bundestag.de](https://dip.bundestag.de) (Hilfe → DIP-API) setzen:

```bash
export DIP_API_KEY="..."
```

## Quellen (alle Endpunkte am 25.08.2026 live verifiziert)

| Quelle | Adapter | Zugriff |
|---|---|---|
| EUR-Lex / CELLAR | `eurlex` | SPARQL-API (`publications.europa.eu/webapi/rdf/sparql`), CELEX-IDs |
| Gesetze im Internet | `gii` | `gii-toc.xml` + Norm-XML (zip), Watchlist (`GII_WATCHLIST`, 26 Normen): u. a. KWG, GwG, WpHG, KAGB, ZAG, VAG, PfandBG, FinDAG, HinSchG, WpIG, SAG, KrZwMG, KMAG, VermAnlG, ImmoKWPLV, WpPG; §-genaue Sections |
| DIP Bundestag | `dip` | REST-API, Vorgänge „Gesetzgebung" mit Finanz-Keywords |
| Bundesgesetzblatt | `rss` | `recht.bund.de/rss/feeds/rss_bgbl-1.xml` + `rss_bgbl-2.xml` |
| Rechtsprechung im Internet | `rii` | `rii-toc.xml`, gefiltert BGH/BFH, ECLI aus Entscheidungs-XML |
| AMLA | `amla` | `sitemap.xml` → Konsultationen, RTS/ITS, News; Fristen + PDFs aus Detailseiten |
| BaFin | `rss` | 4 Feeds: Rundschreiben, Aufsicht, Maßnahmen, alle Meldungen |
| BaFin (Expertensuche) | `bafinsearch` | Servicesuche je Format (Auslegungsentscheidung, Merkblatt, Rundschreiben, Aufsichtsmitteilung, Konsultation, Verfügung), alle Seiten à 50; nur Listen-Metadaten + Teaser (Frist aus „bis zum …“), kein Seiten-Fetch; RSS-Fassung hat Vorrang (`_bafin_search_overlaps`) |
| EBA | `rss` | `rss.xml`; Digest-Items („E-mail alert") werden in Einzelpublikationen aufgelöst |
| ESMA | `rss` | `rss.xml` |
| EZB SSM | `rss` | `bankingsupervision.europa.eu/rss/press.xml` |
| Bundesbank | `rss` | Feeds 633302 (Rundschreiben) + 633288 (Themen/Fachseiten; englische Fassungen per `RSS_LINK_EXCLUDE` übersprungen); Pressefeed 633286 (Tender) nicht genutzt |
| EIOPA | `eiopa` | `sitemap.xml`, Datum aus URL-Slug (…-2026-07-14_en), Fenster 120 Tage, Detailseiten inkl. Fristen |
| SRB | `rss` | `srb.europa.eu/en/rss` |
| EuGH (curia) | `curia` | Presseliste `jcms/Jo2_7052`, cp-Nummer als ID, `<base>`-aufgelöste PDF-Links (de bevorzugt) |
| BMF | `bmf` | `sitemap.xml` gefiltert auf `/Gesetzestexte/Gesetze_Gesetzesvorhaben/`; **nur Metadaten** (Detailseiten hinter Radware-Bot-Schutz, wird nicht umgangen) |
| EU-Kommission „Have Your Say" | `hys` | JSON-API `brpapi/searchInitiatives` (7 Finanz-Suchbegriffe); Feedback-Fristen als Deadline, kein Seiten-Fetch (JS-App) |
| EBA Single Rulebook Q&A | `ebaqna` | Drupal-Liste `/single-rule-book-qa/all` (keine öffentliche JSON-API); publicId als ID, Status Final/Rejected, Rechtsakt + Topic in Summary |
| ESMA Library | `esmalib` | Drupal-Tabelle `/databases-library/esma-library` sortiert nach `created` (keine öffentliche JSON-API); Slug als ID, ESMA-Dokumentnummer als Referenz |
| BSI | `rss` | Feed Presse-/Kurzmitteilungen (`RSSNewsfeed_Presse_Veranstaltungen.xml`) — DORA/NIS2-Kontext |
| EDPB | `rss` | `edpb.europa.eu/feed/news_en` (Items ohne pubDate → first_seen als Fallback) |
| BfDI | `rss` | GSB-Feed `SiteGlobals/Functions/RSSFeed/Allgemein/rssnewsfeed.xml` |
| FIU Deutschland | `rss` | Fachmeldungen-Feed auf zoll.de; **kein Seiten-Fetch** (robots.txt Crawl-Delay 180 s) |
| ESRB | `rss` | `esrb.europa.eu/rss/press.xml` |
| BIS / Basler Ausschuss, CPMI, FSI | `bis` | Publikationslisten `bis.org/committees/{bcbs,cpmi}/publications` und `bis.org/about/fsi/publications` (Drupal-Karten mit Serien-Badge, Datum, Titel, Teaser; ID = Slug; 2 Seiten je Lauf). Der frühere RSS-Feed `doclist/bcbspubls.rss` liefert seit 09/2026 404 |
| BIS-Pressemitteilungen | `rss` | `bis.org/doclist/all_pressrels.rss` (RSS 1.0/RDF), nur Basel-/CPMI-/FSI-Meldungen (`RSS_LINK_EXCLUDE`) |
| FSB | `rss` | `fsb.org/feed/` (WordPress) |
| IOSCO | `iosco` | Liste `publications/?subsection=public_reports`, IOSCOPD-Nummer als ID; ist sie gesperrt (403 seit 30.09.2026), ersatzweise `media_room/?subsection=media_releases` (IOSCONEWS-Nummer); **nur Metadaten** (Cloudflare-Bot-Schutz wird nicht umgangen) |
| EU-Kommission / AI Office | `dsnews` | News-Liste `digital-strategy.ec.europa.eu/en/news?topic=119` (AI Act) |
| CSSF Luxemburg | `rss` | 7 typisierte Feeds `cssf.lu/en/feed/publications?content_type=…` (Rundschreiben, CSSF-Verordnungen, Communiqués, Konsultationen, FAQ, Gesetze, Großherzogliche Verordnungen); Jurisdiktion `LU`; Zuordnung zuerst gegen Lux-Rahmenwerke (`SOURCE_RULES` in webexport) |
| EU-Kommission / GD FISMA | `ecfinance` | News-Liste `finance.ec.europa.eu/finance-news_en` (ECL-Markup, 2 Seiten, Teaser aus der Liste); kein RSS vorhanden |
| EZB (Presse) | `rss` | `ecb.europa.eu/rss/press.xml` — Digitaler Euro, IReF |
| FINMA (News) | `rss` | `finma.ch/de/rss/news/` (offizieller Feed, 50 Einträge); Sanktionslisten-Meldungen und Reden per `RSS_LINK_EXCLUDE`; Jurisdiktion `CH`, Zuordnung nur über `CH_RULES` |
| FINMA (Dokumente) | `finmadocs` | Rundschreiben und Aufsichtsmitteilungen über den JSON-Aufruf der Seite (POST `finma.ch/de/api/search/getresult`, `ds`/`Order` aus `data-source`/`data-order`), laufende Anhörungen aus dem HTML; kein PDF-Abruf |
| News Service Bund | `nsb` | offizieller Bundes-RSS `newsd.admin.ch/newsd/feeds/rss?org-nr=1&start_date=…`, gefiltert auf Finanzmarkt-Stichworte (SIF, SECO, BACS, BSV, EDÖB, Bundesrat); Links `admin.ch/de/newnsb/<id>` |
| SIX Exchange Regulation | `six` | `ser-ag.com/…/regulatory-communication/…results.json` und `…/media-releases/…results.json` (JSON der Seitenkomponenten); Einzelfälle (Dekotierung, Sanktionsbescheid) entfallen |
| OAK BV | `oak` | Listen `oak-bv.admin.ch/de/weisungen` und `/de/mitteilungen` (HTML, Datum aus der Karte) |
| AMAS | `amas` | Medienmitteilungen `am-switzerland.ch/de/medien-positionen/medien/medienmitteilungen` (HTML); Zirkulare liegen im Mitgliederbereich und werden nicht abgerufen |
| Fedlex | `fedlex` | SPARQL `fedlex.data.admin.ch/sparqlendpoint` (JOLUX): neue konsolidierte Fassungen von 27 Erlassen (`FEDLEX_ACTS` in `adapters/ch.py`) |
| FCA | `ukfca` | RSS `fca.org.uk/news/rss.xml` und `/publications/rss.xml`; Reden, Blogs und Forschung entfallen; Jurisdiktion `UK`, Zuordnung aller UK-Quellen nur über `ukrules.py`; Schalter `UK_ENABLED` in `registry.py` |
| Bank of England / PRA | `ukboe` | RSS `prudential-regulation-publications`, `publications`, `news` |
| legislation.gov.uk | `uklegislation` | Atom `new/ukpga` und `new/uksi`, nur Titel mit Finanzbezug, 5 s Pause |
| GOV.UK (HM Treasury, OFSI) | `ukhmt`, `ukofsi` | Atom der GOV.UK-Suche und der OFSI-Seite |
| PSR, The Pensions Regulator, FRC | `ukpsr`, `uktpr`, `ukfrc` | HTML-Listen (kein Feed) |
| ICO | `ukico` | Sitemap plus Detailseite, nur Adressen mit Finanzbezug, 6 s Pause |
| UK Supreme Court | `uksc` | `supremecourt.uk/news/latest-judgments` und Fallseite mit Press Summary; Relevanz prüft `courts.py` |

**FATF** ist nicht angebunden: fatf-gafi.org liefert 403 auf allen Pfaden
(Cloudflare-Bot-Schutz, auch mit Browser-User-Agent) — wird nicht umgangen.

## Architektur

```
regradar/
  models.py      DiscoveredDocument, RawDocument, CanonicalDocument, Section
  db.py          SQLite-Schema (sources, crawl_runs, raw_documents,
                 documents, document_versions, document_sections,
                 regulatory_events) – PostgreSQL-migrierbar
  http.py        defensiver Client: 1,5 s/Host, Conditional GET (ETag/
                 Last-Modified), Timeout 30 s, Retry mit Backoff, fester UA
  registry.py    Source Registry Seed + RSS-Feed-Liste + GII-Watchlist
  pipeline.py    discover → fetch → raw archivieren (SHA-256) → normalize
                 → Change Detection (normalized_sha256) → Events
  adapters/      base (Interface), rss (generisch, 16 Quellen; RSS 2.0
                 + RSS 1.0/RDF), eurlex, gii, dip, rii, amla, eiopa,
                 bmf, curia, hys, ebaqna, esmalib, iosco, bis, dsnews,
                 ecfinance
  cli.py         init | sources | run | report | export | big4 | dedup |
                 export-web | gap-report | heartbeat
  health.py      Herzschlag an die Scraper-Überwachung der Website
```

Prinzipien aus dem Backend-Prompt:

- **Originale unverändert archivieren:** jeder Abruf landet mit SHA-256 unter
  `data/raw/<quelle>/`, Metadaten in `raw_documents`.
- **Zwei Change-Ebenen:** technisch (ETag/Last-Modified/raw-SHA), fachlich
  (`normalized_sha256` über Titel, Status, Daten, Volltext). Nur fachliche
  Änderungen erzeugen neue `document_versions` + `DOCUMENT_UPDATED`-Events.
- **Idempotenz:** UNIQUE(source_id, external_id); Wiederholungsläufe erzeugen
  keine Dubletten.
- **Stabile fachliche IDs:** CELEX, ECLI, GII-Slug, DIP-Vorgangs-ID,
  BaFin-/EBA-Referenzen aus Titeln; URLs nur als Fallback.
- **Höflichkeit:** max. 25 Inhalts-Fetches pro Quelle und Lauf, Rate-Limit
  pro Host, keine Umgehung von Logins/Paywalls; Verbandsquellen (LICENSED)
  sind nicht angebunden.

## Neue Quelle hinzufügen

1. Eintrag in `registry.SOURCES` (bei RSS zusätzlich `RSS_FEEDS`).
2. Falls kein RSS: Adapter-Klasse in `regradar/adapters/` mit
   `discover()` / `fetch_url()` / `normalize()` und Registrierung in
   `adapters/__init__.py`.
3. `python3 -m regradar run <source_id> --no-fetch` zum Testen.

## Überwachung und Selbstreparatur

Der Stundenlauf (`run_hourly.sh`, launchd-Agent `com.regradar.scraper`,
Log `logs/scraper.log`) läuft bewusst ohne `set -e`: Die Schritte `crawl`,
`big4`, `dedup`, `export` und `push` werden einzeln als ok/failed/skipped
erfasst, ein Absturz im Crawl blockiert den Export nicht mehr (02.–05.09.2026
hatte ein `KeyError` bei einer deaktivierten Quelle drei Tage lang jeden Lauf
abgebrochen, unbemerkt). Eine Lauf-Sperre (`data/.run.lock`) verhindert, dass
Stundenlauf und Reparatur-Agent parallel laufen.

**Herzschlag.** Am Ende jedes Laufs meldet `python3 -m regradar heartbeat`
(`regradar/health.py`) den Zustand aller Quellen (`sources`/`crawl_runs`:
letzter Erfolg, letztes Dokument, Fehler der letzten 7 Tage), der
Big4-Kanzleien und der Pipeline-Schritte an `POST /api/health/heartbeat` der
Website (`web/lib/health.ts`). Die Schritt-Stände liegen in
`data/health_steps.json`; `--dry` zeigt den Zustand nur an. Fehler beim Senden
lassen den Lauf nie scheitern.

**Bewertung und Alarm** (`web/lib/healthTypes.ts`): Eine Quelle oder ein
Schritt, der länger als 24 h nicht erfolgreich war, gilt als ausgefallen.
Für die Big4-Kanzleien zählt der letzte **Abruf mit lesbaren Einträgen**
(Tabelle `big4_status`, gepflegt von `big4.py`; Alarm-Schlüssel `big4:<Kanzlei>`),
nicht der letzte neu gefundene Artikel: Eine ruhige Kanzlei (KPMG: seit 07.07.
nichts Neues) ist kein Alarm, ein geladenes Listing ohne erkannten Artikel
(Layout geändert) oder ein toter Feed dagegen schon;
bleibt der Herzschlag selbst länger als 24 h aus, gilt die ganze Pipeline
(`pipeline`) als ausgefallen. Bewertet wird bei jedem Herzschlag und
zusätzlich von außen, damit auch ein schlafender oder abgestürzter Mac
auffällt: stündlich (Minute 17) über GitHub Actions
(`.github/workflows/health-check.yml`, `GET /api/health/check` ohne Auth,
löst höchstens alle 4 Min. eine Bewertung aus und verrät nichts) und täglich
06:30 UTC über den Vercel-Cron. Der Alarm-Zustand liegt im Redis-Hash
`health:alerts`: pro Problem eine Mail, Erinnerung alle 24 h, „wieder
OK“-Mail nach Behebung. Empfänger ist `NOTIFY_EMAIL` (Standard: Adresse des
Betreibers), Versand über Resend.

**Statusseite** `/admin/health?t=<Token>`: Der Token ist mit
`SUBSCRIBE_SECRET` signiert (eigener `act`-Wert, nicht für Abmeldungen
nutzbar) und steckt in jeder Alarm-Mail; ohne gültigen Token antwortet die
Seite mit 404. Sie zeigt Quellen, Schritte, Probleme und laufende Reparaturen
live (Daten aus `GET /api/health/repair?t=…&all=1`). „Reparieren“ legt einen
Auftrag an (`health:repair:pending`); `?repair=<id>` aus der Mail startet
ihn direkt beim Öffnen.

**Reparatur-Agent** `repair_agent.py` (launchd-Agent `com.regradar.repair`,
minütlich über `run_repair.sh`, Log `logs/repair.log`) holt offene Aufträge
(`GET /api/health/repair?pending=1`) und meldet jeden Schritt zurück, sodass
die Statusseite mitliest:

1. Zustand prüfen: Quelle bekannt und aktiv? Stundenlauf-Agent geladen
   (sonst per `launchctl bootstrap` neu laden)? Läuft gerade ein Stundenlauf
   (dann warten)?
2. Quelle erneut abrufen (`python3 -m regradar run <id>`).
3. Schlägt das fehl: Fehleranalyse und Korrekturversuch mit Claude Code
   headless (`claude -p`, nur im Verzeichnis `scraper/`, keine Commits,
   höchstens alle 6 h je Quelle; Modell über `HEALTH_CLAUDE_MODEL`, Standard
   `sonnet`), danach erneut abrufen. Geänderte Dateien bleiben uncommittet
   und werden im Ergebnis genannt.
4. Stundenlauf nachholen (`run_hourly.sh`: Crawl, Export, Push, Deploy,
   Herzschlag), damit die Website den neuen Stand zeigt.
5. Ergebnis prüfen: letzter Erfolg der Quelle jünger als der Auftrag →
   „behoben“, sonst „fehlgeschlagen“ mit Hinweis zur manuellen Prüfung.

Der Auftrag `pipeline` überspringt die Schritte 2–3.

**Auth und Konfiguration.** Gemeinsames Geheimnis Mac ↔ Vercel ist
`CRON_SECRET` aus `web/.env.local` (liegt identisch auf Vercel; `health.py`
liest es von dort nach), alternativ `HEALTH_SECRET` in `scraper/.env`.
Optional: `HEALTH_APP_URL` (Standard `https://www.regradar.de`) für Tests
gegen einen Dev-Server.

```bash
python3 -m regradar heartbeat --dry      # Zustand anzeigen, nichts senden
python3 -m regradar heartbeat            # Zustand senden (macht run_hourly.sh am Ende)
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.regradar.repair.plist
launchctl list | grep regradar           # beide Agents geladen?
tail -f logs/repair.log                  # Reparatur-Agent beobachten
```

Testmail ohne Änderung des Alarm-Zustands: `GET /api/health/check?test=1`
mit `Authorization: Bearer <CRON_SECRET>` (Antwort enthält den Link zur
Statusseite). Bekannte Grenze: launchd feuert nicht, während der Mac schläft;
in dem Fall meldet der externe Takt nach 24 h ohne Herzschlag `pipeline`.

## Nächste Ausbaustufen

- Structural Diff auf §-/Artikel-Ebene (Sections liegen bereits vor)
- LLM-Schicht für Change-Summary + Relevanzklassifikation mit Evidence
- Zielgruppen-Mapping (`SOURCE/NORM → TARGET_GROUP`) aus
  `regulatory_source_target_group_matrix.md`
- Neue Rahmenwerke im Frontend (Datenschutz/DSGVO, CSRD/ESG, eIDAS 2,
  KI-Verordnung, Verbraucherschutz), damit die Welle-4-Quellen (EDPB,
  BfDI, BSI …) im Web-Export mehr Treffer erzeugen
- FATF, falls der Cloudflare-Bot-Schutz fällt oder ein offizieller
  Feed erscheint
- PostgreSQL-Migration, Scheduler + E-Mail-Digest (Resend-Anbindung
  im Web-Teil liegt bereits vor)
