"""Auswahl und Zuordnung der britischen Quellen (jur "UK") zu den uk*-Rahmenwerken.

UK-Quellen werden ausschliesslich hier zugeordnet (webexport.EXCLUSIVE_SOURCES):
nie in EU- oder DE-Rahmenwerke, nie in einen Sammelbereich. Ohne Treffer
entfällt die Meldung. Reihenfolge = Vorrang: erst Ausschlüsse, dann die engen
Regime, zuletzt die breiten Themen. Ausschlüsse prüfen nur den Titel (Teaser
echter Meldungen erwähnen Reden, Treffen oder Warnungen nebenbei); zugeordnet
wird zuerst nach dem Titel, erst ohne Treffer nach dem Teaser.
"""
import re
from typing import Optional
from urllib.parse import urlparse

# ------------------------------------------------ Vorfilter der Adapter (breit)

# legislation.gov.uk meldet alle Rechtsakte (Strassensperren, Luftfahrt …):
# nur Titel mit Finanzbezug gelangen in die Datenbank.
LEGISLATION_PREFILTER = re.compile(
    r"(?i)financial|\bbank(s|ing)?\b(?!.{0,10}holiday)|building societ|credit union|consumer credit|"
    r"payment|electronic money|money laundering|proceeds of crime|sanctions|insur|pension|"
    r"securitisation|securities|invest|benchmark|prospectus|short selling|capital requirements|resolution|"
    r"central counterpart|derivative|crypto|data protection|data \(use and access\)|"
    r"privacy and electronic|economic crime|bribery|ring-fenc|risk transformation|"
    r"mortgage|collective investment|open-ended|money market|over the counter|"
    r"cyber security and resilience|network and information systems|public interest disclosure|"
    r"transparency of|packaged retail|consumer composite")

# HM Treasury verantwortet auch Haushalt, Steuern und Wirtschaftspolitik.
HMT_PREFILTER = re.compile(
    r"(?i)financial (services|promotion|market|sanction|regulat|conduct)|\bfca\b|\bpra\b|\bfsma\b|"
    r"bank(s|ing)\b|building societ|credit union|consumer credit|buy now pay later|payment|"
    r"e-money|electronic money|stablecoin|crypto|money laundering|economic crime|sanctions|"
    r"insur|solvency|pension|securitisation|benchmark|prospectus|capital markets?|"
    r"investment (firm|fund|research|management)|fund management|asset management|\baifm|"
    r"ring-fencing|resolution regime|deposit|mortgage|open banking|open finance|ombudsman|"
    r"appointed representative|senior managers|critical third part|consolidated tape|"
    r"settlement|\bt\+1\b|clearing|derivative|\bmifid|market abuse|credit rating|esg rating|"
    r"\bcca\b")

ICO_SLUG_PREFILTER = re.compile(
    r"(?i)(?<![a-z])(bank|financ|insur|credit|pension|payment|lend|loan|invest|fintech|open-banking|"
    r"fca|mortgage|debt-collect)")

# ----------------------------------------------------------------- Ausschlüsse

DROP = re.compile("|".join((
    # Einzelfälle, Enforcement gegen einzelne Firmen und Personen
    r"\bfine[sd]?\b(?!-)", r"\bfining\b", r"\bcensure[sd]?\b", r"\bbanned from\b",
    r"\b(fines? and )?bans (?!on\b|the (sale|marketing|use|promotion)\b)[\w'’.-]+ [\w'’.-]+ (and|from|for|after)\b",
    r"\bsentenc", r"\bconvict", r"\bjailed\b", r"\bcharged\b", r"\bcharges (an? )?(individual|man|woman|former|director)",
    r"\bprosecut(es|ed|ion of)\b",
    r"pleads? guilty", r"\barrest", r"confiscation order", r"(final|decision|warning|penalty) notice",
    r"enforcement (notice|action) (against|to|issued)", r"\breprimand", r"monetary penalt",
    r"\btakes? (enforcement )?action against\b", r"\baction taken against\b", r"court (orders|rules against|finds)",
    r"high court", r"wind(s|ing)?[ -]up (of )?[\w ]*(ltd|limited|plc|llp)",
    r"\b(ltd|limited|plc|llp)\b.*\b(administration|liquidat|insolven|default)",
    r"(enter(s|ed|ing)?|into|intention to enter) (special )?(administration|liquidation)",
    r"administrators? appointed", r"ceases? trading", r"\bcommences? (civil|criminal) proceedings",
    r"intention to (cancel|vary)", r"statement (on|about|regarding) [\w' &-]+ (ltd|limited|plc|llp)\b",
    r"\b(ltd|limited|plc|llp)\b.*\b(customers|redress scheme)", r"skilled person review of",
    r"solar firm|nuisance calls",
    # Warnungen
    r"\bwarn(s|ed|ing|ings)?\b", r"\bscam", r"\bclone[d]? firm", r"unauthorised firm", r"fraudsters?\b",
    r"beware",
    # Personalien
    r"\bappoint(s|ed|ment|ments)\b", r"re-?appoint", r"\bjoins (the )?(board|fca|psr|pra|bank)",
    r"steps? down", r"new (chair|chief executive|governor|deputy governor|commissioner|board member)\b",
    r"to (leave|step down|retire)\b", r"\bretire(s|ment) (of|from)\b", r"resignation",
    r"honours list", r"executive director (announce|appoint)", r"non-executive",
    # Reden, Veranstaltungen
    r"\bspeech\b", r"\blecture\b", r"webinar", r"conference\b", r"roundtable", r"workshop",
    r"\bpodcast\b", r"\bsummit\b", r"in conversation with", r"save the date", r"annual (public )?meeting",
    r"\bregistration (is )?(now )?open\b",
    # Verwaltung, Statistik, Berichte ohne Pflichtenbezug
    r"\bminutes\b", r"annual report", r"annual accounts", r"business plan", r"annual plan",
    r"statistic", r"data bulletin", r"weekly report", r"quarterly (consultation )?bulletin",
    r"regulatory digest", r"handbook notice", r"quarterly consultation(?! paper)", r"vacanc",
    r"\bsurvey (results|findings)\b", r"working paper", r"occasional paper", r"research (note|report|article)",
    r"stress test.*results", r"market share report", r"complaints data", r"\bletter(s)? between\b",
    r"exchange of letters", r"financial stability (report|in focus)", r"bank rate", r"monetary policy",
    r"asset purchase", r"\bgilts?\b", r"banknote", r"regulatory initiatives grid", r"newsletter",
    r"memorandum of understanding", r"\bmou\b",
    # Gebühren der Aufsicht
    r"\b(regulatory )?fees and levies\b", r"fees and cost recovery", r"supervision fees",
    # Steuern (Nutzerentscheidung 02.09.2026). "Consumer Duty" ist keine Abgabe.
    r"\btax(es|ation|able)?\b", r"\bhmrc\b", r"stamp duty", r"\bvat\b", r"\bexcise\b", r"\bcustoms\b",
    r"\btariffs?\b", r"national insurance contributions", r"\bbank levy\b",
    # Sanktionslisten-Pflege
    r"consolidated list", r"financial sanctions notice", r"asset freeze (notice|designation|target)",
    r"designations? (notice|update|list)", r"(added to|removed from) the .*list", r"financial sanctions targets",
    r"sanctions list (update|notice)",
    # Dauerseiten
    r"\bfaqs?\b$", r"^uk financial sanctions faqs", r"^uk sanctions list$",
)), re.IGNORECASE)

# Rechtsakte: Personal- und Behördenrecht, Steuern und Strafverfolgung ohne
# Pflichten der Institute.
LEGISLATION_DROP = re.compile(
    r"(?i)\btax|stamp duty|value added|customs|excise|national insurance|social security|"
    r"(teachers|police|firefighters|national health service|\bnhs\b|armed forces|local government|"
    r"judicial|civil service|public service)[’']?s?.{0,40}pension|"
    r"pension schemes? \((teachers|police|firefighters|nhs)|guaranteed minimum pensions increase|"
    r"pensions? increase|war pensions|financial investigators?|external requests|codes? of practice\) "
    r".{0,40}(search|seizure|detention)|search, seizure|appropriation|\bsupply and appropriation\b|"
    r"financial assistance|local authorities.*(financ|capital)|road|traffic|school|"
    r"revocation of designations")

# -------------------------------------------------------------------- Zuordnung

RULES = [
    # Kryptowerte vor Zahlungs-, Werbe- und FSMA-Regeln
    ("uktravelrule", r"travel rule"),
    ("ukcryptopromo", r"crypto\w*.{0,40}(financial )?promotion|(financial )?promotion\w*.{0,40}crypto"),
    ("ukstablecoin", r"stablecoin"),
    ("ukcrypto", r"crypto-?asset|cryptocurrenc|\bcrypto\b|qualifying crypto"),
    # Verbriefung, Ratings, Benchmarks
    ("uksecuritisation", r"securitisation"),
    ("ukesgr", r"esg ratings?"),
    ("ukcra", r"credit rating agenc|\bcra regulation\b|credit rating agencies regulations"),
    ("ukbmr", r"benchmarks?[ -](regime|regulation|administrat|reform)|\bbmr\b|\bbenchmarks regulation|"
              r"\bsonia\b|\blibor\b|critical benchmark"),
    # Zahlungsverkehr (eng vor breit)
    ("ukcop", r"confirmation of payee|specific direction 17"),
    ("ukappfraud", r"\bapp (fraud|scam|reimbursement)|authorised push payment|"
                   r"(fraud|scams?) reimbursement|reimbursement requirement|specific direction 20"),
    ("uksafeguard", r"safeguarding.{0,60}(payment|e-money|electronic money)|(payment|e-money|electronic money)"
                    r".{0,60}safeguarding|\bcass 15\b|safeguarding regime"),
    ("ukopenbank", r"open banking|open finance|smart data"),
    ("ukemr", r"electronic money|e-money"),
    ("ukpsr", r"payment services? (regulations|and electronic|firms?|institutions?|contract|termination)|"
              r"\bpsrs 2017\b|account closure|contract terminations?.{0,30}payment|"
              r"strong customer authentication|contactless"),
    ("ukcash", r"access to cash|cash access|access to (personal )?banking services|bank branch|banking hubs?|"
               r"(face-to-face|in-person) banking"),
    # Kredit
    ("ukmotorfinance", r"motor finance|discretionary commission"),
    ("ukbnpl", r"buy[ -]now[ ,-]+pay[ -]later|deferred payment credit|\bbnpl\b"),
    ("ukconsumercredit", r"consumer credit|\bconc\b|\bcca 1974\b|credit broking|high-cost credit|"
                         r"debt (advice|packager)|credit information|overdraft"),
    ("ukmortgage", r"mortgage|\bmcob\b|home finance"),
    # Versicherung und Altersvorsorge
    ("ukpsa2026", r"pension schemes act 2026"),
    ("ukgipp", r"general insurance pricing|pricing practices|\bicobs 6b\b|price walking"),
    ("ukcaptive", r"\bcaptives?\b"),
    ("ukispv", r"insurance special purpose|insurance-linked securit|risk transformation|\bispvs?\b"),
    ("ukma", r"matching adjustment"),
    ("ukinsres", r"insurer resolution|resolution regime for insurers|solvent exit.{0,40}insur|"
                 r"insur\w*.{0,60}solvent exit|policyholder protection.{0,30}insolvency"),
    ("ukinslaw", r"insurance act 2015|consumer insurance \(disclosure"),
    ("uksolvency", r"solvency (uk|ii|2)\b|insurance and reinsurance undertakings|\binsurers?’? capital|"
                   r"funded reinsurance|life insurance stress|solvency capital requirement|"
                   r"technical provisions.{0,30}insur"),
    ("ukicobs", r"\bicobs\b|\bprod 4\b|insurance distribution|insurance (claims|products?|brokers?)|"
                r"pure protection|premium finance|general insurance (value|product)|claims handling"),
    # Aufsichtsrecht Banken und Wertpapierfirmen
    ("uksddt", r"strong and simple|\bsddts?\b|small domestic deposit takers"),
    ("ukmrel", r"\bmrel\b|minimum requirement for (own funds and )?eligible liabilities"),
    ("ukringfencing", r"ring-?fenc(ing|ed bank)(?!.{0,30}buffer)"),
    ("ukfscs", r"\bfscs\b|financial services compensation scheme|depositor protection|deposit (protection|guarantee)|"
               r"policyholder protection"),
    ("ukrecovery", r"recovery plan|solvent exit"),
    ("ukresolution", r"resolution (assessment|regime|stay|planning|pack)|resolvability|bank resolution|"
                     r"banking act 2009 \((special )?resolution|bank recapitalisation|bank insolvency|"
                     r"valuation capabilities.{0,20}resolution|operational continuity in resolution"),
    ("ukliquidity", r"\blcr\b|\bnsfr\b|\bilaap\b|liquidity (coverage|requirement|risk|reporting|framework|standards)"),
    ("ukleverage", r"leverage ratio"),
    ("uklargeexp", r"large exposures?"),
    ("ukicaap", r"\bicaap\b|\bsrep\b|pillar 2|capital buffers?|countercyclical|\bo-siis?\b|\bg-siis?\b|systemic risk buffer"),
    ("ukmifidpru", r"mifidpru|\bifpr\b|investment firms?’? prudential"),
    ("ukcreditunion", r"credit unions?"),
    ("ukbuildsoc", r"building societies? (act|sourcebook|\()|\bbuilding societies\b.{0,40}(regulations|order)"),
    ("ukmodelrisk", r"model risk management|\bss1/23\b"),
    ("ukremuneration", r"remuneration|bonus(es)? (rules|deferral|cap)"),
    ("uksmcr", r"senior managers?( and|,)? ?(&)? ?certification|\bsm&cr\b|\bsmcr\b|senior managers? regime|"
               r"conduct rules.{0,20}(staff|individuals)|fit and proper"),
    ("ukwhistle", r"whistle-?blow|public interest disclosure"),
    ("ukccp", r"\bccps?\b|central counterpart"),
    # Operative Resilienz
    ("ukctp", r"critical third part"),
    ("ukincident", r"(operational )?incident (and third[ -]party )?report|material third[ -]party|"
                   r"reporting (of )?(operational )?incidents"),
    ("ukcsrb", r"cyber security and resilience (\(network|bill|act)|network and information systems"),
    ("ukcyber", r"cyber"),
    ("ukoutsourcing", r"outsourcing|third[ -]party risk management"),
    ("ukopres", r"operational resilience|important business services|impact tolerance"),
    # Nachhaltigkeit
    ("uktransition", r"transition plans?"),
    ("uksrs", r"sustainability reporting standard|\buk srs\b|\bissb\b"),
    ("uksdr", r"sustainability disclosure requirements|\bsdr\b|anti-greenwashing|greenwashing|"
              r"sustainability (investment )?labels?"),
    ("uktcfd", r"\btcfd\b|climate-related (financial )?disclosure"),
    ("ukclimate", r"climate[ -](related )?(risk|change)|\bss5/25\b|\bss3/19\b"),
    ("ukstewardship", r"stewardship code"),
    ("ukcgc", r"corporate governance code"),
    # Märkte
    ("uktxr", r"transaction reporting"),
    ("uktape", r"consolidated tape"),
    ("ukcommod", r"commodity derivative|position limits|ancillary activit"),
    ("ukt1", r"\bt\+1\b|accelerated settlement"),
    ("ukdss", r"digital securities sandbox|\bdss\b"),
    ("ukpisces", r"\bpisces\b|private intermittent securities"),
    ("ukcsd", r"\bcsdr\b|central securities depositor|settlement discipline"),
    ("uksftr", r"\bsftr\b|securities financing transaction"),
    ("ukemir", r"\bemir\b|over the counter derivative|\botc derivative|clearing obligation|trade repositor|"
               r"margin requirements for non-centrally|derivatives reporting|derivative reporting"),
    ("ukssr", r"short[ -]selling"),
    ("ukmar", r"market abuse|\buk mar\b|market watch|insider (list|dealing)"),
    ("ukprospectus", r"prospectus (regime|rules?|regulations?|requirements)|public offers? and admissions|"
                     r"\bpoatrs?\b|public offer platform"),
    ("uklisting", r"listing rules|\buklr\b|listing regime|disclosure (guidance )?and transparency rules"),
    # Fonds
    ("uktoken", r"fund tokenisation|tokenis\w+.{0,30}fund|direct[ -]to[ -]fund"),
    ("ukltaf", r"long[ -]term asset fund|\bltafs?\b"),
    ("ukofr", r"overseas funds? regime|\bofr\b|recognised (overseas )?(funds?|schemes)"),
    ("ukmmf", r"money market funds?|\bmmfs?\b"),
    ("ukvalue", r"assessment of value|value assessment"),
    ("ukcci", r"consumer composite investments?|\bccis? regime|\bpriips\b|packaged retail"),
    ("ukaifm", r"\baifms?\b|\baifmd\b|alternative investment fund"),
    ("ukcoll", r"\bcoll\b|authorised funds?|\bucits\b|open-ended investment compan|collective investment schemes?|"
               r"fund liquidity|open-ended funds?"),
    # Wohlverhalten
    ("ukcass", r"client (assets?|money)|\bcass\b|custody rules"),
    ("ukcomplaints", r"complaints?[ -](handling|reporting|rules|process)|financial ombudsman|\bdisp\b|"
                     r"redress (system|framework|rules|scheme)|mass redress"),
    ("ukconsumerduty", r"consumer duty"),
    ("ukar", r"appointed representative"),
    ("ukfinprom", r"financial promotion|finfluencer|section 21 gateway"),
    ("ukcobs", r"\bcobs\b|client categorisation|investment advice|advice guidance boundary|targeted support|"
               r"inducements?|investment research|best execution|appropriateness test"),
    ("ukmifid", r"\bmifi[rd]\b|trading venue|market structure|(post|pre)-trade transparency|"
                r"transparency (regime )?for (bonds|derivatives)|\bdea\b|algorithmic trading|"
                r"systematic internaliser"),
    ("uksysc", r"\bsysc\b|conflicts of interest"),
    # Finanzkriminalität
    ("ukmlr", r"money laundering (and terrorist financing|regulations)|\bmlrs?\b|anti[ -]money laundering|"
              r"\baml\b|customer due diligence|politically exposed"),
    ("ukpoca", r"proceeds of crime|terrorism act|suspicious activity reports?|\bsars regime\b"),
    ("uksanctions", r"\bsanctions?\b|\bofsi\b|general licen[cs]e|\bsamla\b|asset freez|oil price cap"),
    ("ukfraud", r"failure to prevent fraud"),
    ("ukbribery", r"bribery"),
    ("ukbeneficial", r"beneficial owner|companies house|register of overseas entities|"
                     r"economic crime \(transparency"),
    ("ukfcg", r"financial crime"),
    # Daten und Technik
    ("ukpecr", r"\bpecr\b|privacy and electronic communications|cookies?\b|direct marketing|"
               r"storage and access technolog"),
    ("ukai", r"artificial intelligence|\bagentic\b|\bai\b"),
    ("ukgdpr", r"\buk gdpr\b|\bgdpr\b|data protection|data \(use and access\)|personal (data|information)|"
               r"automated decision"),
    # Governance, Berichtswesen, Infrastruktur und Rahmengesetz
    ("ukreporting", r"regulatory reporting|future banking data|\bcorep\b|\bfinrep\b|banking data review|"
                    r"reporting taxonom"),
    ("ukgovernance", r"board (responsibilit|effectiveness)|\bss5/16\b|\bss5/21\b|corporate governance"),
    ("ukpsintegration", r"payment systems? regulator|\bpsr\b.{0,30}(integration|consolidat|abolish)|"
                        r"integration of the psr"),
    ("ukfmi", r"financial market infrastructure|\bfmis?\b|systemic payment system|payment systems?|"
              r"\brtgs\b|\bchaps\b|recognised (clearing|payment)"),
    ("ukcrr", r"\bcrr\b|capital requirements (regulation|directive)|basel 3\.1|\bbasel\b|own funds|"
              r"credit risk|market risk|operational risk capital|output floor|counterparty credit|"
              r"internal ratings based|\birb\b|capital framework"),
    ("ukfsma", r"financial services and markets|regulated activities|regulatory perimeter|"
               r"financial services (and markets )?(act|bill)|assimilated (eu )?law"),
]

TEASER_CHARS = 300

# Fachlich enge Quellen: nur ihre Rahmenwerke, mit Vorgabe für den Rest.
NARROW = {
    "uk_frc": ({"ukstewardship", "ukcgc"}, None),
    "uk_tpr": ({"ukpsa2026"}, "ukpensions"),
    "uk_ico": ({"ukpecr", "ukai"}, "ukgdpr"),
    "uk_ofsi": (set(), "uksanctions"),
    "uk_psr": ({"ukcop", "ukappfraud", "ukopenbank", "ukcash"}, "ukpsintegration"),
}
# Rechtsakte: Sammeltitel, die erst nach allen Regimen greifen.
LEGISLATION_FALLBACK = [
    ("ukpensions", r"(occupational|personal|stakeholder) .{0,30}pension schemes?|pensions? regulator|"
                   r"\bpension schemes act\b"),
    ("ukpsr", r"payment services"),
    ("ukfsma", r"financial services"),
]
# Reine Verbands-/Verwaltungsmeldungen der engen Quellen.
NARROW_DROP = {
    "uk_tpr": re.compile(r"(?i)\burges\b|\bfinds?\b|reminds|research|survey|blog|pledge|campaign"),
    "uk_ico": re.compile(r"(?i)investigat|statement on|joins|award|small business|age assurance|"
                         r"launches? (a )?(competition|review)|address change"),
}

SOURCES = {"uk_fca", "uk_boe", "uk_legislation", "uk_hmt", "uk_ofsi", "uk_psr", "uk_tpr",
           "uk_frc", "uk_ico", "uk_courts"}


def _match(text: str, rules: list, allowed=None) -> Optional[str]:
    for fw_id, pattern in rules:
        if (allowed is None or fw_id in allowed) and re.search(pattern, text):
            return fw_id
    return None


def classify(title: str, text: str, source_id: str) -> Optional[str]:
    """title: Originaltitel; text: Titel und Teaser. None = nicht zeigen.
    Urteile (uk_courts) ordnet regradar/courts.py zu."""
    title = title or ""
    if source_id == "uk_courts" or DROP.search(title):
        return None
    if source_id in NARROW_DROP and NARROW_DROP[source_id].search(title):
        return None
    low_title = title.lower()
    if source_id == "uk_legislation":
        if LEGISLATION_DROP.search(title):
            return None
        return _match(low_title, RULES) or _match(low_title, LEGISLATION_FALLBACK)
    if source_id in NARROW:
        allowed, default = NARROW[source_id]
        return _match(low_title, RULES, allowed) or default
    # Nur der Anfang des Teasers: Seitenauszüge streifen viele Themen.
    return _match(low_title, RULES) or _match((text or "")[:len(title) + TEASER_CHARS].lower(), RULES)


def url_key(url: str) -> str:
    """Vergleichsschlüssel gegen die kuratierten Quellen in data.ts: ohne
    Protokoll, "www.", Query, Schrägstrich und die Ansichten von
    legislation.gov.uk (/contents, /made, /enacted)."""
    p = urlparse((url or "").lower())
    host = p.netloc[4:] if p.netloc.startswith("www.") else p.netloc
    path = p.path.rstrip("/")
    if host == "legislation.gov.uk":
        path = re.sub(r"(/contents|/made|/enacted)+$", "", path.replace("/id/", "/"))
    return host + path
