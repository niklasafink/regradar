"""Export der gescrapten Dokumente für das Next.js-Frontend.

Ordnet echte Regulatory Events per Schlüsselwort-Mapping den Rahmenwerken
der Web-App zu (web/lib/data.ts) und schreibt web/lib/live.json.
High-Level-Prinzip: nur Titel, Typ, Datum, Behörde, ggf. Frist und der
Link auf die Primärquelle – keine Volltexte.
"""
import json
import os
import re
import sqlite3
from difflib import SequenceMatcher
from typing import List, Optional, Tuple
from urllib.parse import urlparse

from . import ukrules
from .adapters.ch import fedlex_display
from .splitjur import BASE, route_updates

WEB_LIVE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "web", "lib", "live.json")

WEB_SOURCES_PATH = os.path.join(os.path.dirname(WEB_LIVE_PATH), "sources.json")

MAX_PER_FRAMEWORK = 6
# Vollexport (RADAR_FULL_EXPORT=1): keine Kappung je Rahmenwerk, einschlägige Meldungen ohne Rahmenwerk landen in
# "sonstige". Standardmäßig aus; die Radar-Anzeige bleibt dann unverändert.
FULL_EXPORT = os.environ.get("RADAR_FULL_EXPORT") == "1"
# Meldungen der letzten RECENT_DAYS Tage werden nie gekappt (Nutzerentscheidung
# 07.11.2026): Sonst verdrängen in aktiven Rahmenwerken neue Meldungen ältere,
# bevor der Wochen-Newsletter sie verschickt hat, und deren Detailseiten
# verschwinden. Die Kappung gilt nur für ältere Meldungen und zählt erst nach
# dem Entfernen von Dubletten (BaFin-Rundschreiben, Pressemitteilung + Dokument).
RECENT_DAYS = 90
# Das BIS-Rahmenwerk bündelt vier Quellen (Basler Ausschuss, CPMI, FSI,
# Pressemitteilungen); die Chronologie in data.ts endet vor dem Zeitfenster
# des Scrapers (zwei Listenseiten), daher mehr Live-Einträge als üblich.
# Luxemburg-Rahmenwerke tragen die Fassungshistorie (Archiv, Gesetze, Rundschreiben).
MAX_PER_FRAMEWORK_BY_ID = {"bcbs": 12, **{f: 400 for f in (
    "luaifm", "lulmt", "cssf18698", "cssf24856", "cssfaml", "cssfict", "cssfreport",
    "cssfmanco", "cssfdistr", "cssfesg", "cssfucits", "cssfspecial")},
    # Schweizer Rahmenwerke (Welle 10): Fassungshistorie aus Fedlex/FINMA ohne Kappung.
    **{f: 100 for f in (
    "chfidleg", "chverhalten", "chkag", "chkonsol", "chgwg", "chsanktion", "chcrypto", "chident",
    "chict", "chauslag", "chki", "chdsg", "chtbtf", "chbankrs", "chdepo", "chfinmag", "chvag",
    "chbvg", "chsix", "chnachhalt", "chsnb", "chzahlung", "chhypo", "chkkg", "chnarilo", "chbeg")},
    # UK-Rahmenwerke: kuratierte Fassungshistorie ohne Kappung.
    **{f: 100 for f in (
    "ukcrr", "uksddt", "ukicaap", "ukliquidity", "ukleverage", "uklargeexp", "ukmifidpru", "ukresolution", "ukmrel", "ukrecovery", "ukfscs", "ukringfencing", "uksmcr", "ukremuneration", "ukgovernance", "ukopres", "ukoutsourcing", "ukincident", "ukcyber", "ukctp", "ukmodelrisk", "ukclimate", "ukreporting", "ukbuildsoc", "ukcreditunion", "ukfsma", "ukar", "ukfinprom", "uksysc", "ukconsumerduty", "ukcobs", "ukmifid", "uktxr", "ukcommod", "uktape", "ukmar", "ukemir", "ukccp", "uksftr", "ukbmr", "ukprospectus", "uklisting", "ukpisces", "ukssr", "ukcsd", "ukt1", "ukdss", "ukcass", "ukcomplaints", "ukmotorfinance", "ukconsumercredit", "ukbnpl", "ukmortgage", "ukcash", "ukaifm", "ukcoll", "uktoken", "ukltaf", "ukvalue", "ukofr", "ukmmf", "ukcci", "uksolvency", "ukma", "ukispv", "ukcaptive", "ukinsres", "ukicobs", "ukgipp", "ukinslaw", "ukpensions", "ukpsa2026", "uksdr", "uktcfd", "uksrs", "uktransition", "ukesgr", "ukstewardship", "ukcgc", "ukmlr", "uktravelrule", "ukpoca", "ukfcg", "uksanctions", "ukfraud", "ukbribery", "ukbeneficial", "ukpsr", "uksafeguard", "ukemr", "ukappfraud", "ukcop", "ukpsintegration", "ukfmi", "ukopenbank", "ukcrypto", "ukstablecoin", "ukcryptopromo", "ukgdpr", "ukpecr", "ukai", "ukcsrb", "ukwhistle", "uksecuritisation", "ukcra")}}

# Reihenfolge wichtig: spezifische Regime vor generischen prüfen.
FRAMEWORK_RULES = [
    # QA-Prüfung 14.10.2026: Texte, die generische Muster eines Kind-Rahmenwerks
    # treffen, inhaltlich aber zu einem anderen Regime gehören.
    # - EBA-Leitlinien zu Drittparteienrisiken (Nachfolger der Auslagerungs-
    #   Leitlinien) nennen DORA nur zur Abgrenzung; sie sind kein DORA-Update.
    ("outsourcing", r"guidelines on (the )?management of third.party risk|"
                    r"final guidelines on (the )?management of third.party|"
                    r"leitlinien[\s\S]{0,40}management von drittparteienrisiken"),
    # - ESA-Aussagen zu IKT-Risiken aus KI-Modellen betreffen DORA insgesamt,
    #   nicht die Überwachung kritischer Drittdienstleister oder die
    #   (auf Zahlungsdienstnutzer verengten) EBA-IKT-Leitlinien.
    ("dora", r"frontier ai|(ict|ikt)[\s\S]{0,40}(risks?|risiken) from (frontier )?ai|"
             # Prüfungsberichtsverordnungen, die DORA (VO 2022/2554) umsetzen.
             r"2022/2554[\s\S]{0,80}prüfung|prüfungsbericht[\s\S]*\bdora\b|\bdora\b[\s\S]*prüfungsbericht"),
    # - Präventive Sanierungsplanung ist Versicherungs-Sanierungsrecht (IRRD),
    #   nicht die Banken-Sanierungsindikatoren der EBA.
    ("irrd", r"pre-emptive recovery|präventive[rn]? sanierungsplan"),
    # - EBA-Meldewesen-Pakete ("4.3 reporting framework … third-country
    #   branches … AMLA data collection") sind Meldewesen.
    ("itsrep", r"technical package[\s\S]{0,60}reporting framework|reporting framework \d\.\d"),
    # Konkretisierende Vorgaben (Kinder mit parent in data.ts) und eigenständige
    # EBA-Leitlinien zuerst: sie sind spezifischer als die Rechtsakte darunter.
    ("doraoversight", r"critical ict third.party|kritische[rn]? ikt-drittdienstleister|lead overseer|federführende überwachungsbehörde|"
                      r"oversight (framework|fees?|activities|cooperation)|joint examination team|\bctpps?\b"),
    ("dorathirdparty", r"register of information|informationsregister|subcontracting of ict|untervergabe|ict third.party|ikt-drittdienstleister"),
    ("doraincident", r"major ict.related incident|schwerwiegende[rn]? ikt-vorf|incident classification|vorfallklassifizierung|ikt-vorfall|"
                     r"(ict|ikt)[\s\S]{0,40}incident reporting|cyber threat|cyberbedrohung"),
    ("doratlpt", r"\btlpt\b|threat.led penetration|bedrohungsorientiert"),
    ("dorarmf", r"ict risk management framework|ikt-risikomanagementrahmen|simplified ict risk"),
    # Drittlandzweigstellen: DORA-Texte (z. B. CSSF zur Anwendung von DORA auf
    # Zweigniederlassungen) gehören zu DORA, nicht zu den CRD-VI-Leitlinien.
    ("dora", r"\bdora\b(?=[\s\S]*(third[- ]country branch|drittlandzweigstell))|"
             r"(third[- ]country branch|drittlandzweigstell)(?=[\s\S]*\bdora\b)"),
    ("ebatcb", r"third[- ]country branch|drittlandzweigstell|drittstaatenzweigstell|capital endowment|dotationskapital"),
    ("ebaasu", r"ancillary services undertaking|nebendienstleistung"),
    ("ebaadc", r"\badc exposure|acquisition, development and construction|bauträgerfinanzierung"),
    ("ebaconnected", r"connected clients|verbundener? kunden|kreditnehmereinheit"),
    ("ebadod", r"definition of default|ausfalldefinition|\bdod\b(?=[\s\S]*(default|ausfall))"),
    # EBA-Leitlinien laut Single-Rulebook-Dashboard (Ergänzung 30.10.2026).
    # Reihenfolge: MiCA-Inhaberkontrolle vor allgemeiner Inhaberkontrolle,
    # IFD-Vergütung vor CRD-Vergütung, beide vor instvergv; Vertriebsvergütung
    # vor ebapog; Institutsstresstests vor srep/ebadgsstress.
    ("ebairb", r"\b(pd|lgd) estimation|(pd|lgd)-schätzung|downturn[- ]lgd|economic downturn(?=[\s\S]*(\blgd\b|\birb\b))|"
               r"lgd in-default|\belbe\b|(credit risk mitigation|kreditrisikominderung)(?=[\s\S]*\birb\b)"),
    ("ebanpe", r"^(?![\s\S]*(credit servic|kreditdienstleister|kreditzweitmarkt|secondary market|\bmarisk\b))[\s\S]*?"
               r"(non-performing and forborne|notleidende[nr]? und gestundete|forborne exposure|gestundete[nr]? risikoposition|"
               r"management of non-performing|npe (strateg|reduction|management|disclosure))"),
    ("ebalargeexp", r"exposures to shadow banking|shadow banking entit|schattenbank|tri-party repo|tri-party repurchase|"
                    r"large exposures? (limits? )?breach|breaches of the large exposure|überschreitung der großkredit|großkreditobergrenze"),
    ("ebaecl", r"accounting for expected credit loss|credit risk management practices and accounting|"
               r"expected credit loss(es)? (accounting|provisioning|model)|erwartete[nr]? kreditverlust[\s\S]*(bilanzierung|kreditrisikomanagement)"),
    ("ebaretaildiv", r"retail diversification|diversification methods|diversifizierungsmethode|"
                     r"diversifizierung (des|im) (retail|mengengesch)|granularit[äa]t (des|im) mengengesch"),
    ("ebamarket", r"stressed var|stressed value[- ]at[- ]risk|incremental (default and migration )?risk charge|"
                  r"\birc\b(?=[\s\S]*(market risk|trading book|marktrisiko|handelsbuch))|"
                  r"expected shortfall[\s\S]{0,80}(data inputs|internal model|\bima\b)|"
                  r"structural (fx|foreign[- ]exchange)|strukturelle[nr]? (fx|fremdwährung)|"
                  r"modified duration|modifizierte[nr]? duration"),
    ("ebadisclosure", r"materiality, proprietary and confidentiality|wesentlichkeit, geschäftsgeheimnis|"
                      r"systemic importance indicators|indikatoren (der|zur) (globalen )?systemrelevanz|"
                      r"disclosure of g-siis? indicators"),
    ("ebareporting", r"\bfunding plans?\b|refinanzierungspl[aä]n|resubmission of historical data|nachmeldung historischer daten"),
    ("ebamicaart", r"redemption plans? under (the )?(mica|markets in crypto|articles 47)|rücktauschpl[aä]n|"
                   r"recovery plans? under (mica|articles 46)|sanierungspl[aä]ne?\w* (nach|unter|gemäß) mica|"
                   r"liquidity stress test\w* under mica|governance arrangements for issuers of asset-referenced|"
                   r"eba/gl/2024/(06|07|08|13)\b"),
    ("ebamicaholdings", r"qualifying holdings? in (an )?(issuers? of (arts?|asset-referenced)|crypto-asset service providers?|casps?)|"
                        r"suitability[\s\S]{0,120}(issuers of (arts|asset-referenced)|crypto-asset service providers|casps|under micar?)|"
                        r"eba/gl/2024/09\b|esma75-453128700-10\b"),
    ("ebamicaclass", r"(templates for explanations|standardised test)[\s\S]{0,120}classification of crypto|"
                     r"einstufung von kryptowerten|\bjc 2024 28\b|eba/gl/2024/16\b"),
    ("ebapsdfraud", r"fraud reporting|betrugsmeldung|betrugsstatistik|"
                    r"(statistical data on fraud|fraud data)(?=[\s\S]*(psd2|payment))"),
    ("ebapsdauth", r"authori[sz]ation and registration under psd2|"
                   r"(professional indemnity insurance|berufshaftpflicht)(?=[\s\S]*(psd2|payment initiation|account information|zahlungsauslöse|kontoinformation))|"
                   r"information to be provided for the authori[sz]ation of payment"),
    ("ebapsdexempt", r"limited network|begrenzte[sn]? netz|"
                     r"(contingency|fall.?back) mechanism|notfallmechanismus|"
                     r"exemption from the (contingency|fall.?back)"),
    ("ebaarrears", r"arrears and foreclosure|zahlungsrückst[aä]nde?[\s\S]{0,40}zwangsvollstreck|"
                   r"guidelines on arrears|leitlinien zu zahlungsrückständen"),
    ("ebasalesrem", r"remuneration of sales staff|sales staff remuneration|"
                    r"remuneration policies and practices related to the sale|vergütung (von |der )?vertriebsmitarbeit|vertriebsvergütung"),
    ("ebacreditservicers", r"credit servicers?[\s\S]{0,80}(knowledge and experience|management or administrative organ|complaints?)|"
                           r"(knowledge and experience|complaints?)[\s\S]{0,80}credit servicers?|"
                           r"kreditdienstleister[\s\S]{0,60}(eignung|beschwerde|geschäftsleit|leitungsorgan)"),
    ("ebaifrem", r"remuneration[\s\S]{0,80}(investment firms?\b|2019/2034)|"
                 r"ifd remuneration|wpi-vergütungsverordnung|wpi-vergv|vergütung[\s\S]{0,30}wertpapierinstitut|eba/gl/2021/13"),
    ("ebarem", r"guidelines on (sound )?remuneration polic|sound remuneration polic|notional discount rate|"
               r"vergütungsleitlinien|leitlinien[\s\S]{0,30}vergütungspolitik|eba/gl/2021/04|eba/gl/2015/22|eba/gl/2014/01"),
    ("ebaifprud", r"group capital test|gruppenkapitaltest|"
                  r"exemption[\s\S]{0,40}investment firms[\s\S]{0,40}liquidity|liquidity requirements? exemption|"
                  r"befreiung[\s\S]{0,40}liquiditätsanforderung|eba/gl/2024/03|eba/gl/2022/10"),
    # Versicherungsaufsicht (EIOPA/Solvency II) ist nicht gemeint.
    ("ebaqualholdings", r"^(?![\s\S]*(insurance|versicher|eiopa|solvency))[\s\S]*?"
                        r"(qualifying holdings?|qualifizierte[rn]? beteiligung|inhaberkontrolle|inhaberkontrollverordnung|"
                        r"\binhkontrollv\b|jc/gl/2016/01|jc 2016 01|proposed acquirer)"),
    ("ebastresstest", r"institutions'? stress testing|guidelines on stress testing\b(?![\s\S]{0,40}(deposit|dgs|supervisory))|"
                      r"reverse stress test|inverse[rn]? stresstest|eba/gl/2018/04"),
    ("ebasts", r"sts[- ]kriterien|sts criteria|on-balance-sheet securiti[sz]ation|bilanzwirksamen? verbriefung|\babcp\b"),
    ("ebasrt", r"significant (credit )?risk transfer|signifikante[nr]? risikotransfer|\bsrt\b(?=[\s\S]*(verbrief|securiti|tranche))|"
               r"implicit support|implizite[nr]? unterstützung|weighted average maturity"),
    ("ebagroupsupport", r"group financial support|gruppeninterne[nr]? finanzielle[nr]? unterstützung|business reorgani[sz]ation plan|reorganisationsplan"),
    ("ebaenvscen", r"environmental scenario|esg scenario analysis|umweltszenario|klimaszenario|climate scenario analysis"),
    ("srep", r"\bsrep\b|supervisory review and evaluation|supervisory stress test|aufsichtlicher überprüfungs|"
             r"eigenmittelempfehlung|pillar 2 guidance|\bp2g\b|lsi-stresstest"),
    ("irrbb", r"\birrbb\b|\bcsrbb\b|interest rate risk in the banking book|zinsänderungsrisik|credit spread risk"),
    ("ebagov", r"internal governance|interne[n]? governance"),
    ("ebapog", r"^(?![\s\S]*insurance (undertaking|distribut))[\s\S]*?(product oversight|\bpog\b|retail banking products)"),
    ("ebarecovery", r"recovery plan indicator|overall recovery capacity|sanierungsindikator|sanierungskapazität|recovery planning|"
                    r"scenarios to be used in recovery plans|recovery plan scenario|sanierungsszenari|szenarien für sanierungspl"),
    ("ebaresolvability", r"resolvability|abwicklungsfähigkeit|transferability|übertragbarkeit"),
    ("ebaamlrisk", r"risk factors? guidelines|ml/tf risk factors|risikofaktoren-leitlinien|geldwäsche-risikofaktoren"),
    ("ebaonboarding", r"remote customer onboarding|fernidentifizierung|videoident"),
    ("ebaamlofficer", r"aml/cft compliance officer|compliance officer|geldwäschebeauftragte"),
    ("ebaderisking", r"de-risking|derisking|"
                     r"(ml/tf|money laundering|aml/cft)[\s\S]{0,200}access to financial services|"
                     r"access to financial services[\s\S]{0,200}(ml/tf|money laundering|aml/cft)"),
    ("ebasanctions", r"(guidelines|leitlinien)[\s\S]{0,60}restrictive measures|restrictive measures[\s\S]{0,60}(guidelines|leitlinien)|"
                     r"sanktions-?compliance|sanctions compliance"),
    ("ebadgsfunds", r"available financial means|dgs contributions|contributions to deposit guarantee|beiträge zur einlagensicherung"),
    ("ebadgsstress", r"stress tests? of deposit guarantee|dgs stress test|stresstest[\s\S]{0,20}einlagensicherung"),
    # WpI MaRisk (Wertpapierinstitute) und KAMaRisk (KVGen) sind eigenständige
    # Regelwerke – nicht die Banken-MaRisk nach § 25a KWG.
    ("wpimarisk", r"wpi[\s-]*marisk|marisk\b[\s\S]*wertpapierinstitut|wertpapierinstitut[\s\S]*\bmarisk\b"),
    ("aifmd2", r"kamarisk|\bka[\s-]+marisk\b|marisk\b[\s\S]*kapitalverwaltung|kapitalverwaltung[\s\S]*\bmarisk\b"),
    # ZAG-MaRisk (RS 07/2024 BA) für Zahlungs- und E-Geld-Institute.
    ("zagmarisk", r"zag[\s-]*marisk|marisk\b[\s\S]*(zag-institut|zahlungsinstitut|e-geld-institut|zahlungs- und e-geld)|"
                  r"(zag-institut|zahlungsinstitut|e-geld-institut|zahlungs- und e-geld)[\s\S]*\bmarisk\b"),
    ("marisk", r"\bmarisk\b"),
    ("macomp", r"\bmacomp\b|compliance-funktion|mindestanforderungen an die compliance"),
    ("instvergv", r"institutsvergütungsverordnung|institutsvergv|wpi-vergv|vergütungsverordnung|"
                  r"vergütungssystem|remuneration polic|sound remuneration|risikoträger|material risk taker|"
                 r"\bivv\b|wpi-vergütungsverordnung|vergütungsregel|remuneration guideline"),
    ("anacredit", r"anacredit|kreditdatenstatistik"),
    ("instant", r"echtzeitüberweisung|instant (payment|credit transfer)|verification of payee|"
               r"\bipr\b|instant payments regulation|sepa instant|sepa-echtzeit"),
    # DLT-Pilotregelung vor MiCA: Kryptowertpapiere/DLT-Marktinfrastrukturen
    # sind Finanzinstrumente und fallen gerade nicht unter MiCA.
    ("dltpilotde", r"kryptowertpapier|elektronische[sn]? wertpapier|\bewpg\b"),
    ("dltpilot", r"dlt[\s-]*pilot|pilot[\s-]*regime|pilotregelung|"
                 r"distributed[\s-]*ledger|\bdlt\b|crypto securit|"
                 r"tokenisier|tokeni[sz](ed|ation)"),
    # Steuertransparenz (CRS/DAC8/CARF) vor MiCA: "Melderahmen für Kryptowerte"
    # ist Steuerrecht, kein Kryptoaufsichtsrecht (CARF-Gesetze landeten
    # 24.09.–08.10.2026 bei MiCA).
    ("crs", r"\bdac ?8\b|common reporting standard|finanzkonten-informationsaustausch|\bfkaustg\b|"
            r"kryptowerte-steuertransparenz|\bksttg\b|\bfatca\b|crypto-asset reporting framework|\bcarf\b|"
            r"melderahmen für kryptowerte|informationen über finanzkonten"),
    # MISP vor MiCA/MiFID (das Paket verschiebt u. a. die CASP-Aufsicht zu
    # ESMA). Nur das Paket selbst – "Savings and Investments Union" nennt ESMA
    # in fast jeder Pressemitteilung (z. B. Consolidated Tape, gehört zu MiFIR).
    ("misp", r"market integration and supervision|market integration package|marktintegrations|"
             r"kapitalmarktintegration und der aufsicht|\bmisp\b|"
             r"(savings and investments union|spar- und investitionsunion|\bsiu\b)"
             r"[\s\S]{0,80}(package|paket|proposal|vorschlag|directive|regulation|richtlinie|verordnung)"),
    # Deutsche Begleitgesetze und Sonderregime für „Weitere Institute“ (13.11.2026):
    # vor MiCA, MaRisk und CRR, die dieselben Begriffe allgemein abdecken.
    ("kmag", r"\bkmag\b|kryptomärkteaufsichtsgesetz|\bkmmv\b|kryptomärktemitteilungs|\bkmanzv\b|kryptomärkteanzeige"),
    ("boersg", r"\bbörsg\b|börsengesetz|\bbörszulv\b|börsenzulassungs-?verordnung|börsenträger|börsenaufsichtsbehörde"),
    ("kwglf", r"finanzierungsleasing|factoringinstitut|leasinginstitut|leasing- und factoring|factoring- und (finanzierungs)?leasing|"
              r"tatbestand(es)? des factorings?"),
    ("mica", r"\bmica\b|kryptowert|crypto-?asset|"
            r"\bmicar\b|markets in crypto-?assets|kryptowerte-verordnung|kryptomärkte|\bkmag\b|\bcasps?\b|kryptoverwahr|stablecoin|krypto-dienstleist"),
    ("eltif", r"\beltif\b|euveca|"
             r"european long-term investment|long.term investment funds?|europäische[rn]? langfristige[rn]? investmentfonds"),
    ("mmf", r"geldmarktfonds|money market fund|"
           r"\bmmfr\b|money market"),
    ("ecspr", r"\becspr\b|crowdfunding|crowdinvest|crowdlend|schwarmfinanzier|"
             r"schwarmfinanzierungs|crowdfunding-verordnung"),
    ("priips", r"\bpriips\b|basisinformationsblatt|key information document|"
              r"\bkids?\b|packaged retail"),
    ("hinschg", r"hinweisgeber|whistleblow|"
               r"whistleblower|meldestelle|whistleblowing-richtlinie"),
    ("complaints", r"beschwerdemanagement|beschwerdeabwicklung|complaints?-handling|complaints? handling|beschwerderegister|"
                  r"complaints management|beschwerdeverfahren"),
    ("lksg", r"lieferkette|\blksg\b|\bcsddd\b|supply chain due diligence|sorgfaltspflichten von unternehmen"),
    ("aiact", r"ki-verordnung|\bai act\b|artificial intelligence act|künstliche intelligenz|\bki-modell|general.purpose ai|\bgpai\b|\b[ak]i[- ]omnibus\b|transparency of ai-generated|\bai office\b|ai-gesetz|"
             r"\bai-act\b|\bki-vo\b|ki-gesetz|ai regulation|artificial intelligence regulation|\bki-system|hochrisiko-ki|high-risk ai"),
    ("eidas2", r"\beidas\b|eudi[- ]wallet|digital identity wallet|elektronische identifizierung|vertrauensdienst|trust service|"
              r"eidas 2|eidas-2|elektronische signatur|electronic signature|qualifizierte[rn]? vertrauensdienst"),
    ("dma", r"\bdma\b(?=[\s\S]*(torwächter|gatekeeper|core platform|kern-?plattformdienst))|"
           r"digital markets act|gesetz über digitale märkte|torwächter|\bgatekeepers?\b(?=[\s\S]*(digital|plattform|platform))"),
    # Cyber Resilience Act (Produkte mit digitalen Elementen) vor DORA/NIS-2.
    ("cra", r"cyber resilience act|cyber-resilience-act|cyberresilienz|\bcra\b(?=[\s\S]*(product|produkt|manufactur|hersteller|vulnerab|schwachstell))"),
    ("dora", r"\bdora\b|digital operational resilience|ikt-drittdienstleister|\bict risks?\b|ikt-risik|"
            r"dora-verordnung|ikt-vorfall|ict incident|ict-related incident|threat-led penetration|\btlpt\b|register of information|informationsregister|"
            r"post-quanten|post-quantum|quantencomput"),
    ("nis2", r"\bnis-?2\b|bsi-gesetz|\bbsig\b|"
            r"network and information security|cybersicherheitsrichtlinie|nis-2-umsetzung"),
    ("fida", r"\bfida\b|financial data access|open finance|zugang zu finanzdaten|"
            r"fida-verordnung|finanzdatenzugang|financial data sharing"),
    ("csdr", r"\bcsdr\b|\bt\+1\b|zentralverwahrer|central securities depositor|abwicklungszyklus|settlement cycle|settlement discipline|"
            r"csdr refit|settlement efficiency|abwicklungseffizienz|wertpapierabwicklung|securities settlement"),
    ("dgsd", r"einlagensicherung|deposit guarantee|deposit insurance|\bdgsd\b|\beinsig\b|\bcmdi\b|"
            r"sicherungssystem|entschädigungseinrichtung|einlagensicherungsgesetz|deposit protection"),
    ("prospectus", r"\bprospekt|basisprospekt|prospectus|listing act|wertpapier-informationsblatt"),
    ("tfr", r"geldtransfer-?verordnung|transfer of funds|travel rule|transfers of crypto|"
           r"\btfr\b|geldtransferverordnung"),
    ("sanctions", r"finanzsanktion|financial sanction|sanktionspaket|sanctions package|embargo|"
                  # "restriktiver Maßnahmen" (Al-Qaida-Liste VO 881/2002), Irak-VO 1210/2003
                  r"sanktionsdurchsetzung|sanktionsliste|restriktive[rn]? maßnahmen|restrictive measures|"
                  r"beschränkungen in den wirtschaftlichen und finanziellen beziehungen|"
                  r"restrictions on economic and financial relations|"
                  r"außenwirtschaftsgesetz|\bawg\b|\bawv\b|einfrieren von geldern|asset freez|"
                 r"sanktionen gegen|sanctions against|russland-sanktion|russia sanction|\bofac\b|iran-sanktion|iran sanction"),
    ("amla", r"\bamla\b|\bamlar\b|anti[- ]money laundering authority|geldwäscheverordnung"),
    ("gwg", r"geldwäsche|money laundering|\bgwg\b|\bfiu\b|terrorismusfinanzierung|financial crime|"
           r"\baml\b|\bamld\b|\bcft\b|anti-money laundering|\bkyc\b|know your customer|wirtschaftlich berechtigt|beneficial owner|transparenzregister|geldwäscherichtlinie"),
    ("iref", r"\biref\b|integrated reporting framework|integriertes meldewesen"),
    # Solvency-II-Taxonomien (EIOPA DPM/XBRL) gehören zu Solvency II, nicht ins Banken-Meldewesen.
    ("solvency", r"solvency (ii|2).{0,80}(\bdpm\b|taxonom|xbrl)|(\bdpm\b|taxonom|xbrl).{0,80}solvency (ii|2)"),
    # "reporting framework" allein ist zu generisch (ESMA/EMIR-Meldungen); nur im
    # EBA-Kontext bzw. mit Versionsnummer oder Technischem Paket zuordnen.
    ("itsrep", r"\bcorep\b|\bfinrep\b|meldewesen|eba reporting framework|reporting framework \d\.\d|"
              r"reporting and disclosure framework|technical package|meldebögen|taxonomie 4|supervisory reporting|"
              r"validation rules?.{0,80}(corep|finrep|dpm|xbrl|taxonom|template|eba)|(corep|finrep|dpm|xbrl|taxonom|template|eba).{0,80}validation rules?|"
              r"\bdpm\b|reporting taxonomy|meldeverordnung|\bxbrl\b|meldepflichten für institute"),
    # Versicherungs-Sanierung/-Abwicklung (IRRD) vor der Banken-BRRD.
    ("irrd", r"\birrd\b|recovery and resolution of insurance|recovery and resolution of \(re\)insurance|"
             r"insurance recovery and resolution|sanierung und abwicklung von versicherung|"
             r"versicherungssanierung|pre-emptive recovery plan|präventiver sanierungsplan"),
    ("brrd", r"\bbrrd\b|\bmrel\b|abwicklungsfähigkeit|bank recovery|abwicklungsrichtlinie|\bsrb\b|sanierungsplan|sanierungs- und abwicklung|single resolution|resolvability|resolution planning|crisis management|\bcmdi\b|"
            r"bail-in|abwicklungsbehörde|resolution authority|abwicklungsfonds|resolution fund"),
    ("ifr", r"\bifr\b|\bifd\b|wertpapierinstitut"),
    ("outsourcing", r"auslagerung|outsourcing|"
                   r"third-party (risk|provider|service)|drittparteien|fremdvergabe"),
    # QA-Prüfung 23.10.2026: ESMA-Library-Dokumente zum MIDAS-System mit dem
    # Topic-Tag "Digital Finance and Innovation" sind MiCA-Reporting-Dokumente
    # (Art. 92–96 MiCAR, Krypto-Assets), nicht klassische MAR-Transaktionsdaten.
    # "Market Abuse" im Teaser bezeichnet die MiCA-Marktmissbrauchsvorschriften,
    # die MIDAS als bestehende Infrastruktur übernehmen.
    ("mica", r"midas[\s\S]{0,80}digital finance|digital finance[\s\S]{0,80}midas"),
    ("mar", r"marktmissbrauch|market abuse|insider|"
           r"ad-hoc-publizität|ad-hoc-mitteilung|ad hoc disclosure|marktmanipulation|market manipulation|directors.? dealings|eigengeschäfte von führungskräften"),
    ("sftr", r"\bsftr\b|securities financing transaction|wertpapierfinanzierungsgeschäft|"
             r"repo market|repo-markt|wertpapierleihe|securities lending"),
    # QA-Prüfung 23.10.2026: Post-Trade-Transparenz, das ESMA-Transparenzhandbuch
    # und das Tick-Größen-Regime sind MiFIR-Themen, nicht EMIR-Clearing. Die
    # emir-Regel darunter griff über "OTC-Derivate" (ESMA-Meldung zur
    # Aktualisierung des Transparenzhandbuchs für OTC-Derivate und Tick-Größen).
    ("mifid", r"tick[\s-]?(size|größe)|post-?trade transparency|"
              r"transparency manual|transparenzhandbuch"),
    ("emir", r"\bemir\b|otc-derivat|otc derivative|clearingpflicht|clearing obligation|"
             r"central counterpart|\bccps?\b|transaktionsregister|trade repositor|"
             r"einschusspflicht|margin requirement|active account|"
            r"emir 3|emir-refit|emir refit|derivatemeldung|derivatives reporting|clearing house"),
    ("bmr", r"benchmark-?verordnung|benchmark regulation|referenzwert|"
            r"kritische[nrs]? benchmark|critical benchmark|significant benchmark|"
            r"\beuribor\b|€str|euro short-term rate|"
           r"\blibor\b|\bsofr\b|\bsonia\b|ibor-ablösung|ibor transition"),
    # Kleinanlegerstrategie und SIU-Marktintegrationspaket vor MiFID: beide
    # ändern MiFID/IDD/OGAW/AIFMD als Omnibus, sind aber eigene Vorhaben.
    # Eignung von Geschäftsleitern (Fit & Proper) vor MiFID, weil "suitability"
    # dort die Kunden-Geeignetheit meint.
    ("fitproper", r"fit.{0,3}proper|suitability of (the )?members|suitability assessment (framework|of members)|"
                  r"eignung von geschäftsleiter|geschäftsleiter|aufsichtsorgan|management body|"
                  r"key function holder|schlüsselfunktion|verwaltungs- oder aufsichtsorgan"),
    ("ris", r"retail investment strategy|kleinanlegerstrategie|retail investment package|"
            r"value.for.money|\bris\b(?=[\s\S]*(retail|kleinanleger|priips|inducement|zuwendung))"),
    ("mifid", r"\bmifid\b|\bmifir\b|wertpapierdienstleistung|consolidated tape|anlageberatung|best execution|"
             r"wertpapierhandelsgesetz|\bwphg\b|geeignetheit|suitability|product governance|produktfreigabe|zielmarkt|target market|zuwendung|inducement|mifid ii|mifid 2"),
    # Deutsches ZAG-Recht vor dem generischen PSD-Muster: Merkblatt, ZAG-
    # Verordnungen und Erlaubnisfragen sind nationale Auslegung, keine PSD3.
    ("zkg", r"zahlungskontengesetz|\bzkg\b|basiskonto|kontowechsel|entgeltinformation|entgeltaufstellung|"
            r"payment accounts directive|basic payment account|account switching"),
    ("interchange", r"interbankenentgelt|interchange fee|\bifr\b(?=[\s\S]*(kart|card))"),
    ("zag", r"\bzag\b|zahlungsdiensteaufsichtsgesetz|zag-anzeigenverordnung|zaganzv|"
            r"zag-instituts-eigenmittel|\bziev\b|zag-monatsausweis|sicherungsanforderungen|"
            r"finanztransfergeschäft|kontoinformationsdienst|e-geld-institut|zahlungsinstitut|"
           r"zahlungsinstitutsgesetz|erlaubnis nach dem zag|zag-erlaubnis|e-geld-geschäft|e-money institution"),
    ("digieuro", r"digital(er|en|em|e)? euro\b|digital euro|\bcbdc\b|zentralbankwährung|"
                 r"central bank digital currency|bargeld-verordnung|legal tender of euro"),
    ("psd3", r"\bpsd[23]\b|zahlungsdienst|payment service|"
            r"\bpsr\b|payment services regulation|zahlungsdiensterichtlinie|starke kundenauthentifizierung|strong customer authentication|\bsca\b|open banking|zahlungsauslösedienst"),
    # Prudenzielle Spezialregime vor SFDR/CRR: ESG-Risikomanagement, Kredit-
    # vergabe, Verbriefung, Pfandbrief, NPL-Zweitmarkt, Wohnimmobilienkredit,
    # Eignung von Geschäftsleitern.
    ("ebaesg", r"esg risks?\b|esg-risik|management of esg|nachhaltigkeitsrisiken im risikomanagement|"
               r"transition plan|transitionsplan|climate-related and environmental risk"),
    # Bewusst nur die Leitlinien selbst – "loan origination" allein taucht
    # auch in CRR-Q&As (Schattenbanken, Großkredite) und Kreditfonds auf.
    ("loanorig", r"loan origination and monitoring|guidelines on loan origination|"
                 r"kreditvergabe und -?überwachung|kreditvergabestandards|"
                 r"credit underwriting|kreditwürdigkeitsprüfung(?![\s\S]*(verbraucher|immobiliar))"),
    ("securitisation", r"verbriefung|securiti[sz]ation|\bsts\b(?=[\s\S]*(verbrief|securit|synthetic|tranche))|"
                       r"risk retention|risikoselbstbehalt|synthetic excess spread"),
    ("pfandbg", r"pfandbrief|covered bond|gedeckte schuldverschreibung|beleihungswert"),
    ("bspkg", r"bausparkass|bauspark?v\b|bausparkg|bausparvertr"),
    ("krzwmg", r"kreditzweitmarkt|\bkrzwmg\b|credit servicer|kreditdienstleist|kreditkäufer|credit purchaser|"
               r"notleidende[rn]? kredite|non-performing (loans?|exposures?)|\bnpls?\b|\bnpes?\b"),
    ("mcd", r"wohnimmobilienkredit|mortgage credit|immobiliar-verbraucherdarlehen|immokwplv|"
            r"hypothekarkredit|baufinanzierung|\bmcd\b(?=[\s\S]*(mortgage|kredit|credit))"),
    ("cbdf", r"cross-border distribution of (investment )?funds|grenzüberschreitende[nr]? vertrieb(s)? von (investment)?fonds|"
             r"2019/1156|2019/1160|\bcbdf\b|pre-marketing|marketing communications?(?=[\s\S]*(fund|ucits|\baifs?\b))|"
             r"werbemitteilungen(?=[\s\S]*(fonds|ogaw|\baifs?\b))"),
    ("ucits", r"^(?![\s\S]*(\baifs?\b|\baifmd\b|\baifms?\b|alternative investment fund|alternativer? investmentfonds|"
              r"2011/61|2024/927|\bkagb\b|kapitalverwaltung|\bkvgs?\b))[\s\S]*(\bucits\b|\bogaw\b|2009/65|2010/43|"
              r"2016/438|ucits directive|ogaw-richtlinie)"),
    ("aifmd2", r"2011/61|2024/927|\baifmd\b|\bkagb\b|\bogaw\b|\bucits\b|investmentfonds|investment fund|kapitalverwaltung|\baif\b|"
              r"alternative investment fund|\bkvgs?\b|verwahrstelle|depositar|ogaw-richtlinie|ucits directive|spezialfonds|publikumsfonds|kreditfonds|loan-originating"),
    # ESG-Spezialrechtsakte vor CSRD/SFDR (deren Muster fangen "taxonom",
    # "esg" und "sustainab" generisch ab).
    # (?<!xbrl.) : XBRL-Taxonomien sind Meldeformate, nicht die EU-Taxonomie.
    ("taxonomy", r"(?<!xbrl.)taxonomie(?!\s*4)|(?<!xbrl.)taxonomy(?!\s*(4|architecture|package|\d))|green asset ratio|\bgar\b|"
                 r"criteria for sustainable economic activit|nachhaltige[rn]? wirtschaftstätigkeit"),
    ("esgrating", r"esg[- ]ratings?|esg rating regulation|esg-rating-verordnung|nachhaltigkeitsrating|"
                  r"rating providers?\b(?=[\s\S]*(esg|sustainab))"),
    ("greenbond", r"green bond|grüne anleihe|\beugbs?\b|european green bond|sustainability-linked bond"),
    ("csrd", r"\bcsrd\b|\besrs\b|nachhaltigkeitsbericht|sustainability report|corporate sustainability report|"
            r"\bvsme\b|esg-bericht|nachhaltigkeitsberichterstattung|csrd-umsetzung|omnibus.{0,40}nachhaltigkeit"),
    ("sfdr", r"\bsfdr\b|offenlegungsverordnung|sustainab|nachhaltigkeitsbezogen|\besg\b|taxonomie-verordnung|taxonomy regulation|"
            r"taxonomy disclosures|taxonomie-offenlegung|taxonomy-related disclosure|taxonomiebezogene|"
            r"greenwashing|klimarisik|climate risk|eu-taxonomie|eu taxonomy|\bpais?\b|principal adverse impact|nachhaltigkeitspräferenz|sustainability preference"),
    # Nationales BaFin-Berichtswesen der Versicherer (nicht Solvency II); vor
    # "solvency", dessen "versicherungsunternehmen" sonst greift.
    ("vubericht", r"nationale[snm]? berichtswesen|\bberversv\b|\bberpensv\b|versicherungsberichterstattung|va[-_ ]nb[-_ ]xbrl"),
    ("mago", r"\bmago\b|mindestanforderungen an die geschäftsorganisation"),
    ("solvency", r"solvency|solvabilität|versicherungsaufsicht|\bvag\b|\biorp\b|occupational retirement|insurance stress test|reinsurance|"
                r"solvency ii|solvency 2|solvabilität ii|\borsa\b|\bscr\b|solvenzkapital|versicherungsunternehmen|insurance undertaking|rückversicher|"
                r"2009/138|versicherungstechnische"),
    ("idd", r"versicherungsvertrieb|insurance distribution|"
           r"white-label[\s\S]{0,80}versicher|versicher[\s\S]{0,80}white-label|"
           r"versicherungsvermittl|insurance intermediar|\bibips?\b|versicherungsanlageprodukt|insurance-based investment|versicherungsmakler"),
    ("ebaict", r"guidelines on ict and security risk|leitlinien zu ikt- und sicherheitsrisik"),
    # BCBS 239 / RDARR: Aufsichtsthema der EZB, der BaFin (MaRisk AT 4.3.4 bis 06/2026) und
    # der Beratungshäuser, Ursprung ist der Basler Ausschuss. Bewusst eng:
    # ein bloßes "Basel" bleibt bei crr3 (EU-Umsetzung); BIS-Dokumente selbst
    # kommen über SOURCE_RULES.
    ("bcbs", r"bcbs[\s-]*239|risk data aggregation|\brdarr\b|risikodatenaggregation|"
             r"basel committee on banking supervision|basler ausschuss"),
    ("crr3", r"\bcrr\b|\bcrd\b|eigenmittel|\bbasel\b|output floor|own funds|kapitalpuffer|capital requirement|"
            r"systemrisikopuffer|systemic risk buffer|"
            r"basel (iii|iv|3|4)|kreditrisiko|credit risk|liquidity coverage|\blcr\b|\bnsfr\b|leverage ratio|verschuldungsquote|\bkwg\b|kreditwesengesetz|\bsrep\b|\bicaap\b|\bilaap\b|bankenpaket|banking package|eigenkapitalanforderung|risikogewichtete|risk-weighted|"
            # BRUBEG (CRD-VI-Umsetzung im KWG): Kurzname, „Bankenrichtlinie(n)"
            # in BGBl-/DIP-/BMF-/Bundesbank-Titeln und die Richtlinie 2024/1619.
            r"\bbrubeg\b|bankenrichtlinie|2024/1619"),
    # Generische Muster bewusst am Ende, damit Spezialregime zuerst greifen.
    ("dataact", r"\bdata act\b|\bdata-act\b|datenverordnung|\bdatengesetz\b|cloud switching|anbieterwechsel cloud|switching charges"),
    ("dsgvo", r"datenschutz|\bdsgvo\b|\bgdpr\b|data protection|\bbdsg\b|personenbezogene daten|personal data|"
             r"privacy|datenschutz-grundverordnung|auftragsverarbeit|datenpanne|data breach|\bdsfa\b|\bdpia\b|\bcookies?\b|einwilligung|consent management"),
    # Absatzfinanzierungsaufsichtsgesetz (BNPL/Händlerkredite) vor dem
    # generischen Verbraucherkredit-Muster.
    ("absfinag", r"absatzfinanzierungsaufsichtsgesetz|\babsfinag\b|absatzfinanzier|\bbnpl\b"),
    ("consumer", r"verbraucherdarlehen|verbraucherkredit|consumer credit|\bccd\b|restschuldversicherung|verbrauchervertr|widerrufsinformation|buy.now.pay.later|finanzieller verbraucherschutz|"
                r"verbraucherschutz|consumer protection|verbraucherkreditrichtlinie|right to be forgotten|recht auf vergessenwerden|cancer survivor|\bccd ?(ii|2)\b|widerrufsrecht|right of withdrawal|prämiensparvertr|kontoentgelt|dispozins|überziehungszins"),
]

# Quellenspezifische Vorrangregeln. Dokumente der CSSF (Luxemburg) werden
# ausschließlich den luxemburgischen Rahmenwerken zugeordnet (nur für Asset
# Manager sichtbar); Weiterleitungen von EU-Texten (DORA-Rundschreiben,
# MiCA-, ESMA-, FATF-Meldungen) kommen über die EU-Quellen selbst und
# entfallen hier – siehe EXCLUSIVE_SOURCES in _classify.
# RCAP-Bewertungen einzelner Mitgliedsländer (Kanada, Japan …) und die dazu
# gehörenden Pressemitteilungen betreffen keine EU-Institute; nur Bewertungen
# der EU bzw. Deutschlands bleiben. QIS-Monitoring ist Statistik.
BIS_FOREIGN_RCAP = (
    r"^(?![\s\S]*(european union|\beu\b|germany|euro area))[\s\S]*"
    r"(regulatory consistency assessment|\brcap\b|\bfinds\b[^.]{0,120}\bcompliant\b)")
# Marker für den Relevanzfilter (llmfilter.py): BIS-Meldungen werden anders
# bewertet als sonstige unverbindliche Berichte internationaler Standardsetzer.
BIS_SOURCES = {"bis", "bis_cpmi", "bis_fsi", "bis_press"}
LLM_BIS_PREFIX = "[BIS] "
LLM_CH_PREFIX = "[CH] "   # Schweizer Quellen (CH_SOURCES), siehe AUSNAHME Schweiz im Prompt
LLM_UK_PREFIX = "[UK] "   # britische Quellen (UK_SOURCES), siehe AUSNAHME Vereinigtes Königreich im Prompt
# Britische Quellen (30.11.2026): Zuordnung allein über ukrules.py. Gezeigt wird
# nur ab UK_SINCE: Ältere Fassungen sind in data.ts kuratiert, und der Erstlauf
# darf weder Website noch Newsletter mit Altbestand fluten.
UK_SOURCES = ukrules.SOURCES
UK_SINCE = "2026-11-01"
# Finanzmarktinfrastrukturen (CPMI-IOSCO) und Statistik-Pressemeldungen sind
# keine Bankenaufsichtsstandards.
BIS_NOT_BANK_SUPERVISION = (
    r"\bfmis?\b|financial market infrastructures?|monitoring report|"
    r"ratios are stable|indicators show")
# CPMI und FSI liefern überwiegend Forschung und Marktinfrastruktur; nur
# Papiere mit Basel-/Bankenaufsichtsbezug laufen ins Rahmenwerk.
BIS_BANK_TERMS = (
    r"basel|bcbs|g-sib|output floor|leverage ratio|operational resilience|"
    r"third.party|risk data|banking supervision|bank supervision")
BIS_RULES = [
    (None, BIS_FOREIGN_RCAP),
    (None, BIS_NOT_BANK_SUPERVISION),
    ("bcbs", r"[\s\S]"),
]
BIS_SECONDARY_RULES = [
    (None, BIS_FOREIGN_RCAP),
    (None, BIS_NOT_BANK_SUPERVISION),
    ("bcbs", BIS_BANK_TERMS),
    (None, r"[\s\S]"),
]
# BaFin-Expertensuche (bafin_search, 31.10.2026): Auslegungsentscheidungen,
# Merkblätter und Allgemeinverfügungen seit 1983. Die allgemeinen Muster
# ordneten u. a. Positionslimits für Warenderivate EMIR zu (MiFID II, § 54
# WpHG), Versicherungs-Verbraucherthemen der CCD II, die Bank-SolvV Solvency II
# und ließen PFOF-Verbot, ADC-Leitlinien, Nachhandelstransparenz und LCR/NSFR
# ganz liegen. Die Teaser tragen das BaFin-Thema ("Thema: Großkredite"). Gilt
# nur für diese Quelle; Reihenfolge = Vorrang, Rest über FRAMEWORK_RULES.
BAFIN_SEARCH_RULES = [
    # Kein Rahmenwerk-Update: Steuer, Einzelfälle (ein Produkt/Institut/eine
    # Aktie), Gebühren, Bilanzkontrolle, Werbung, Firmierung.
    (None, r"steuerbescheinigung|kapitalertragsteuer|e-geld-produkt|freistellung als e-geld-agent|"
           r"silicon valley bank|wirecard|werbung mit der bafin|banknoten und münzen|umlage|"
           r"reduzierungsanträge|bilanzkontrollverfahren|pflicht-haftpflichtversicherungen|bezeichnungsschutz|"
           r"fondsbezogene bescheinigungen|bdai|thema: bafin-finanzierung|hinweise für registergerichte"),
    # Feinere Regelwerke vor den breiten Mustern unten (MaComp nicht als
    # MiFID, KAGB-Geschäftsleiter nicht als AIFMD, Schwarmfinanzierung nicht
    # als WpHG allgemein).
    ("bspkg", r"bauspar|\bbspkg\b|finanzierung aus einer hand"),
    ("macomp", r"macomp|compliance-funktion|anlage at 9"),
    ("zkg", r"zahlungskont|vergleichswebsite"),
    ("aifmd2", r"\bfinma\b"),
    ("srep", r"\bsrep\b|eigenmittelempfehlung"),
    ("ebadod", r"ausfalldefinition"),
    ("ebairb", r"lgd-schätzung"),
    ("mifid", r"finanzinstrumenten nach § 1 abs\. 11"),
    ("ecspr", r"schwarmfinanzierung|crowdfunding"),
    ("interchange", r"ec-karte|interbankenentgelt"),
    ("priips", r"priips|basisinformationsblatt"),
    ("sfdr", r"fondsnamen|zuordnungsansatz"),
    ("mcd", r"wohnimmobilienkredit|immobiliar-darlehen"),
    ("zag", r"inländische agenten"),
    ("crr3", r"abschirmung|fixen gemeinkosten|artikel (?:89|467)\b|(?<!zag-)(?<!wertpapierinstituts-)anzeigenverordnung|kleine und nicht komplexe"),
    ("solvency", r"2015/35|bewertungsreserven"),
    ("aifmd2", r"kapitalanlagegesetzbuch"),
    ("idd", r"white-label"),
    ("ebaretaildiv", r"diversifizierungsmethoden|rundschreibens? 04/2026 \(ba\)"),
    ("ebaadc", r"\badc\b|spekulative immobilienfinanzierung"),
    ("ebapsdexempt", r"notfallmechanismus"),
    ("ebapsdauth", r"berufshaftpflichtversicherung"),
    ("ebaonboarding", r"videoidentifizierung"),
    ("ebasts", r"sts-kriterien"),
    ("ebaifrem", r"vergütungsanzeigen für wertpapierinstitute|wertpapierinstituts-vergütung|vergütungsmeldungen wertpapierinstitute"),
    ("ebaifprud", r"befreiung von liquiditätsanforderungen"),
    ("tfr", r"geldtransferverordnung"),
    ("dltpilotde", r"kryptowertpapierregister"),
    ("fitproper", r"geschäftsleiter|geschäftsleitung von|fachliche[rn]? eignung|zuverlässigkeit|personenanzeigen|aufsichtsorgan"),
    ("aifmd2", r"kamarisk|verwahrstelle und kapitalverwaltungsgesellschaft|\bkagb\b|investmentvermögen|"
               r"kapitalverwaltungsgesellschaft|\baif\b|ogaw|\binvg\b|thema: investmentfonds"),
    ("mica", r"krypto|\bmicar?\b"),
    ("mar", r"emittentenleitfaden|ad-hoc|directors' dealings|artikel 19 abs\. 9|verdachtsmeldungen nach art\. 16"),
    ("brrd", r"thema: sanierung|thema: abwicklung|mabail-in|abwicklungsfähigkeit|abwicklungsbewertung|"
             r"§ 46f kwg|insolvenzrechtliche[rn]? (behandlung|einordnung)|handelsaussetzung an nicht-börsen"),
    ("ebalargeexp", r"thema: großkredite|groß- und millionenkredit|gromikv|verbundene[rn]? kunden|"
                    r"großkreditobergrenze|triparty"),
    ("irrbb", r"zinsänderungsrisik|irrbb|csrbb"),
    ("wpimarisk", r"wpi marisk"),
    ("zagmarisk", r"zag-marisk|risikomanagement von zag"),
    ("complaints", r"beschwerdemanagement|beschwerdebericht|beschwerdeabwicklung|beschwerdebearbeitung|kundenbeschwerden"),
    ("ficod", r"finanzkonglomerat"),
    ("ebaqualholdings", r"inhaberkontrolle|qualifizierte[rn]? beteiligung|bedeutenden beteiligung"),
    ("gwg", r"geldwäsche|§ 25h|§ 25n|geldkarte|§ 24c|terrorismusfinanzierung|underground-banking|"
            r"identifi(?:zierung|kation) von flüchtlingen|\bfatf\b"),
    ("psd3", r"kontozugangsschnittstelle|internetzahlungen|kartenausgebende"),
    ("zag", r"\bzag\b|zahlungsdienst|e-geld|zahlungsvorgänge"),
    ("ebapog", r"governance von bankprodukten|steuerung von finanzprodukten im privatkundengeschäft"),
    ("consumer", r"steuerung von finanzprodukten|prämiensparvertr|zinsanpassungsklausel"),
    ("dora", r"\bbait\b|anforderungen an die it\b|\bdora\b"),
    ("itsrep", r"risikotragfähigkeitsinformationen|aufsichtlicher finanzinformationen|informationen zur risikotragfähigkeit"),
    ("securitisation", r"verbriefung|gewichteten durchschnittlichen laufzeit"),
    ("pfandbg", r"pfandbrief|beleihungswert"),
    ("emir", r"\bemir\b|zentrale gegenpartei|intragruppenausnahme"),
    ("idd", r"versicherungsvermittl|versicherungsvertrieb|gruppenversicherung|wohlverhaltensaufsicht|sondervergütungsverbot"),
    ("mago", r"geschäftsorganisation von (?:versicher|einrichtungen|kleinen)|eigene[rn]? risikobeurteilung"),
    ("sonstige", r"leistungsantr"),
    ("solvency", r"\(va\)|thema: kapitalanlagen von versicherern"),
    # Wertpapiergeschäft: Positionslimits (§ 54 WpHG), Transparenz,
    # Produktintervention, Wertpapierdienstleistungs-Tatbestände.
    ("mifid", r"positionslimit|warenderivat|illiquide|nachhandelstransparenz|payment for order flow|\bpfof\b|"
              r"systematische[rn]? internalisierer|produktintervention|binäre[rn]? optionen|contracts for difference|"
              r"bonitätsanleihen|handelssystem|anlageberatung|anlagevermittlung|abschlussvermittlung|"
              r"finanzportfolioverwaltung|eigenhandel|platzierungsgeschäft|finanzkommissionsgeschäft|"
              r"emissionsgeschäft|depotgeschäft|verwahrgeschäft|anlageverwaltung|investmentclub|"
              r"(?<!derivative )(?<!derivativen )finanzinstrument|market-making|vertraglich gebundene[rn]? vermittler|cold calling|wphg|"
              r"wpdpv|30\.05\.2008|30\. mai 2008"),
    ("instvergv", r"vergütungsanzeigen|diversitätsanzeigen|institutsvergütung"),
    ("marisk", r"begleitschreiben von der bafin und der deutschen bundesbank für finanzierungsleasing"),
    ("kwglf", r"finanzierungsleasing|factoring"),
    # Bankenaufsicht: Liquidität, Bank-SolvV (nicht Solvency II), KWG-Erlaubnis-
    # und Ausnahmetatbestände, Makroaufsicht. Vor den Versicherungen, weil
    # "Versicherungen in fortgeschrittenen Messansätzen" Bankenaufsicht ist.
    ("crr3", r"liquiditätsabflüss|stabile[rn]? refinanzierung|liquiditätsdeckungsquote|\blcr\b|\bnsfr\b|"
             r"liquiditätsverordnung|2015/61|zentralbankreserven|nettoausweis|solvabilitätsverordnung|\bsolvv\b|"
             r"refinanzierungsregister|kleine und sehr kleine kreditinstitute|organkredit|offenlegung|"
             r"fortgeschrittenen messansätzen|zusatzsicherheit|einlagengeschäft|kreditgeschäft|garantiegeschäft|"
             r"diskontgeschäft|wechseleinzug|factoring|bankgeschäfte|zulassung als kreditinstitut|"
             r"verbotene geschäfte|drittstaateneinlagenvermittlung|abwickler|konzernprivileg|§ 2 abs\. 4 kwg|"
             r"bereichsausnahme|merkblatt ausnahme für|grenzüberschreitend betriebenen|darlehenrückkauf|"
             r"kapitalpuffer|geschäftsguthaben|thema: makroaufsicht|thema: erlaubnispflicht"),
    ("solvency", r"\(va\)|versicher|pensionsfonds|pensionskasse|sterbekasse|eiopa|aktuar|zillmerung|"
                 r"sicherungsvermögen|vermögensverzeichnis|deckungsrückstellung|thema: solvabilität|"
                 r"thema: rückstellungen|thema: betriebliche altersversorgung"),
    ("marisk", r"\bmarisk\b|nachhaltigkeitsrisiken"),
]

SOURCE_RULES = {
    "bafin_search": BAFIN_SEARCH_RULES,
    "bis": BIS_RULES,
    "bis_cpmi": BIS_SECONDARY_RULES,
    "bis_fsi": BIS_SECONDARY_RULES,
    "bis_press": BIS_RULES,
    "cssf": [
        # Steuerverordnungen (TAX_ONLY kennt nur Deutsch) und Bank-Rundschreiben.
        (None, r"subscription tax|capital duty|taxe d.abonnement|07/290|14/585|iml 95/120|iml 96/126|iml 98/143"),
        # Altrundschreiben nach eigener Nummer, bevor die in Klammern genannten
        # Änderungsrundschreiben greifen ("as amended by 21/790").
        ("luaifm", r"iml 91/75|26/912"),
        ("cssf18698", r"12/546|11/508|05/185|03/108|22/806|25/883|outsourcing arrangements"),
        ("cssfdistr", r"11/509|07/277|regulation no 20-10|regulation no 15-03|marketing of foreign"),
        ("cssfspecial", r"law of 19 july 1991"),
        # Nummerngenaue Regeln zuerst (Welle 21.11.2026): Berichtswesen, ManCo-
        # Organisation, Vertrieb, ESG, OGAW-Produkte, Spezialfonds. Sie gehen den
        # allgemeinen Stichworten (Fondsmanager, IFM, OGAW) weiter unten vor.
        ("cssfreport", r"21/789|21/790|23/839|15/627|25/871|15/633|23/844|25/894|19/708|"
                       r"self-assessment questionnaire(?!.{0,40}long form)|management letter|separate report|"
                       r"non-authori[sz]ed (funds?|aif)|15/612|02/81|10/467|14/581|task of auditors"),
        ("cssfmanco", r"10-04|11/512|22/811|25/900|16/644|18/697|uci administrators?|\bucia\b|07/308|05/176"),
        ("cssfdistr", r"22/810|22/795|pre-marketing|cross-border (distribution|marketing)|\bcbdf\b|"
                      r"european passport|marketing communications?|management notifications?"),
        (None, r"esg ratings regulation"),
        ("cssfesg", r"24/863|\bsfdr\b|sustainable finance disclosure|fund names?|esg or sustainability"),
        ("cssfucits", r"20/764|26/911|25/877|18/696|performance fees?|master[- ]feeder|stress test scenarios|\bmmfr\b|mmf handbook|"
                      r"14/592|13/559|08/380|08/339|20/736|14/588|14/598|98/144|etfs and other ucits issues|eligible assets|"
                      r"statistical data collection"),
        ("cssfspecial", r"15-07|15-08"),
        ("cssfict", r"20/750|22/828|25/881|26/915|ict and security risk management|"
                    r"informations- und kommunikationstechnologie|psp ict assessment"),
        ("lulmt", r"liquidity management tool|\blmts?\b|26/910|swing pricing|side pocket|redemption gate|anti-dilution"),
        ("cssf24856", r"24/856|nav (calculation )?errors?|non-compliance with (the )?investment rules|"
                      r"investment (restriction|rule) breach|02/77"),
        # AML-Texte für Fonds nennen "IFM": vor die Fondsmanager-Regel. FATF- und
        # EBA-Weiterleitungen fängt die Regel weiter unten ab.
        ("cssfaml", r"^(?![\s\S]*(\bfatf\b|european banking authority|\beba\b))[\s\S]*(aml/cft|money laundering)"),
        ("luaifm", r"law of 17 december 2010|law of 12 july 2013"),
        ("cssf18698", r"18/698|22/806|25/883|outsourcing|substance requirement|conducting officers?|dirigeants?|"
                      r"investment fund managers?(?! and)|\bifms?\b|delegation oversight"),
        # Archivtexte (Welle 7): weitere Stichworte für ältere Fondsrundschreiben.
        ("cssfict", r"ict-related incident|24/847|25/893|cloud computing"),
        ("cssfucits", r"kiid|key investor information|simplified prospectus|packaged retail|"
                      r"material change to an open-ended|14/591"),
        ("cssfmanco", r"remuneration polic"),
        # QA-Prüfung 24.12.2026: Der EU-weite AMLA-Krypto-Bericht auf cssf.lu ist
        # kein luxemburgisches Recht; er gehört zur AMLA-Quelle, nicht zu cssfaml.
        (None, r"amla crypto report"),
        ("cssfaml", r"\bamla\b|obliged entities|transfers of funds|2015/847"),
        # Weiterleitungen internationaler/europäischer AML-Standards (FATF, EBA)
        # sind kein luxemburgisches Recht und entfallen.
        (None, r"\bfatf\b|european banking authority|\beba\b"),
        ("cssfaml", r"12-02|law of 12 november 2004|money laundering|aml/cft|\baml\b|\bcft\b|terrorist financing|"
                    r"financial sanctions?|questionnaire on financial crime|\brc\b.{0,20}\brr\b"),
        # Schwache Stichworte erst nach AML, damit AML-Texte, die SIF/SICAR oder
        # Verwahrstellen nur nennen, bei cssfaml bleiben.
        ("cssfmanco", r"depositar(y|ies)|risk management process"),
        ("cssfucits", r"money market fund|crypto-assets?[^.]{0,40}(collective investment|\bucis?\b)"),
        ("cssfspecial", r"\bsifs?\b|sicars?\b|\braifs?\b|specialised investment fund|"
                        r"reserved alternative investment fund"),
        ("luaifm", r"law of 17 december 2010|law of 12 july 2013|law of 3 march 2026|\b2010 law\b|\b2013 law\b|25/901|"
                   r"part ii uci|\bucits\b|\baifms?\b|\baifs?\b|investment funds?\b|"
                   r"undertakings for collective investment|\bucis?\b|eltif|\bmmfr?\b|money market fund"),
    ],
    # Weitere Luxemburger Quellen (Welle 7, 21.11.2026): das CSSF-Archiv teilt
    # die Regeln des Feeds (wird unten gesetzt); Legilux und Chambre-Dossiers
    # tragen französische Titel.
    "legilux": [
        # Steuer- und Haushaltsgesetze.
        (None, r"imp[ôo]ts? sur (le revenu|la fortune)|taxe d.abonnement|taxe sur la valeur ajout|droits? d.enregistrement|"
               r"droit fixe sur les apports|budget des recettes et des d[ée]penses|droits d.accise|"
               r"coop[ée]ration administrative dans le domaine fiscal|r[ée]serve de compensation"),
        # Sanktionslisten/Embargo-Verordnungen sind kein Fondsrecht.
        (None, r"russie|cr[ií]m[eé]e|s[eé]bastopol|exploration|double usage|exportation|embargo|bi?ens .{0,20}transfert"),
        ("cssfict", r"r[eé]silience op[eé]rationnelle num[eé]rique"),
        # Mantelgesetze: Es zählt der Hauptzweck am Titelanfang, nicht die Liste
        # der mitgeänderten Gesetze (OGA, SICAR, Geldwäsche).
        (None, r"^[\s\S]{0,250}(lettres de gage|services de paiement|monnaie [ée]lectronique|march[ée]s d.instruments financiers|"
               r"commissions d.interchange|indices utilis[ée]s comme indices de r[ée]f[ée]rence|soci[ée]t[ée] europ[ée]enne|"
               r"titres d[ée]mat[ée]rialis[ée]s|prospectus pour valeurs|family office|2013/36|2019/878)|2019/2034|"
               r"point d.acc[eè]s unique europ[ée]en"),
        ("cssfdistr", r"distribution transfrontali[eè]re|2019/1160"),
        ("luaifm", r"^loi du [^:;]{0,30}(concernant les organismes de placement collectif|relative aux gestionnaires de fonds "
                   r"d.investissement alternatifs)|fonds de capital-risque europ[ée]ens|fonds europ[ée]ens d.investissement [àa] long terme"),
        ("cssfspecial", r"fonds d.investissement sp[eé]cialis[eé]s|soci[eé]t[eé]s? d.investissement en capital [aà] risque|"
                        r"fonds d.investissement altern\w+ r[eé]serv[eé]s|sicar"),
        ("cssfaml", r"blanchiment|financement du terrorisme|b[eé]n[eé]ficiaires effectifs|mesures restrictives|"
                    r"registre des fiducies"),
        # Nur Titel, die Fonds oder Fondsmanager nennen; "secteur financier" allein
        # trifft Banken-, Gebühren- und Haushaltsgesetze und bleibt draußen.
        ("luaifm", r"organismes? de placement collectif|gestionnaires? de fonds d.investissement|fonds d.investissement|"
                   r"\bopcvm\b"),
    ],
    "chd": [
        ("cssfspecial", r"fonds d.investissement altern|soci[eé]t[eé] en commandite"),
        ("cssfict", r"r[eé]silience op[eé]rationnelle num[eé]rique"),
        ("cssfaml", r"blanchiment|financement du terrorisme|b[eé]n[eé]ficiaires effectifs|mesures restrictives"),
        ("luaifm", r"organismes? de placement collectif|fonds d.investissement"),
    ],
    "crf_lu": [("cssfaml", r".")],
    # EBA-Feed: Q&As zu den Z-Meldebögen (RESOL, Abwicklungsplanung) gehören
    # zur BRRD — "CCPs" darin ist kein EMIR-Thema, "EBA Taxonomy" die
    # Meldewesen-Taxonomie, nicht die EU-Taxonomie (Q&A 2026_7912 und
    # 2026_7823 landeten am 09.10.2026 bei EMIR bzw. EU-Taxonomie).
    "eba": [
        # QA-Prüfung 07.11.2026: Q&A 2026_7945 (Abzug von Beteiligungen an
        # Versicherern vom CET1, Art. 495a CRR) landete wegen "intragroup
        # transferability" bei der Abwicklungsfähigkeit; Q&A 2026_7830
        # (Zuordnung für den antizyklischen Kapitalpuffer, Art. 140 CRD, Del.
        # VO 1152/2014) wegen "synthetic securitisations" bei der Verbriefung.
        ("crr3", r"(?=[\s\S]*(insurance|versicherung))(?=[\s\S]*(\bcet1\b|deduction|abzug))"),
        ("ebaownfunds", r"countercyclical (capital )?buffer|antizyklische[nr]? (kapital)?puffer|\bccyb\b"),
        ("brrd", r"\btemplates? z ?\.?\d{2}\.\d{2}|\bz ?\.?\d{2}\.\d{2}\b|\bresol\b|resolution planning report"),
        ("itsrep", r"eba taxonomy|reporting taxonomy|taxonomy alignment with its"),
    ],
    # EBA Single Rulebook Q&A: Fragen zu Versicherungsbeteiligungen (CET1-Abzug,
    # Art. 471 CRR) sind Bankenaufsicht, nicht Solvency II.
    # SRB-Meldungen (Abwicklungsplanung, Leitlinien an Banken) gehören zur
    # BRRD/SRMR, nicht zu den EBA-Leitlinien zur Abwicklungsfähigkeit.
    "srb": [
        ("brrd", r"[\s\S]"),
    ],
    "eba_qna": [
        ("crr3", r"(?=[\s\S]*\bcrr\b)(?=[\s\S]*(insurance|versicherung))"),
    ],
}

TYPE_LABELS = {
    "CIRCULAR": ("Rundschreiben", "Circular"),
    "CONSULTATION": ("Konsultation", "Consultation"),
    "GUIDELINE": ("Leitlinien", "Guidelines"),
    "RTS": ("RTS", "RTS"),
    "ITS": ("ITS", "ITS"),
    "Q_AND_A": ("Q&A", "Q&A"),
    "FINAL_REPORT": ("Final Report", "Final report"),
    "STANDARD": ("Standard", "Standard"),
    "GENERAL_DECISION": ("Allgemeinverfügung", "General decision"),
    "ADMINISTRATIVE_PRACTICE": ("Auslegung", "Guidance"),
    "SUPERVISORY_STATEMENT": ("Mitteilung", "Statement"),
    "REGULATION": ("Verordnung", "Regulation"),
    "DIRECTIVE": ("Richtlinie", "Directive"),
    "DELEGATED_REGULATION": ("Delegierte VO", "Delegated regulation"),
    "IMPLEMENTING_REGULATION": ("Durchführungs-VO", "Implementing regulation"),
    "LAW": ("Gesetz", "Law"),
    "LEGISLATIVE_PROPOSAL": ("Gesetzentwurf", "Bill"),
    "COURT_DECISION": ("Urteil", "Court decision"),
    "OTHER": ("Meldung", "News"),
}


# Aufsichtspraxis: Einzelfall-Maßnahmen (Bußgelder, Verwarnungen, Zwangs-
# gelder …) sind keine regulatorischen Updates (NOISE greift), aber ein
# Praxis-Signal — sie landen als eigener "praxis"-Bestand in live.json
# (Seite /praxis; monatlich aggregierter Newsletter).
PRAXIS_RULES = [
    ("bussgeld", r"geldbu(ß|ss)e|bu(ß|ss)geld"),
    ("zwangsgeld", r"zwangsgeld"),
    ("verwarnung", r"verwarn"),
]
# Nur Aufsichtsbehörden veröffentlichen Einzelfall-Maßnahmen; Gesetzgebungs-
# quellen (BGBl, DIP) tragen "Bußgeld" auch in fachfremden Titeln
# ("… papiergebundene Akten in Bußgeldverfahren", Tiergesundheitsrecht).
PRAXIS_SOURCES = {"bafin"}
# Bilanzkontrolle und Emittentenpflichten (Fehlerbekanntmachungen, verspätete
# Finanzberichte, Stimmrechtsmitteilungen) betreffen börsennotierte
# Unternehmen aller Branchen, nicht die Aufsicht über Finanzinstitute.
PRAXIS_EXCLUDE = re.compile(
    r"konzernabschluss|jahresabschluss|lagebericht|halbjahresfinanzbericht|"
    r"jahresfinanzbericht|jahresfinanzinformation|finanzbericht|"
    r"fehlerbekanntmachung|fehler im|bilanzkontrolle|hinweisbekanntmachung|"
    r"stimmrechtsmitteilung|stimmrechte|leitet prüfung|prüfungseinleitung|"
    r"prüfung (für|des|der) (den )?(konzern|jahres)|rechnungslegung|"
    r"ad-hoc|insiderinformation|directors.? dealings|eigengeschäfte von führungskräften", re.IGNORECASE)
# Prüfungsschwerpunkte der Bilanzkontrolle ("Bilanzkontrolle 2027: …") sind
# Aufsichtspraxis (Nutzerentscheidung 03.12.2026), kein Update; sie umgehen
# PRAXIS_EXCLUDE, das nur Fehlerbekanntmachungen einzelner Emittenten trifft.
BILANZKONTROLLE_FOKUS = re.compile(r"^\s*bilanzkontrolle\s+20\d\d\b", re.IGNORECASE)
PRAXIS_WINDOW_DAYS = 365
# Harte Obergrenze: Die BaFin muss eigene Maßnahme-Bekanntmachungen fünf
# Jahre nach Veröffentlichung löschen (u. a. § 125 Abs. 5 WpHG, § 60b
# Abs. 4 KWG). Der Praxis-Export darf deshalb nie Einträge zeigen, die
# älter sind — egal wie groß PRAXIS_WINDOW_DAYS künftig gewählt wird.
# Gilt nur für die Maßnahme-Kategorien (bussgeld/zwangsgeld/verwarnung/
# massnahme); für "rede" gibt es keine gesetzliche Löschpflicht, sie
# unterliegt trotzdem dem allgemeinen PRAXIS_WINDOW_DAYS-Fenster.
PRAXIS_LEGAL_MAX_DAYS = 5 * 365
PRAXIS_MAX = 120

# Reden/Interviews von Aufsichts- und Zentralbank-Vertretern: keine
# Einzelfall-Maßnahme, aber ein Praxis-Signal (Aufsichtsschwerpunkte,
# Erwartungshaltung) — eigene Kategorie "rede", nicht auf PRAXIS_SOURCES
# beschränkt (anders als Bußgeld u. Ä. sind diese Begriffe eindeutig genug,
# um quellenübergreifend zu greifen, außer bei Gesetzgebungsquellen).
# Dieselben Begriffe wie im NOISE-Filter, der solche Titel aus den
# regulatorischen Updates fernhält (s. u.).
PRAXIS_REDE = re.compile(
    r"fireside chat|\binterviews?\b|\bspeech(es)?\b|\bspeaking\b|\bkeynote\b|"
    r"\bspeaks?\b", re.IGNORECASE)


def _praxis_summary(text: Optional[str], limit: int = 360) -> str:
    """Gescrapte Beschreibung für den Praxis-Bestand: ganze Sätze bis ~limit
    Zeichen, damit Begründung und Betragshöhe lesbar ankommen statt mitten im
    Wort abzubrechen."""
    cleaned = _clean(text, 10_000)
    # Reine Metadaten statt Fließtext (ESMA-Library: "Speech — CCP, Speeches")
    # sind keine Kurzbeschreibung: weglassen. Sonst beanstandet die KI-
    # Prüfroutine sie und "repariert" aus einem Rohtext ohne Inhalt (September
    # 2026: frei erfundene Kurztexte zu drei ESMA-Reden).
    if not re.search(r"[.!?…](\s|$)", cleaned):
        return ""
    if len(cleaned) <= limit:
        return cleaned
    # Satzgrenzen nur an Satzzeichen MIT folgendem Leerraum: Punkte in
    # Zahlen ("16.000 Euro") oder Abkürzungen ohne Leerzeichen dürfen den
    # Text nicht zerreißen (sonst bleibt z. B. "000 Euro festgesetzt" übrig).
    out = ""
    for part in re.split(r"(?<=[.!?])\s+", cleaned):
        if out and len(out) + len(part) + 1 > limit:
            break
        out = (out + " " + part).strip()
    return out or _clean(cleaned, limit)


def _praxis_category(text: str, url: str = "") -> Optional[str]:
    lowered = text.lower()
    for cat, pattern in PRAXIS_RULES:
        if re.search(pattern, lowered):
            return cat
    # BaFin-Maßnahmenseiten (anonymisierte Maßnahmen nach § 60b KWG u. a.)
    # tragen die Kategorie im URL-Pfad, nicht immer im Titel.
    if "/massnahmen/" in (url or "").lower():
        return "massnahme"
    if BILANZKONTROLLE_FOKUS.search(text):
        return "massnahme"
    m = BAFIN_PRAXIS_URL.search(url or "")
    if m:
        return "rede" if m.group(1).lower() == "reden" else "massnahme"
    return None


# Kein regulatorisches Änderungssignal: Warnungen vor unerlaubten Anbietern,
# Einzelfall-Maßnahmen, Veranstaltungen, Personalien, Newsletter.
NOISE = re.compile(
    r"warnt\s+(?:\w+\s+)?vor|warnungen?\s+vor|betrüger|phishing|"
    r"identitätsmissbrauch|unerlaubte|newsletter|roundtable|"
    r"speaking|speaks?\b|keynote|speech|interview|fireside chat|visits?\b|konferenz|conference|"
    r"moderates|appears before|sets out vision|\bsummit\b|"
    r"call for papers|vacanc|appoint|ernennung|reply form|antwortformular|"
    r"geldbuße|bußgeld|zwangsgeld|verwarnt|workshop|webinar|anmeldung|"
    r"tragic incident|condolence|stakeholder group|stakeholder event|photo gallery|"
    r"anordnung über die vertretung|vertretung der bundesrepublik|"
    # BaFin-Monatsüberblick: verlinkt nur einzeln erfasste Inhalte.
    r"^kompakt (januar|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember) 20\d\d\b|"
    r"stellenausschreibung|management board meeting|"
    # Einzelinstitut-/Einzeladministrator-Meldungen ohne Regelungswirkung für
    # die breite Zielgruppe (nur EIN benanntes Unternehmen betroffen, keine
    # Änderung des Rahmenwerks selbst) — z. B. ESMA-Erklärungen zu einzelnen
    # Benchmark-Administratoren, die den Signifikanz-Schwellenwert erreichen.
    r"erklärung zu signifikanten benchmarks|statement on significant benchmarks|"
    r"notified under article 24|"
    # Zulassung EINES Anbieters (ESMA "authorises EuroCTP as the Consolidated
    # Tape Provider") ändert für die Institute nichts.
    r"\bauthori[sz]es\b[\s\S]{0,60}\bas (the |a )?(consolidated tape provider|benchmark administrator|"
    r"trade repository|credit rating agency)|"
    # Stellungnahmen der Stakeholder-Gruppen (IRSG, OPSG, BSG) zu ESA-
    # Konsultationen sind Eingaben Dritter, keine Aufsichtsdokumente.
    r"\b(irsg|opsg|bsg|smsg)\b[\s\S]{0,20}(response|antwort|stellungnahme)|"
    # QA-Prüfung 02.11.2026: Die CSSF veröffentlicht Konsultationsantworten
    # einzelner Verbände ("Answer to the public consultation – IMMFA") als
    # eigene Dokumente — ebenfalls Eingaben Dritter.
    r"answer to the public consultation|"
    # QA-Prüfung 07.11.2026: Fachliche Empfehlungen der ESAs an die Kommission
    # ("final advice", "technical advice") und deren Anforderung sind Beiträge
    # zu einem laufenden Rechtsetzungsverfahren, noch keine Pflicht für die
    # Institute. Konsultationen zu Entwürfen ("draft technical advice") bleiben.
    r"(?<!draft )technical advice|\bfinal advice\b|"
    # QA-Prüfung 02.11.2026: Urteile zur Flugverbotsliste einzelner
    # Fluggesellschaften (C-482/24 P) betreffen keine Pflichten der Institute.
    r"flight ban list|flugverbotsliste|"
    # Öffentlicher Sektor ohne Bezug zu Instituten (BfDI-Informationsfreiheit,
    # Cybersicherheitsprogramme der Bundesverwaltung).
    r"informationsfreiheit|bundestransparenzgesetz|cybersicherheit der bundesverwaltung", re.IGNORECASE)

# Nur für den BaFin-Sammelbereich: Reden, Interviews und Schwellenwerte eines
# einzelnen Referenzwerts stehen oft nur im Teaser.
SHOW_ALL_TEXT_NOISE = re.compile(
    r"in (seiner|ihrer) rede\b|\brede (beim|bei der|auf dem|anlässlich)\b|im interview\b|gastbeitrag|meinungsbeitrag\b|"
    r"(index|referenzwert)\w*[\s\S]{0,60}schwelle[\s\S]{0,40}überschritten", re.IGNORECASE)
UNLICENSED_WARNING_URL = re.compile(r"/verbrauchermitteilung/unerlaubte/", re.IGNORECASE)

# Veranstaltungsseiten (EIOPA "media/events", EBA "publications-and-media/
# events"): Anhörungen und Präsentationen zu Dokumenten, die selbst eigens
# erfasst werden.
EVENT_URL = re.compile(r"/(media|publications-and-media)/events/", re.IGNORECASE)

# AMLA-Dokumente zum Nichtfinanzsektor (Notare, Immobilienmakler, Güterhändler)
# betreffen die Zielgruppe der Finanzinstitute nicht.
AMLA_NON_FINANCIAL = re.compile(r"non-financial sector|nichtfinanzsektor|nichtfinanziellen sektor",
                                re.IGNORECASE)

# Titel, die ein Regime ausdrücklich nennen, gehen vor Stichwörtern im Teaser:
# ESMA "calls for changes to make MiCA clearer" landete wegen "tokenisation"
# im Teaser bei der DLT-Pilotregelung.
TITLE_RULES = [
    ("vubericht", r"va[-_ ]nb[-_ ]xbrl|nationale[snm]? berichtswesen|\bberversv\b|\bberpensv\b"),
    ("mica", r"\bmica\b|markets in crypto-?assets"),
    # BaFin-Meldeformate der Versicherungsaufsicht (Dateiname "Bafin_VA_NB_XBRL-Taxonomie_1.2.0.zip").
    ("solvency", r"(?:[ _]va[ _]|versicher|solvency).*xbrl|xbrl.*(?:versicher|solvency)"),
]

# Have-Your-Say-Initiativen, deren Startdatum lange zurückliegt, sind kein
# neues Signal: Das Vorhaben ist längst als Rechtsakt erfasst (DORFS-Vorschlag
# 2020, PSD3-Vorschlag 2023) oder versandet.
HYS_MAX_AGE_DAYS = 365

# BaFin-Einzelfall-Maßnahmen gegen ein namentlich genanntes Institut (§ 60b
# KWG, § 84 WpIG, § 57 GwG u. Ä.): kein Rahmenwerk-Update für alle Institute,
# sondern ausschließlich ein Praxis-Signal (s. _praxis_category/PRAXIS_RULES,
# die dieselbe URL bereits als "massnahme" erkennen). Ohne diesen Check
# würde z. B. eine Anordnung gegen ein einzelnes Kreditinstitut (die keine
# Bußgeld-/Zwangsgeld-/Verwarnung-Wörter enthält) fälschlich als allgemeines
# CRR3-Update erscheinen.
INDIVIDUAL_MEASURE_URL = re.compile(r"/massnahmen/", re.IGNORECASE)

# BaFin-Einzelfälle und Reden (Nutzerkorrektur 03.12.2026): Bekanntmachungen
# zu einzelnen Instituten (Widerruf der Erlaubnis, Beendigung der Liquidation),
# Verbrauchermitteilungen zu einzelnen Anbietern und Reden sind Aufsichtspraxis
# und gehören nie unter "Updates", auch nicht über den BaFin-Sammelbereich.
BAFIN_PRAXIS_URL = re.compile(
    r"bafin\.de/.*/Veroeffentlichungen/DE/(Bekanntmachungen|Verbrauchermitteilung|Reden)/", re.IGNORECASE)

# Bußgeld gegen ein namentlich genanntes Unternehmen, englischsprachig: Der
# deutsche NOISE-Filter oben greift nur bei "Bußgeld"/"Geldbuße", die Titel
# der EDPB-Meldungen lauten aber "The Irish Data Protection Commission fines
# Google 403 000 000 EUR" oder "The Spanish DPA fined Securitas Direct
# 100 000 EUR". Entscheidend ist die Kombination aus Bußgeld-Verb und
# Betrag — "Guidelines on administrative fines" bleibt damit relevant.
# Die Währung steht mal hinter, mal vor dem Betrag ("fines Google EUR
# 403 000 000" rutschte am 06.10.2026 als DSGVO-Update durch).
FINE_WITH_AMOUNT = re.compile(
    r"\bfine[sd]?\b[^.]{0,80}?(?:(?:eur|euro|€)\s*\d[\d\s.,]{2,}|"
    r"\d[\d\s.,]{2,}\s*(?:eur|euro|€|million|mio))",
    re.IGNORECASE)

# Have-Your-Say-Initiativen, zu denen es noch nichts gibt: bloß angekündigt
# (kein Entwurf, keine Feedback-Phase) oder aufgegeben. Der Datensatz enthält
# dann nur Kurztitel und Verfahrensstand — die Zusammenfassung wäre geraten,
# und für ein Institut folgt daraus nichts (02.10.2026: zwei CSRD-Einträge
# "Init Planned" als "Gesetzentwurf").
HYS_NOT_YET = re.compile(
    r"verfahrensstand:\s*(init planned|planning workflow|abandoned)", re.IGNORECASE)

# "Konsultation" nur, wenn das Dokument selbst eine ist — nicht, wenn der
# Titel bloß Konsultationen aufzählt oder ankündigt (SRB "publishes the list
# of consultations …" ohne Frist). QA-Prüfung 09.11.2026: auch nicht, wenn
# eine Meldung nur auf eine abgeschlossene Konsultation Bezug nimmt (EBA
# "… extends implementation timelines following consultation feedback").
NOT_A_CONSULTATION = re.compile(
    r"list of (?:\w+ )?consultations|consultations? (?:list|calendar|programme|plan)\b|"
    r"\b(?:following|after)(?: the)? consultation|consultation (?:feedback|responses)\b",
    re.IGNORECASE)

# BaFin veröffentlicht ein Rundschreiben mehrfach: als Rundschreiben-Seite,
# als gleichnamige Download-Seite (URL teils nicht aufrufbar) und als
# erläuternde Meldung. Für den Leser ist das EINE Neuerung.
BAFIN_CIRCULAR_NO = re.compile(r"(rundschreiben|aufsichtsmitteilung|konsultation)\s+(\d{1,2}/20\d{2})", re.IGNORECASE)
BAFIN_CIRCULAR_WINDOW_DAYS = 3

# Die beiden Regeln oben (HYS_NOT_YET, Rundschreiben-Fassungen) entfernen
# Einträge. Sie gelten nur für Dokumente, die nach dem letzten Versand vor
# ihrer Einführung (02.10.2026, 15 Uhr UTC) erstmals gesehen wurden: Ältere
# Einträge stehen in verschickten Newslettern, ihre /u/-Links dürfen nicht
# ins Leere laufen.
STRICT_SINCE = "2026-10-02T15:00:00Z"


EBA_QNA_URL = re.compile(r"/single-rule-book-qa/qna/view/publicId/(\d{4}_\d+)", re.IGNORECASE)


def _eba_qna_id(r) -> Optional[str]:
    """Q&A-Kennung (z. B. 2026_7823), wenn das Dokument eine EBA-Q&A ist."""
    m = EBA_QNA_URL.search(r["canonical_url"] or "")
    return m.group(1) if m else None


def _doc_type(r) -> str:
    """Dokumenttyp für Anzeige und LLM-Kontext. Der EBA-Feed rät den Typ aus
    dem Titel ("… with ITS Requirements" → ITS); eine Q&A bleibt eine Q&A."""
    doc_type = r["document_type"] or "OTHER"
    if _eba_qna_id(r):
        return "Q_AND_A"
    if (doc_type == "CONSULTATION" and not r["consultation_deadline"]
            and NOT_A_CONSULTATION.search(r["title"] or "")):
        return "OTHER"
    return doc_type


def _circular_keys(text: str) -> set:
    """{(Art, Nummer)}: "Konsultation 11/2026" ist nicht "Rundschreiben 11/2026"."""
    return {(art.lower(), no) for art, no in BAFIN_CIRCULAR_NO.findall(text)}


def _circular_duplicates(circulars: dict) -> set:
    """{(Art, Nummer): [(Rang, Datum, Dokument, erstmals gesehen)]} -> Dokumente,
    die entfallen. Unter einer Konsultationsnummer laufen oft mehrere Entwürfe
    (21/2021: fünf Anzeigenverordnungen), daher nur das Paar aus erläuternder
    Meldung (Rang 0) und einem Dokument."""
    out = set()
    for (art, _), group in circulars.items():
        if art == "konsultation" and sorted(g[0] == 0 for g in group) != [False, True]:
            continue
        group = sorted(group)
        keep_iso = group[0][1]
        for _, iso, doc_id, first_seen in group[1:]:
            gap = _days_apart(iso, keep_iso)
            if (gap is not None and gap <= BAFIN_CIRCULAR_WINDOW_DAYS
                    and first_seen >= STRICT_SINCE):
                out.add(doc_id)
    return out


def _bafin_circular_rank(url: Optional[str]) -> int:
    """Welche Fassung bleibt: die erläuternde Meldung (sagt, was sich ändert),
    sonst die Rundschreiben-Seite, zuletzt die Download-Seite."""
    u = (url or "").lower()
    if "/meldung/" in u:
        return 0
    if "/downloads/" in u:
        return 2
    return 1

# Dauerseiten statt Meldungen: Der Bundesbank-Feed „Themen" liefert
# Website-Fachseiten mit dem Datum der letzten Bearbeitung („BAIT / DORA",
# „Liquiditätsverordnung", „Eignungsprüfung", Meldewesen-Wegweiser,
# Sanktionsregime-Seiten). Sie beschreiben den Dauerzustand, nicht eine
# Änderung — kein Update. Der Discovery-Filter (RSS_LINK_EXCLUDE) hält sie
# künftig schon aus der Datenbank; dieser Check entfernt zusätzlich die
# bereits gespeicherten aus dem Export.
from .registry import BUNDESBANK_EVERGREEN

EVERGREEN_URL = re.compile(BUNDESBANK_EVERGREEN, re.IGNORECASE)


# Gesetzgebungsquellen (BGBl, DIP, Gesetze im Internet) decken alle Rechts-
# gebiete ab; generische Muster wie "Verbraucherschutz" oder "Lieferkette"
# treffen dort auch Energie-, Agrar- oder Beamtenrecht.
LEGISLATION_SOURCES = {"bgbl", "dip", "gii"}
SOURCE_RULES["cssf_archive"] = SOURCE_RULES["cssf"]

# ---------------------------------------------------------------- Österreich
# Österreichische Quellen werden ausschließlich österreichischen Rahmenwerken
# zugeordnet. Was noch keins hat, geht in den Sammelbereich "atsonstige"
# (web/lib/live.ts). Neue at*-Rahmenwerke hier vor die letzte Regel setzen.
SOURCE_RULES["ris_at"] = [
    ("atgwg", r"finanzmarkt-geldwäschegesetz|fm-gwg|online-identifikation|sorgfaltspflichtenverordnung|"
              r"geldwäscherei"),
    ("atwiereg", r"wirtschaftliche[nr]? eigentümer|wiereg"),
    ("atrisiko", r"kreditinstitute-risikomanagementverordnung|\bki-rmv\b|immobilienfinanzierungsmaßnahmen-verordnung|\bkim-v\b"),
    ("atbwg", r"bankwesengesetz|\bbwg\b|kapitalpuffer-verordnung|crr-begleitverordnung|eigentümerkontrollverordnung"),
    ("atsonstige", r"[\s\S]"),
]
SOURCE_RULES["bmf_at"] = [("atwiereg", r"[\s\S]")]

# ---------------------------------------------------------------- Schweiz
# Welle 10 (28.11.2026). Schweizer Quellen werden ausschliesslich über diese
# Regeln den ch*-Rahmenwerken zugeordnet (EXCLUSIVE_SOURCES). Reihenfolge =
# Vorrang: erst Ausschlüsse (None), dann spezifische Rundschreiben/Normen, zuletzt
# die breiteren Themenwörter. Schwache Wörter ("bank", "finma", "klima") stehen
# bewusst nirgends allein.
CH_DROP = (
    # Personalien, Einzelfälle, Verfahren, Veranstaltungen, Statistik, Verbandsleben
    r"verlässt die finma|neues mitglied|\bgewählt (zum|zur|als)\b|personalstruktur|geschäftsleitung:|übernahmekommission|"
    r"enforcementverfahren|schliesst enforcement|dekotierung|sanktionsbescheid|untersuchung in sachen|"
    r"aktualisierte sanktionsmeldung|neumitglied|neue mitglieder|generalversammlung|asset management day|"
    r"wächst weiter|kopf des monats|medienlunch|marktbericht|jahresbericht|geschäftsbericht|"
    r"treffen mit|trifft sich mit|von-wattenwyl|bitcoin-etf|"
    # Einzelinstitute: Krisenpläne einzelner Banken sind Aufsichtspraxis, keine Regeländerung
    r"krisenvorbereitung der ubs|notfall- und stabilisierungspläne von|abwicklungsfähigkeit der ubs|"
    r"änderungen an regelungen zu personal und verwaltungsrat der finma|"
    # Cyber-Vorfälle und Strafverfolgung Einzelner, Awareness
    r"\bpublica\b|festnahmen|hausdurchsuchung|zerschlagung|ransomware-gruppe|cyber security month|cyber week|"
    r"effizienz der verwaltung|"
    # Steuern (Nutzerentscheidung 02.09.2026) und Sozialversicherung ausserhalb BVG/VAG
    r"automatische[rn]? informationsaustausch|besteuerung|steuerlich|steuerrecht|steuerreform|steuerabkommen|krankenversicher|unfallversicher|sozialversicherungsabkommen|\bahv\b|"
    r"invalidenversicherung|mutterschaft|pflegeversicherung|"
    # Reden/Artikel
    r"\b(referat|rede|vortrag) (von|des|der|zum|zur)\b|"
    # Stellungnahmen der Aufsicht zu laufenden Vernehmlassungen
    r"\bbegrüsst\b")
CH_RULES = [
    (None, CH_DROP),
    # Spezifische Rundschreiben und Normen zuerst.
    ("chident", r"2016/7|video- und online-identifizierung|online-identifizierung|\be-id\b|"
                r"elektronische[rn]? identit|bgeid"),
    ("chnachhalt", r"2026/1\b|naturbezogene finanzrisik|greenwashing|05/2021|nachhaltigkeitsbericht|"
                   r"nachhaltigkeitsrisik|nachhaltige finanz|klimarisik|klimaverordnung|climate scores|"
                   r"\bnufg\b|nachhaltige unternehmensführung|sustainable finance"),
    ("chgwg", r"geldwäsch|terrorismusfinanzierung|\bgwg\b|\bgwv\b|gwv-finma|wirtschaftlich berechtigt|"
              r"transparenzregister|transparenz juristischer|\btjpg\b|\btjpv\b|2011/1|sorgfaltspflichten der finanzintermediäre"),
    ("chsanktion", r"embargo|sanktionspaket|sanktionen: (russland|belarus|ukraine)|"
                   r"sanktionen (gegenüber|gegen) (russland|belarus)|russland und belarus|"
                   r"massnahmen gegenüber (russland|belarus)|ukraine-verordnung|belarus-verordnung"),
    ("chcrypto", r"krypto|stablecoin|\bdlt\b|blockchain|zahlungsmittelinstitut|digital assets?|"
                 r"distributed ledger|registerwertrecht|tokenisier"),
    ("chki", r"künstliche[nr]? intelligenz|ki-konvention|\bki\b|ki-modell|ki-anwendung"),
    ("chict", r"2023/1\b|operationelle[rn]? risiken und (operationelle[rn]? )?(resilienz|widerstandsfähigkeit)|operationelle resilienz|cyberrisik|cyber-risik|cyber-resilienz|cybersicherheitsverordnung|cyberangriff|cyber-?attack|cybervorfall|meldepflicht für cyber|\bikt\b|informationssicherheit|\bbacs\b|"
              r"betrugsrisiken|digitale betrug|quantum|datenabfluss"),
    # Versicherer-Rundschreiben vor den allgemeinen Themenwörtern.
    ("chvag", r"corporate governance\s*[–-]\s*versicherer|tarifierung\s*[–-]\s*berufliche vorsorge|"
              r"betriebsrechnung berufliche vorsorge"),
    ("chauslag", r"2018/3\b|auslagerung|outsourcing|2017/1\b|corporate governance"),
    ("chfinmag", r"\bfinmag\b|finanzmarktaufsichtsgesetz|direktübermittlung|2017/6\b|amtshilfe|"
                 r"art\. 42c|25\.071"),
    ("chdsg", r"datenschutz|\bdsg\b|\bedöb\b|personendaten"),
    ("chkonsol", r"2025/4\b|konsolidierte aufsicht"),
    ("chtbtf", r"too big to fail|\btbtf\b|systemrelevant|verantwortlichkeitsregime|liquidity backstop|"
               r"\bplb\b|notfallplan|stabilisierungsplan|ausländischer beteiligungen|26\.027"),
    ("chdepo", r"einlagensicherung|esisuisse|einlegerliste|bankinsolvenz|abwicklungsplanung|"
               r"sanierungs- und abwicklung"),
    ("chverhalten", r"2025/2\b|verhaltenspflichten"),
    ("chbvg", r"berufliche vorsorge|\bbvg\b|\bbvv ?[23]\b|\boak\b|vorsorgeeinrichtung|pensionskasse|"
              r"mindestzinssatz|säule 3a|freizügigkeit|vorsorgeguthaben"),
    ("chvag", r"versicherungsaufsicht|versicherungsunternehmen|versicherer|versicherungsvermittl|\bvag\b|\bavo\b|schweizer solvenztest|\bsst\b|rückversicher|2024/2\b|2025/3\b"),
    ("chsix", r"six exchange regulation|six swiss exchange|kotierungsreglement|ad hoc-publizität|"
              r"ad-hoc-publizität|regelmeldepflicht|offenlegung von beteiligungen|finfrag|finfrav|"
              r"finanzmarktinfrastruktur|börsengesetz|marktverhaltensregeln|insiderhandel|kursmanipulation|"
              r"regulatory board|prospektprüfstelle"),
    ("chkag", r"kollektivanlage|\bkag\b|\bkkv\b|\bl-qif\b|fondsleitung|\bsicav\b|\bsicaf\b|"
              r"anlagefonds|limited qualified investor fund"),
    ("chnarilo", r"nachrichtenlos|\bnarilo\b"),
    ("chhypo", r"hypothek|antizyklische[rn]? (kapital)?puffer|pfandbrief"),
    ("chkkg", r"konsumkredit|\bkkg\b|\bvkkg\b"),
    ("chzahlung", r"instant[- ]?(zahlung|payment)|\bsic5?\b|swiss payment standards|qr-rechnung"),
    ("chsnb", r"nationalbankgesetz|nationalbankverordnung|\bnbg\b|\bnbv\b|mindestreserven"),
    ("chbeg", r"bucheffekten"),
    ("chbankrs", r"2019/2\b|zinsrisiken|eigenmittel|liquiditätsverordnung|\bliqv\b|\berv\b|"
                 r"risikoverteilung|basel iii|bankenverordnung|\bbankv\b|bankengesetz|\bbankg\b|"
                 r"banken und wertpapierhäuser|2008/21|2015/2\b|rechnungslegung"),
    ("chfidleg", r"fidleg|fidlev|\bfinig\b|\bfiniv\b|finanzdienstleistungsgesetz|finanzinstitutsgesetz|"
                 r"vermögensverwalt|wertpapierhäus|\btrustees?\b|beraterregister|ombudsstelle|"
                 r"basisinformationsblatt|prospekt"),
]
CH_SOURCES = {"finma", "finma_docs", "ch_admin", "six_regulation", "oak_bv", "amas", "fedlex"}
for _src in ("finma", "finma_docs", "ch_admin"):
    SOURCE_RULES[_src] = CH_RULES
# SIX: alles, was keine Einzelfall-Meldung ist, gehört zu den Marktverhaltensregeln.
SOURCE_RULES["six_regulation"] = [(None, CH_DROP), ("chsix", r"[\s\S]")]
# OAK BV: ausschliesslich berufliche Vorsorge.
# Papiere an Aufsichtsbehörden, Revisionsstellen und Experten treffen keine Institute.
SOURCE_RULES["oak_bv"] = [
    (None, r"aufsichtsbehörden|revisionsstelle|qualitätssicherung in der revision|zulassung von experten|"
           r"einordnung (der|von) experten"),
    ("chbvg", r"[\s\S]"),
]
# AMAS: Verbandsmeldungen ohne Regelungsbezug fallen weg.
SOURCE_RULES["amas"] = [
    (None, CH_DROP),
    ("chnachhalt", r"sustainable finance|nachhaltigkeit|greenwashing"),
    ("chkag", r"kollektivanlage|\bkag\b|fondsrecht|musterdokument|richtlinie|selbstregulierung|t\+1|settlement"),
    ("chfidleg", r"fidleg|finig|vermögensverwalt|vermögensverwaltung"),
]
# Fedlex: Titel beginnen mit dem Kurznamen des Erlasses (siehe FEDLEX_ACTS).
SOURCE_RULES["fedlex"] = [
    ("chsanktion", r"^embg\b"),
    ("chgwg", r"^(gwg|gwv|gwv-finma|tjpg|tjpv)\b"),
    ("chfidleg", r"^(fidleg|fidlev|finig|finiv)\b"),
    ("chkag", r"^(kag|kkv)\b"),
    ("chbankrs", r"^(bankg|bankv|erv|liqv|offv|relv|hbev|lrov|krev|marv|rvv|insv|abv)\b"),
    ("chfinmag", r"^aufsichtsprüfverordnung\b"),
    ("chvag", r"^(vag|avo)\b"),
    ("chbvg", r"^(bvg|bvv 2)\b"),
    ("chsix", r"^(finfrag|finfrav)\b"),
    ("chfinmag", r"^finmag\b"),
    ("chdsg", r"^(dsg|dsv)\b"),
    ("chict", r"^(isg|cybersicherheitsverordnung)\b"),
    ("chsnb", r"^(nbg|nbv)\b"),
    ("chkkg", r"^(kkg|vkkg)\b"),
    ("chbeg", r"^beg\b"),
    ("chhypo", r"^pfg\b"),
]
# Quellen, deren Dokumente nur über ihre SOURCE_RULES zugeordnet werden
# (kein Fallback auf FRAMEWORK_RULES): CSSF-Schreiben gehören nicht in
# EU-Rahmenwerke wie DORA, die alle Zielgruppen sehen.
EXCLUSIVE_SOURCES = {"cssf", "cssf_archive", "legilux", "chd", "crf_lu",
                     "finma", "finma_docs", "ch_admin", "six_regulation", "oak_bv", "amas", "fedlex",
                     "ris_at", "bmf_at"} | UK_SOURCES
OFFTOPIC_DE = re.compile(
    r"beamten|besoldung|energiewirtschaft|energiebereich|agrar|tiergesundheit|"
    r"tierarznei|tierschutz|lebensmittel|landwirtschaft|forst|jagd|fischerei|"
    r"straßenverkehr|kraftfahr|bundeswehr|soldaten|wehrpflicht|aufenthaltsgesetz|"
    r"schulgesetz|hochschul|kindergeld|elterngeld|rentenversicherung|krankenversicherung|"
    r"pflegeversicherung|arzneimittel|krankenhaus|baugesetz|mietrecht|"
    r"telekommunikation|rundfunk|postgesetz", re.IGNORECASE)


# Steuerrecht ist nicht Gegenstand des Radars (Nutzerentscheidung
# 02.09.2026), auch wenn Finanzinstitute betroffen sind: Besteuerung,
# Steuerarten, Verrechnungspreise. Steuer-MELDEpflichten der Institute
# (CRS/DAC8/KStTG) bleiben über das Rahmenwerk "crs" erfasst.
TAX_ONLY = re.compile(
    r"\bbesteuerung\b|einkommensteuer|umsatzsteuer|mehrwertsteuer|körperschaftsteuer|"
    r"gewerbesteuer|erbschaftsteuer|schenkungsteuer|grunderwerbsteuer|kapitalertragsteuer|"
    r"abgeltungsteuer|mindeststeuer|mindestbesteuerung|globe-informationen|"
    r"verrechnungspreis|transfer pricing|\bvat\b|value added tax|"
    r"doppelbesteuerung|steueränderungsgesetz|jahressteuergesetz", re.IGNORECASE)

# Sanktionslisten-Pflege (Nutzerentscheidung 02.11.2026): Durchführungs-
# verordnungen zu Sanktionsregimen nehmen nur Personen auf, streichen sie oder
# ändern ihre Angaben — das übernehmen die Screening-Listen der Institute
# automatisch. Neue Pakete und inhaltliche Änderungen kommen als Verordnung
# des Rates und bleiben Updates.
SANCTIONS_LISTING = re.compile(
    r"^\s*(durchführungsverordnung|commission implementing regulation|"
    r"council implementing regulation|implementing regulation)\b[\s\S]*"
    r"(restriktive[rn]? maßnahmen|spezifische beschränkungen|restrictive measures|"
    r"specific restrictions)", re.IGNORECASE)

# Vertragsgesetze ("Gesetz zu dem Abkommen/der Vereinbarung …") ratifizieren
# Vereinbarungen zwischen Staaten bzw. Behörden. Pflichten der Institute
# entstehen erst durch das Umsetzungsgesetz, das eigens erfasst wird.
TREATY_LAW = re.compile(
    r"^\s*((entwurf eines )?gesetz(es)? zu (dem|der|den)|"
    # 07.11.2026: Bekanntmachungen im BGBl. II zu völkerrechtlichen Verträgen
    # (Vorbehalte, Geltungsbereich, Notenwechsel) lösen keine Pflicht aus.
    r"bekanntmachung (zu (dem|der|den)|über den geltungsbereich|des|der|den)\b)[\s\S]{0,200}?"
    r"(abkommen|vereinbarung|übereinkommen|protokoll|vertrag)", re.IGNORECASE)


LU_SOURCES = {"cssf", "cssf_archive", "legilux", "chd", "crf_lu"}
AT_SOURCES = {"ris_at", "bmf_at"}
# Schweizer und Luxemburger Scraper-Treffer, deren URL schon kuratiert in data.ts steht, entfallen.
CURATED_DEDUP_SOURCES = LU_SOURCES | CH_SOURCES | AT_SOURCES | UK_SOURCES  # Treffer mit URL aus data.ts entfallen
_CURATED_URLS: Optional[set] = None


def _curated_urls() -> set:
    """URLs, die bereits als kuratierter Eintrag in web/lib/data.ts stehen.
    Luxemburger Scraper-Treffer mit derselben URL werden nicht doppelt gezeigt."""
    global _CURATED_URLS
    if _CURATED_URLS is None:
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                            "web", "lib", "data.ts")
        try:
            with open(path, encoding="utf-8") as f:
                txt = f.read()
        except OSError:
            txt = ""
        _CURATED_URLS = {m.rstrip("/").lower() for m in re.findall(r'url:"(https?://[^"]+)"', txt)}
    return _CURATED_URLS


def curated_hit(source_id: str, url: str) -> bool:
    """True, wenn die URL schon kuratiert in data.ts steht. Britische Adressen
    werden über ukrules.url_key verglichen (legislation.gov.uk hat je Rechtsakt
    mehrere Ansichten)."""
    if source_id in UK_SOURCES:
        return ukrules.url_key(url) in {ukrules.url_key(u) for u in _curated_urls()}
    return url.rstrip("/").lower() in _curated_urls()


OVERRIDES_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "zuordnung.json")


def load_overrides(path: str = OVERRIDES_PATH) -> dict:
    """Geprüfte Einzelzuordnungen {Quell-URL: Rahmenwerk oder None = nicht
    zeigen}. Sie gehen den Regeln vor; Regeln bleiben für neue Meldungen."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)["urls"]


def _classify(text: str, forced: Optional[str] = None,
              source_id: Optional[str] = None,
              title: Optional[str] = None,
              url: Optional[str] = None) -> Optional[str]:
    """title: Originaltitel für den Fachfremd-Filter (Teaser nennen bei
    Finanzgesetzen auch Asylsuchende, Krankenversicherung u. ä.)."""
    if NOISE.search(text) or BILANZKONTROLLE_FOKUS.search(title if title is not None else text):
        return None
    if url and (INDIVIDUAL_MEASURE_URL.search(url) or UNLICENSED_WARNING_URL.search(url)
                or BAFIN_PRAXIS_URL.search(url)):
        return None
    if url and EVENT_URL.search(url):
        return None
    if source_id == "amla" and AMLA_NON_FINANCIAL.search(title if title is not None else text):
        return None
    if url and EVERGREEN_URL.search(url):
        return None
    if FINE_WITH_AMOUNT.search(title if title is not None else text):
        return None
    if source_id in LEGISLATION_SOURCES and OFFTOPIC_DE.search(title if title is not None else text):
        return None
    if TAX_ONLY.search(title if title is not None else text):
        return None
    if SANCTIONS_LISTING.search(title if title is not None else text):
        return None
    if source_id in LEGISLATION_SOURCES and TREATY_LAW.search(title if title is not None else text):
        return None
    if forced:
        return forced
    if source_id in UK_SOURCES:
        return ukrules.classify(title if title is not None else text, text, source_id)
    lowered = text.lower()
    for fw_id, pattern in SOURCE_RULES.get(source_id or "", []):
        if re.search(pattern, lowered):
            return fw_id
    if source_id in EXCLUSIVE_SOURCES:
        return None
    for fw_id, pattern in TITLE_RULES:
        if title and re.search(pattern, title.lower()):
            return fw_id
    for fw_id, pattern in FRAMEWORK_RULES:
        if re.search(pattern, lowered):
            return fw_id
    return None


# Sekundärquelle -> Primärquelle: Dokumente der ESMA Library, zu denen am
# selben Tag (±3 Tage) eine ESMA-News mit ähnlichem Titel existiert, sind
# dieselbe Meldung (Pressemitteilung + Dokument) und entfallen.
SHADOW_SOURCES = {"esma_library": "esma"}
# Quellen derselben Behörde für die Zusammenführung "Pressemitteilung +
# Dokument" (samepub.py): BIS-Publikationslisten und BIS-Pressefeed melden
# dieselbe Veröffentlichung unter verschiedenen Titeln.
SAME_AUTHORITY_SOURCES = {"bis_cpmi": "bis", "bis_fsi": "bis", "bis_press": "bis", "finma_docs": "finma"}
SHADOW_WINDOW_DAYS = 3
# Weitergaben: Eine nationale Aufsicht veröffentlicht die Konsultation einer
# EU-Behörde erneut, meist unter eigenem Rahmenwerk. Das Original hat Vorrang.
REPUBLISHER_SOURCES = {"cssf", "cssf_archive"}
ORIGINAL_SOURCES = {"amla", "eba", "esma", "eiopa"}
REPUBLISH_WINDOW_DAYS = 7
REPUBLISH_MIN_OVERLAP = 0.7
# Nur Meldungen ab dem Schweiz-Start: ältere stehen in verschickten Mails.
CONTENT_DEDUP_SINCE = "2026-11-27T00:00:00Z"
# Von der BaFin wird alles gezeigt (Nutzerentscheidung 29.11.2026): ohne
# KI-Relevanzfilter, ohne Rahmenwerk in den Sammelbereich; die Einordnung
# übernimmt der Impact-Status. NOISE (Warnungen, Termine, Personalien) und
# Einzelmaßnahmen (Aufsichtspraxis) bleiben getrennt. Nur ab jetzt: Altbestand
# würde Website und Newsletter fluten.
SHOW_ALL_SOURCES = {"bafin", "bafin_search"}
SHOW_ALL_SINCE = "2026-11-29T00:00:00Z"


def _curated_entries() -> dict:
    """Kuratierte Einträge aus data.ts je Rahmenwerk: {id: [{d, ti, s, url}]}."""
    path = os.path.join(os.path.dirname(WEB_LIVE_PATH), "data.ts")
    try:
        with open(path, encoding="utf-8") as f:
            txt = f.read()
    except OSError:
        return {}
    out = {}
    parts = re.split(r'^\s*\{ ?id:"([a-z0-9_]+)", ?jur', txt, flags=re.M)
    for fw_id, block in zip(parts[1::2], parts[2::2]):
        # Zugeordnet wird aufs Dach (splitjur); der Dublettenabgleich braucht beide Teile.
        fw_id = "zag" if fw_id == "psd2" else BASE.get(fw_id, fw_id)
        for entry in re.split(r'(?=\bd:"\d\d\.\d\d\.\d{4}")', block)[1:]:
            ti = re.search(r'\bti:\{ ?de:"((?:[^"\\]|\\.)*)"', entry)
            if not ti:
                continue
            s = re.search(r'\bs:\{ ?de:"((?:[^"\\]|\\.)*)"', entry)
            url = re.search(r'\burl:"([^"]+)"', entry)
            out.setdefault(fw_id, []).append({
                "d": entry[3:13], "ti": ti.group(1), "s": s.group(1) if s else "",
                "url": url.group(1) if url else ""})
    return out


# Nur Gültiges in den Bestand (Nutzerentscheidung 29.11.2026). Die Listen der
# Schweizer Quellen reichen Jahre zurück; Zeitgebundenes fällt weg, sobald es
# erledigt ist. shortcut: Titelmuster statt Aufhebungsstatus; ersetzen, wenn
# eine Quelle den Status liefert.
CH_ALWAYS_EXPIRED = re.compile(r"covid|corona", re.IGNORECASE)
CH_TIME_BOUND = re.compile(
    r"konsultation|vernehmlassung|anhörung|\bentwurf|temporär|vorübergehend|übergangsfrist|"
    r"erinnerung|prüfungsschwerpunkte|abschlussprüfungen|(halb)?jahresabschlüsse|^aufhebung|"
    r"stand des (bewilligungs|nachdokumentations)prozess(?![\s\S]*schwellenwert)|fahrplan für den bewilligungsprozess|"
    r"verspäteten gesuchen|aktionsplan für versicherungsvermittl|nächste schritte der finma",
    re.IGNORECASE)
CH_TIME_BOUND_DAYS = 365
# SIX meldet Änderungen an Regularien. Nach drei Jahren stehen sie im geltenden
# Reglement (kuratiert in chsix) oder sind überholt.
CH_NOTICE_MAX_DAYS = {"six_regulation": 3 * 365}


def ch_expired(title: str, published: str, today: str, deadline: Optional[str] = None,
               source: str = "") -> bool:
    age = _days_apart(published, today)
    if CH_ALWAYS_EXPIRED.search(title or "") or (age or 0) > CH_NOTICE_MAX_DAYS.get(source, 10 ** 6):
        return True
    if deadline and deadline[:10] >= today:
        return False
    gap = _days_apart(published, today)
    return bool(gap and gap > CH_TIME_BOUND_DAYS and CH_TIME_BOUND.search(title or ""))


_STOP = {"the", "and", "for", "under", "with", "from", "into", "that", "this",
         "esma", "consultation", "paper", "press", "release", "report", "final"}


def _title_tokens(title: Optional[str]) -> set:
    return {w for w in re.findall(r"[a-zäöüß0-9]{3,}", (title or "").lower())
            if w not in _STOP}


def _is_shadow(title: Optional[str], date_iso: str,
               primaries: List[Tuple[str, set]]) -> bool:
    """True, wenn zu (title, date) eine Primärmeldung mit ähnlichem Titel im
    Zeitfenster existiert (Jaccard >= 0.5 oder ein Titel enthält den anderen)."""
    toks = _title_tokens(title)
    if not toks:
        return False
    for p_date, p_toks in primaries:
        gap = _days_apart(date_iso, p_date)
        if gap is None or gap > SHADOW_WINDOW_DAYS or not p_toks:
            continue
        inter = len(toks & p_toks)
        if inter / len(toks | p_toks) >= 0.5 or inter >= min(len(toks), len(p_toks)):
            return True
    return False


def republications(selected: list) -> set:
    """document_ids von Weitergaben, deren Original ebenfalls ausgewählt ist
    (über Rahmenwerke hinweg, fast gleicher Originaltitel)."""
    def day(r):
        return (r["publication_date"] or r["first_seen_at"] or "")[:10]

    originals = [(day(r), _title_tokens(r["title"])) for r, _, _ in selected
                 if r["source_id"] in ORIGINAL_SOURCES]
    drop = set()
    for r, _, _ in selected:
        if r["source_id"] not in REPUBLISHER_SOURCES or (r["first_seen_at"] or "") < CONTENT_DEDUP_SINCE:
            continue
        toks = _title_tokens(r["title"])
        for o_day, o_toks in originals:
            gap = _days_apart(day(r), o_day)
            if (gap is not None and gap <= REPUBLISH_WINDOW_DAYS and toks and o_toks
                    and len(toks & o_toks) / len(toks | o_toks) >= REPUBLISH_MIN_OVERLAP):
                drop.add(r["document_id"])
                break
    return drop


def show_all(r, kept=frozenset()) -> bool:
    """kept: nachgezogener Altbestand (triage.backlog)."""
    return r["source_id"] in SHOW_ALL_SOURCES and (
        (r["first_seen_at"] or "") >= SHOW_ALL_SINCE or r["document_id"] in kept)


def notice_date(published: Optional[str], first_seen: Optional[str]) -> str:
    """Datum der Meldung. Liegt das Quelldatum in der Zukunft (Tag des
    Inkrafttretens), zählt der Tag, an dem die Meldung erschien."""
    seen = (first_seen or "")[:10]
    if not published or (seen and published[:10] > seen):
        return seen
    return published[:10]


def _days_apart(a: str, b: str) -> Optional[int]:
    from datetime import date as _d
    try:
        da = _d(int(a[:4]), int(a[5:7]), int(a[8:10]))
        db = _d(int(b[:4]), int(b[5:7]), int(b[8:10]))
    except (ValueError, TypeError):
        return None
    return abs((da - db).days)


def _title_key(title: Optional[str]) -> str:
    """Normalisierter Titel für die Dubletten-Erkennung: Groß-/Kleinschreibung,
    Satzzeichen und Anhängsel wie "- Press release" oder "(Updated)" spielen
    keine Rolle (ESMA-News vs. ESMA-Library, CSSF-Aktualisierungen)."""
    t = (title or "").lower()
    t = re.sub(r"\s*[-–:]\s*(press release|pressemitteilung|news)\s*$", "", t)
    t = re.sub(r"\s*\((updated|aktualisiert)\)\s*$", "", t)
    return re.sub(r"\W+", " ", t).strip()


# Zwillings-Verfügungen der BaFin: Dieselbe Regelung erscheint am selben Tag
# zweimal, einmal für Handelsplätze und einmal für OTC-Geschäfte
# (Teilwiderruf Nachhandelstransparenz 27.02.2026). Für die Institute ist das
# eine Meldung; die Fassung für Handelsplätze bleibt.
TWIN_VARIANT = re.compile(r"\b(für )?(handelsplätze|otc-geschäfte)\b")


def _twin_key(title: Optional[str]) -> str:
    return _title_key(TWIN_VARIANT.sub(" ", (title or "").lower()))


# Die BaFin-Expertensuche (bafin_search) listet auch Dokumente, die der
# RSS-Feed (bafin) schon geliefert hat — teils als Download-Seite unter
# anderem Titel. Der RSS-Eintrag bleibt: Er stand womöglich schon in einem
# Newsletter, sein /u/-Link und Slug sollen sich nicht ändern.
BAFIN_REF = re.compile(
    r"(rundschreiben|aufsichtsmitteilung|konsultation)\s+(?:nr\.\s*)?(\d{1,2})/(20\d{2})",
    re.IGNORECASE)
BAFIN_SEARCH_OVERLAP_DAYS = 7


def _bafin_keys(r) -> set:
    """Kennungen eines BaFin-Dokuments: URL, Titel und Nummern wie
    "rundschreiben 6/2026" (führende Null egal)."""
    text = "{} {}".format(r["title"] or "", r["summary"] or "")
    keys = {("url", (r["canonical_url"] or "").lower())}
    if len(_title_key(r["title"])) >= 15:
        keys.add(("title", _title_key(r["title"])))
    keys |= {("ref", m.group(1).lower(), int(m.group(2)), m.group(3))
             for m in BAFIN_REF.finditer(text)}
    return keys


def _bafin_search_overlaps(rows) -> set:
    """document_ids der bafin_search-Zeilen, die ein RSS-Dokument doppeln."""
    rss = {}
    for r in rows:
        if r["source_id"] == "bafin":
            iso = (r["publication_date"] or r["first_seen_at"] or "")[:10]
            for k in _bafin_keys(r):
                rss.setdefault(k, []).append(iso)
    dupes = set()
    for r in rows:
        if r["source_id"] != "bafin_search":
            continue
        iso = (r["publication_date"] or "")[:10]
        for k in _bafin_keys(r):
            if any(k[0] == "url" or (_days_apart(iso, other) or 0) <= BAFIN_SEARCH_OVERLAP_DAYS
                   for other in rss.get(k, [])):
                dupes.add(r["document_id"])
                break
    return dupes


# BaFin-Anhörung vor einer Allgemeinverfügung: Ist die Verfügung zum selben
# Thema erschienen, löst die Anhörung keine Handlung mehr aus und entfällt
# (07.11.2026: Anhörung 18.02. und Teilwiderruf 27.02.2026 zur
# Nachhandelstransparenz; Anhörung 14.09. und Anerkennung 21.10.2026 zum
# österreichischen Systemrisikopuffer). Bewusst nur BaFin; bei EU-Konsultationen
# ist die Zuordnung Entwurf/Endfassung über den Titel zu unsicher.
HEARING_TITLE = re.compile(r"^\s*anhörung\b", re.IGNORECASE)
DECISION_TITLE = re.compile(r"^\s*allgemeinverfügung\b", re.IGNORECASE)
HEARING_MAX_DAYS = 180
HEARING_MIN_OVERLAP = 0.8
_HEARING_STOP = {"anhörung", "allgemeinverfügung", "bezüglich", "geplanten", "eines", "einer",
                 "des", "der", "die", "das", "zur", "zum", "für", "nach", "vor", "erlass",
                 "im", "hinblick", "auf", "in", "und", "von"}


def _hearing_tokens(title: Optional[str]) -> set:
    # Nur der Gegenstand zählt; der Zusatz "im Hinblick auf …" nennt in
    # Anhörung und Verfügung oft unterschiedliche Instrumentenlisten.
    t = TWIN_VARIANT.sub(" ", (title or "").lower()).split(" im hinblick")[0]
    return {w for w in re.findall(r"\w+", t) if len(w) >= 4 and w not in _HEARING_STOP}


def _superseded_hearings(rows) -> set:
    """document_ids von BaFin-Anhörungen, auf die eine Allgemeinverfügung zum
    selben Thema folgte."""
    bafin = [r for r in rows if r["source_id"] in ("bafin", "bafin_search")]
    decisions = [((r["publication_date"] or r["first_seen_at"] or "")[:10], _hearing_tokens(r["title"]))
                 for r in bafin if DECISION_TITLE.search(r["title"] or "")]
    out = set()
    for r in bafin:
        if not HEARING_TITLE.search(r["title"] or ""):
            continue
        iso = (r["publication_date"] or r["first_seen_at"] or "")[:10]
        toks = _hearing_tokens(r["title"])
        if not toks:
            continue
        for d_iso, d_toks in decisions:
            gap = _days_apart(iso, d_iso)
            if gap is None or d_iso < iso or gap > HEARING_MAX_DAYS:
                continue
            if len(toks & d_toks) / len(toks | d_toks) >= HEARING_MIN_OVERLAP:
                out.add(r["document_id"])
                break
    return out


def _de_date(iso: Optional[str]) -> Optional[str]:
    if not iso or not re.match(r"\d{4}-\d{2}-\d{2}", iso):
        return None
    y, m, d = iso[:10].split("-")
    return "{}.{}.{}".format(d, m, y)


def _domain(url: str) -> str:
    host = urlparse(url or "").netloc
    return host[4:] if host.startswith("www.") else host


def _slugify(s: str) -> str:
    """Python-Port von slugify() in web/lib/updates.ts – muss identisch
    slugifizieren, damit exportierte Slugs zu bestehenden URLs passen."""
    import unicodedata
    s = s.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = unicodedata.normalize("NFD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:80].rstrip("-")


def _clean(text: Optional[str], limit: int = 280) -> str:
    if not text:
        return ""
    text = re.sub(r"<[^>]+>", " ", text)
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0] + " …"
    return text


def export_sources(path: Optional[str] = None) -> dict:
    """Schreibt die angebundenen Quellen (Registry) als web/lib/sources.json.

    Das Frontend (Footer + /quellen) rendert daraus die Quellenliste; der
    Export läuft bei jedem `export` mit, damit die Liste aktuell bleibt.
    """
    from .db import utcnow
    from .registry import SOURCES

    path = path or WEB_SOURCES_PATH
    sources = [
        {
            "id": s["source_id"],
            "name": s["name"],
            "authority": s["authority"],
            "jurisdiction": s["jurisdiction"],
            "access": s["discovery_type"],
            "url": s["base_url"],
        }
        for s in SOURCES
        if s.get("enabled")
    ]
    payload = {"generated_at": utcnow(), "sources": sources}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return {"path": path, "sources": len(sources)}


# Tote Primärquellen (Meldung der Überwachung, linkcheck.py): nur der angezeigte
# Link wird ersetzt, die Herkunft ("src") bleibt die der Originaladresse.
MOVED_URLS = {
    "https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Konsultation/2021/kon_03_21_ZAIT.html":
        "https://web.archive.org/web/20240629234339/https://www.bafin.de/SharedDocs/Veroeffentlichungen/DE/Konsultation/2021/kon_03_21_ZAIT.html",
}


def export_web(conn: sqlite3.Connection, path: Optional[str] = None) -> dict:
    path = path or WEB_LIVE_PATH
    sources_info = export_sources()
    from .dedup import ensure_tables as dedup_tables
    dedup_tables(conn)
    rows = conn.execute(
        """SELECT document_id, source_id, external_id, authority, title, document_type,
                  status, publication_date, consultation_deadline, canonical_url, summary,
                  reference_number, first_seen_at
           FROM documents
           WHERE source_id <> 'gii'
             AND document_id NOT IN
                 (SELECT item_id FROM dedup_suppressed WHERE kind='document')
           ORDER BY COALESCE(publication_date, substr(first_seen_at, 1, 10)) DESC""").fetchall()

    from .courts import SOURCES as COURT_SOURCES, judge as judge_courts
    courts = judge_courts(conn)
    from .triage import kept_ids
    kept = kept_ids(conn)
    # Pressemitteilung (curia) entfällt, wenn das Urteil selbst (cjeu) exportiert wird.
    court_cases = {r["reference_number"] for r in rows
                   if r["source_id"] == "cjeu" and r["document_id"] in courts}

    # Aufsichtspraxis-Bestand (Bußgelder, Verwarnungen, Maßnahmen …): läuft
    # als eigene Liste in live.json — bewusst ohne Rahmenwerk, LLM-Summary
    # und Impact, mit Originaltitel, gescrapter Kurzbeschreibung (Hintergrund/
    # Betragshöhe) und Link auf die Primärquelle.
    from datetime import date as _pdate, timedelta as _ptd
    praxis_cutoff = (_pdate.today() - _ptd(
        days=min(PRAXIS_WINDOW_DAYS, PRAXIS_LEGAL_MAX_DAYS))).isoformat()
    praxis = []
    praxis_raws = []  # Rohtexte parallel zu praxis, für die KI-Prüfroutine
    seen_praxis = set()
    praxis_keys = []  # (Titel-Schlüssel, first_seen_at) parallel zu praxis
    for r in rows:
        if r["source_id"] in COURT_SOURCES:
            continue
        praxis_text = "{} {}".format(r["title"] or "", r["summary"] or "")
        if r["source_id"] in PRAXIS_SOURCES:
            cat = _praxis_category(praxis_text, r["canonical_url"] or "")
        elif r["source_id"] not in LEGISLATION_SOURCES | UK_SOURCES and PRAXIS_REDE.search(r["title"] or ""):
            cat = "rede"
        else:
            cat = None
        if not cat or (PRAXIS_EXCLUDE.search(praxis_text)
                       and not BILANZKONTROLLE_FOKUS.search(r["title"] or "")):
            continue
        iso = r["publication_date"] or (r["first_seen_at"] or "")[:10]
        date = _de_date(iso)
        if not date or iso < praxis_cutoff:
            continue
        key = (re.sub(r"\W+", " ", (r["title"] or "").lower()).strip(), date)
        if key in seen_praxis:
            continue
        # Korrigierte Neuveröffentlichung derselben Meldung (Tippfehler im
        # Titel, neue URL — z. B. ESMA "speech ath the …"/"speech at the …"):
        # nur die später gesehene Fassung behalten.
        # Bewusst eng (nur Reden, lange Titel, fast identisch), damit
        # "Bank A: Bafin setzt Bußgeld fest"/"Bank B: …" nie verschmelzen.
        twin = None
        if cat == "rede" and len(key[0]) >= 60:
            twin = next((i for i, (k, _) in enumerate(praxis_keys)
                         if k[1] == date and praxis[i]["cat"] == "rede"
                         and SequenceMatcher(None, k[0], key[0]).ratio() >= 0.97), None)
        if twin is not None and (r["first_seen_at"] or "") <= praxis_keys[twin][1]:
            continue
        seen_praxis.add(key)
        entry = {
            "d": date,
            "ti": _clean(r["title"], 200),
            "auth": r["authority"] or _domain(r["canonical_url"]),
            "src": _domain(r["canonical_url"]),
            "url": r["canonical_url"],
            "cat": cat,
        }
        summary = _praxis_summary(r["summary"])
        if summary:
            entry["sum"] = summary
        if twin is not None:
            praxis[twin], praxis_raws[twin] = entry, r["summary"]
            praxis_keys[twin] = (key, r["first_seen_at"] or "")
            continue
        praxis.append(entry)
        praxis_raws.append(r["summary"])
        praxis_keys.append((key, r["first_seen_at"] or ""))
    praxis = praxis[:PRAXIS_MAX]
    praxis_raws = praxis_raws[:PRAXIS_MAX]

    # KI-Prüfroutine: gescrapte Praxis-Kurztexte vor der Veröffentlichung
    # per LLM auf Textfehler prüfen (abgeschnittene Sätze/Zahlen, Artefakte)
    # und beanstandete Texte aus dem Rohtext reparieren (gecacht).
    from .qacheck import check_praxis
    qa_stats = check_praxis(conn, praxis, praxis_raws)

    # Titel erscheinen auf Deutsch (CLAUDE.md) — auch im Praxis-Bestand:
    # englische Rede-/Interview-Titel übersetzen (gecacht je Titel).
    from .summarize import praxis_titles
    german = praxis_titles(conn, [e["ti"] for e in praxis])
    for e in praxis:
        if e["ti"] in german:
            e["ti"] = german[e["ti"]]

    # Kandidaten sammeln (Regex-Vorfilter + Rahmenwerk-Zuordnung + Datum) …
    def _too_thin(r) -> bool:
        """Titel ohne Aussage (max. zwei Wörter, keine Kennung) und praktisch
        kein Teaser, z. B. CSSF "Circular letter": nichts, was man melden könnte."""
        title = (r["title"] or "").strip()
        words = re.findall(r"\S+", title)
        return (len(words) <= 2 and not re.search(r"\d", title)
                and len((r["summary"] or "").strip()) < 80)

    # Der allgemeine EBA-Feed meldet beantwortete Q&As ohne Rechtsakt und
    # Thema; die Q&A-Quelle (eba_qna) kennt beides ("Legal act: Directive
    # 2014/59/EU (BRRD) — Topic: BRRD Reporting"). Für die Zuordnung dort
    # nachschlagen, sonst entscheiden Zufallswörter im Titel ("CCPs", "Taxonomy").
    qna_meta = {r["reference_number"]: r["summary"] or "" for r in rows
                if r["source_id"] == "eba_qna" and r["reference_number"]}
    feed_qna = {_eba_qna_id(r) for r in rows if r["source_id"] == "eba"} - {None}

    from datetime import date as _hdate
    _hys_today = _hdate.today().isoformat()
    # Pressemitteilungen am Tag einer BIS-Publikation kündigen genau diese an.
    bis_pub_days = {(r["publication_date"] or "")[:10] for r in rows
                    if r["source_id"] in ("bis", "bis_cpmi", "bis_fsi")
                    and r["publication_date"]}
    bafin_search_dupes = _bafin_search_overlaps(rows) | _superseded_hearings(rows)
    overrides = load_overrides()
    candidates = []
    for r in rows:
        if _too_thin(r):
            continue
        if r["document_id"] in bafin_search_dupes:
            continue
        if (r["source_id"] == "bis_press" and r["publication_date"]
                and r["publication_date"][:10] in bis_pub_days):
            continue
        # AMLA-Einträge ohne extrahiertes Seitendatum sind Slug-Platzhalter
        # (Seite noch nicht geladen) – für den High-Level-Feed auslassen.
        if r["source_id"] == "amla" and not r["publication_date"]:
            continue
        # DIP-Vorgänge ohne amtlichen Abstract: Der Zusammenfassungs-Prompt
        # hätte nur den Gesetzestitel als Grundlage und erfände den Inhalt
        # (Beispiel 22.09.2026: "Gesetz zur Stärkung der strafrechtlichen
        # Verfolgung von Geldwäsche und Steuerhinterziehung" – ein noch nicht
        # beratener Fraktionsentwurf, zu dem die Zusammenfassung Maßnahmen
        # behauptete, die nirgends belegt sind). Ohne Abstract kein Eintrag.
        if r["source_id"] == "dip" and not (r["summary"] or "").strip():
            continue
        # EBA-Q&A: nur beantwortete Fragen ("Final Q&A") sind eine Auslegung,
        # an der sich ein Institut ausrichten muss. Eine zurückgewiesene Frage
        # ("Rejected question": die EBA sieht keinen Klärungsbedarf) und eine
        # noch offene Einreichung ("Question under review") enthalten keine
        # Antwort — daraus folgt keine Handlungspflicht, also kein Update.
        if r["source_id"] == "eba_qna" and (r["status"] or "").upper() != "FINAL":
            continue
        # Dieselbe Q&A kam schon über den EBA-Feed: nur einmal melden.
        if r["source_id"] == "eba_qna" and r["reference_number"] in feed_qna:
            continue
        if (r["source_id"] == "hys" and HYS_NOT_YET.search(r["summary"] or "")
                and (r["first_seen_at"] or "") >= STRICT_SINCE):
            continue
        hys_age = (_days_apart(r["publication_date"][:10], _hys_today)
                   if r["source_id"] == "hys" and r["publication_date"] else None)
        if hys_age is not None and hys_age > HYS_MAX_AGE_DAYS:
            continue
        if r["source_id"] in CH_SOURCES and ch_expired(
                r["title"], notice_date(r["publication_date"], r["first_seen_at"]),
                _hys_today, r["consultation_deadline"], r["source_id"]):
            continue
        if r["source_id"] in UK_SOURCES and notice_date(r["publication_date"], r["first_seen_at"]) < UK_SINCE:
            continue
        if (r["source_id"] in CURATED_DEDUP_SOURCES and r["canonical_url"]
                and curated_hit(r["source_id"], r["canonical_url"])):
            continue
        # Dokumente der AMLA-Website gehören immer zum AMLA-Rahmenwerk;
        # Titel wie "Consultation on the draft RTS on Customer Due
        # Diligence" nennen weder Behörde noch Stichworte eindeutig.
        if r["source_id"] in COURT_SOURCES:
            court = courts.get(r["document_id"])
            date = _de_date(notice_date(r["publication_date"], r["first_seen_at"]))
            if court and date:
                candidates.append((r, court["framework"], date))
            continue
        if r["source_id"] == "curia" and court_cases & set(
                re.findall(r"\b[CT]-\d+/\d+\b", r["reference_number"] or "")):
            continue
        qna_id = _eba_qna_id(r)
        fw_id = _classify(
            "{} {} {}".format(r["title"] or "", r["summary"] or "",
                              qna_meta.get(qna_id, "") if qna_id else ""),
            forced="amla" if r["source_id"] == "amla" else None,
            source_id=r["source_id"], title=r["title"], url=r["canonical_url"])
        # Der Titel läuft durch NOISE (Warnungen, Termine, Personalien). Nur
        # der Titel: Teaser nennen "Anmeldung" o. ä. auch bei echten Meldungen.
        if not fw_id and show_all(r, kept) and not SHOW_ALL_TEXT_NOISE.search(r["summary"] or "") and _classify(
                r["title"] or "", forced="sonstige", source_id=r["source_id"], title=r["title"], url=r["canonical_url"]):
            fw_id = "sonstige"
        override = overrides.get(r["canonical_url"], False)
        if override is None:
            continue
        fw_id = override or fw_id
        if not fw_id:
            # Britische Meldungen ohne Rahmenwerk nie in einen Sammelbereich.
            if not FULL_EXPORT or r["source_id"] in UK_SOURCES:
                continue
            # Vollexport: bereits als einschlägig bewertet, aber ohne Rahmenwerk → Sammelbereich (keine Neubewertung)
            if not conn.execute("SELECT 1 FROM llm_relevance WHERE document_id=? AND relevant=1",
                                (r["document_id"],)).fetchone():
                continue
            fw_id = "sonstige"
        date = _de_date(notice_date(r["publication_date"], r["first_seen_at"]))
        if not date:
            continue
        candidates.append((r, fw_id, date))

    # … dann per LLM auf regulatorische Relevanz prüfen (gecacht; ohne
    # OPENROUTER_API_KEY gelten alle Kandidaten als relevant).
    from .llmfilter import api_key, classify as llm_classify
    relevance = llm_classify(conn, [
        (r["document_id"], "{}{} – {}".format(
            LLM_BIS_PREFIX if r["source_id"] in BIS_SOURCES
            else LLM_CH_PREFIX if r["source_id"] in CH_SOURCES
            else LLM_UK_PREFIX if r["source_id"] in UK_SOURCES else "",
            _clean(r["title"], 200), _clean(r["summary"])))
        for r, _, _ in candidates if r["source_id"] not in COURT_SOURCES])

    from .big4 import related_articles

    # Erst auswählen (Relevanz + Kappung je Rahmenwerk), dann nur für die
    # tatsächlich exportierten Einträge LLM-Zusammenfassungen erzeugen.
    # Einträge mit noch offener Frist (Konsultationen) haben Vorrang vor
    # datumsneueren Meldungen, damit laufende Fristen die Kappung überleben.
    from datetime import date as _date
    today_iso = _date.today().isoformat()

    def _deadline_open(r):
        dl = r["consultation_deadline"]
        return bool(dl and dl[:10] >= today_iso)

    # Primärmeldungen je Rahmenwerk für die Schatten-Prüfung (ESMA-News).
    primaries = {}
    for r, fw_id, _ in candidates:
        if r["source_id"] in SHADOW_SOURCES.values():
            primaries.setdefault((r["source_id"], fw_id), []).append(
                ((r["publication_date"] or r["first_seen_at"] or "")[:10],
                 _title_tokens(r["title"])))

    from datetime import timedelta as _td
    recent_from = (_date.today() - _td(days=RECENT_DAYS)).isoformat()

    def _is_recent(r):
        return (r["publication_date"] or r["first_seen_at"] or "")[:10] >= recent_from

    def _cap(fw_id):
        if FULL_EXPORT:
            return 10 ** 9
        return MAX_PER_FRAMEWORK_BY_ID.get(fw_id, MAX_PER_FRAMEWORK)

    selected = []
    per_fw = {}  # nur ältere Meldungen; Vorauswahl mit Reserve für Dubletten
    seen_titles = set()  # Netz und doppelter Boden neben dedup_suppressed
    for prio in (True, False):
        for r, fw_id, date in candidates:
            if _deadline_open(r) is not prio:
                continue
            primary_src = SHADOW_SOURCES.get(r["source_id"])
            if primary_src and _is_shadow(
                    r["title"], (r["publication_date"] or r["first_seen_at"] or "")[:10],
                    primaries.get((primary_src, fw_id), [])):
                continue
            if (not relevance.get(r["document_id"], True) and not show_all(r, kept)
                    and r["document_id"] not in courts):
                continue
            recent = _is_recent(r)
            if not recent and per_fw.get(fw_id, 0) >= 2 * _cap(fw_id):
                continue
            title_key = (fw_id, _twin_key(r["title"]))
            if title_key in seen_titles:
                continue
            seen_titles.add(title_key)
            if not recent:
                per_fw[fw_id] = per_fw.get(fw_id, 0) + 1
            selected.append((r, fw_id, date))

    # Dasselbe BaFin-Rundschreiben in mehreren Fassungen (auch über
    # Rahmenwerke hinweg): nur die bestplatzierte Fassung bleibt. Bewusst
    # erst NACH der Auswahl — so ist die behaltene Fassung garantiert eine,
    # die auch exportiert wird (Relevanzfilter, Kappung je Rahmenwerk).
    from .fulltext import fetch_fulltext
    circulars = {}
    for r, fw_id, _ in selected:
        if r["source_id"] not in ("bafin", "bafin_search"):
            continue
        rank = _bafin_circular_rank(r["canonical_url"])
        numbers = _circular_keys("{} {}".format(r["title"] or "", r["summary"] or ""))
        # Die erläuternde Meldung nennt die Nummer oft erst im Text ("In
        # ihrem Rundschreiben gibt die Bafin bekannt …"): Volltext (gecacht).
        if (not numbers and rank == 0
                and re.search(r"rundschreiben|aufsichtsmitteilung|/meldung/",
                              (r["canonical_url"] or "").lower())):
            numbers = _circular_keys(fetch_fulltext(conn, r["document_id"], r["canonical_url"]) or "")
        # Eine Sammelmeldung zu mehreren Rundschreiben ersetzt keines davon.
        if rank == 0 and len(numbers) != 1:
            continue
        iso = (r["publication_date"] or r["first_seen_at"] or "")[:10]
        for key in numbers:
            circulars.setdefault(key, []).append(
                (rank, iso, r["document_id"], r["first_seen_at"] or ""))
    circular_dupes = _circular_duplicates(circulars)
    selected = [x for x in selected if x[0]["document_id"] not in circular_dupes]

    # Pressemitteilung + Dokument derselben Veröffentlichung (unterschiedliche
    # Titel): nur eine Fassung bleibt (LLM-geprüft, gecacht; samepub.py).
    from .samepub import duplicates as samepub_duplicates
    same_pub = samepub_duplicates(conn, selected, _doc_type, _days_apart, _clean)
    selected = [x for x in selected if x[0]["document_id"] not in same_pub]
    again = republications(selected)
    selected = [x for x in selected if x[0]["document_id"] not in again]

    # Kappung je Rahmenwerk erst jetzt, nach den Dubletten: ältere Meldungen
    # bis zur Grenze, jüngere (RECENT_DAYS) vollständig.
    older = {}
    capped = []
    for x in selected:
        r, fw_id, _ = x
        if not _is_recent(r):
            if older.get(fw_id, 0) >= _cap(fw_id):
                continue
            older[fw_id] = older.get(fw_id, 0) + 1
        capped.append(x)
    selected = capped

    # Big-4-/Kanzlei-Beiträge vor der Zusammenfassung ermitteln, damit deren
    # Titel als Relevanz-Kontext in die LLM-Zusammenfassung einfließen können.
    adv_by_doc = {}
    for r, fw_id, _ in selected:
        adv_by_doc[r["document_id"]] = related_articles(
            conn, r["document_id"], fw_id,
            "{} – {}".format(_clean(r["title"], 200), _clean(r["summary"])),
            doc_date=(r["publication_date"] or r["first_seen_at"] or "")[:10] or None)

    # Gemeinsamer Kontext für LLM-Zusammenfassung und LLM-Impact-Einstufung.
    contexts = [
        (r["document_id"],
         "Titel: {}\nTyp: {}\nBehörde: {}\nDatum: {}{}{}\nTeaser: {}{}".format(
             _clean(r["title"], 300),
             _doc_type(r),
             r["authority"] or _domain(r["canonical_url"]),
             date,
             "\nKonsultationsfrist: {}".format(_de_date(r["consultation_deadline"]))
             if _de_date(r["consultation_deadline"]) else "",
             "\nReferenz: {}".format(r["reference_number"])
             if r["reference_number"] else "",
             _clean(r["summary"], 1000) or "(kein Teaser)",
             "\nFachbeiträge dazu: {}".format("; ".join(
                 "{}: {}".format(a["f"], a["ti"])
                 for a in adv_by_doc[r["document_id"]]))
             if adv_by_doc[r["document_id"]] else ""))
        for r, _, date in selected]

    # Für die Zusammenfassung zusätzlich die Original-URL mitgeben: summarize
    # ruft den Volltext der Primärquelle ab (fulltext.py), damit der Inhalt
    # der Meldung stimmt und nicht nur auf dem Teaser basiert.
    urls = {r["document_id"]: courts.get(r["document_id"], {}).get("url") or r["canonical_url"]
            for r, _, _ in selected}
    from .summarize import summarize
    summaries = summarize(conn, [(i, t, urls[i]) for i, t in contexts])

    # Impact-Urteil per LLM (Haiku) nach den Regeln in scraper/IMPACT.md; ohne
    # Urteil greift im Frontend die Dokumenttyp-Heuristik (logic.ts).
    # Bei Sanktionen entscheidet die Art der Änderung (neue Listung vs.
    # Streichung/geänderte Begründung, IMPACT.md Nr. 7) — die steht nicht im
    # Amtsblatt-Titel, sondern erst in der Zusammenfassung aus dem Volltext.
    # Seit 26.11.2026 für alle: Ankündigungsmeldungen (BaFin „veröffentlicht
    # Rundschreiben“) tragen den Inhalt erst in der Zusammenfassung, die
    # auch die verlinkten Dokumente einbezieht.
    fw_of = {r["document_id"]: fw_id for r, fw_id, _ in selected}
    from .impact import assess
    impacts = assess(conn, [
        (i, "{}\nZusammenfassung: {}".format(t, summaries[i]["de"])
         if i in summaries else t)
        for i, t in contexts])

    updates = {}
    matched = 0
    advisory = 0
    summarized = 0
    for r, fw_id, date in selected:
        bucket = updates.setdefault(fw_id, [])
        de, en = TYPE_LABELS.get(_doc_type(r), TYPE_LABELS["OTHER"])
        title = _clean(r["title"], 200)
        # Verständliche Zusammenfassung (bis zu 3 Absätze) aus dem LLM;
        # Fallback ist der bereinigte Original-Teaser.
        llm = summaries.get(r["document_id"])
        if llm:
            summarized += 1
        summary = _clean(r["summary"])
        # Verständliche Titel bleiben laut DESIGN.md in Originalsprache;
        # kryptische (Regel-IDs, Aktenzeichen) ersetzt der beschreibende
        # LLM-Anzeigetitel. Der Slug ("sl") bleibt am Original-Titel
        # verankert, damit URLs und Newsletter-Dedup stabil bleiben.
        ti = (llm or {}).get("ti") or {"de": title, "en": title}
        # Das Modell hängt gelegentlich das Publikationsdatum als vermeintliche
        # Kennung an ("… (07.10.2026)") — das Datum steht ohnehin am Eintrag.
        ti = {k: re.sub(r"\s*\(\d{1,2}\.\d{1,2}\.\d{4}\)\s*$", "", v) or v
              for k, v in ti.items()}
        entry = {
            "d": date,
            "t": {"de": de, "en": en},
            "src": _domain(r["canonical_url"]),
            "ti": ti,
            "sl": _slugify(title),
            "s": {"de": llm["de"], "en": llm["en"]} if llm
                 else {"de": summary, "en": summary},
            "url": r["canonical_url"],
        }
        imp = impacts.get(r["document_id"])
        if imp:
            entry["imp"] = imp
        court = courts.get(r["document_id"])
        if court:
            entry["url"] = court["url"]
            if court["title"]:
                entry["ti"] = {"de": court["title"], "en": ti.get("en") or title}
        entry["url"] = MOVED_URLS.get(entry["url"], entry["url"])
        published = (r["publication_date"] or "")[:10]
        if published and _de_date(published) != date:
            entry["eff"] = _de_date(published)
        if r["source_id"] == "fedlex":
            fixed = fedlex_display(r["title"])
            if fixed:
                entry.update(fixed)
        deadline = _de_date(r["consultation_deadline"])
        if deadline:
            entry["deadline"] = deadline
        ref = r["reference_number"]
        if ref and len(ref) <= 40 and not ref.startswith("/"):
            entry["refnum"] = ref
        # Big-4-Fachbeiträge, die genau diese Meldung kommentieren (LLM-geprüft).
        adv = adv_by_doc.get(r["document_id"]) or []
        if adv:
            entry["adv"] = adv
            advisory += len(adv)
        bucket.append(entry)
        matched += 1

    # Dubletten über Quellen und Sprachen hinweg, auch gegen data.ts: verglichen
    # werden die deutschen Anzeigetitel (samepub.py).
    from .samepub import content_duplicates
    fresh_urls = {r["canonical_url"] for r, _, _ in selected
                  if (r["first_seen_at"] or "") >= CONTENT_DEDUP_SINCE}
    matched -= content_duplicates(conn, updates, _curated_entries(), fresh_urls)

    from .db import utcnow
    payload = {"generated_at": utcnow(), "updates": route_updates(updates), "praxis": praxis}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    # Einschlägigkeit: Anforderungsanalyse für neue Updates (scope.py, eigenes
    # Wochenbudget) und wöchentlich die EZB-Liste der beaufsichtigten Institute.
    # Fehler hier dürfen den Export nie verhindern.
    if os.path.abspath(path) == os.path.abspath(WEB_LIVE_PATH):
        try:
            from .scope import analyze as scope_analyze
            scope_analyze(conn)
        except Exception as e:  # noqa: BLE001
            print("Anforderungsanalyse übersprungen: {}".format(e))
        try:
            from .ecblist import export as ecb_export
            ecb_export()
        except Exception as e:  # noqa: BLE001
            print("EZB-Liste übersprungen: {}".format(e))
    return {"path": path, "frameworks": len(updates), "updates": matched,
            "praxis": len(praxis), **qa_stats,
            "advisory": advisory, "summarized": summarized,
            "impact_rated": len(impacts),
            "scanned": len(rows), "sources": sources_info["sources"],
            "llm": "aktiv" if api_key() else "inaktiv (kein OPENROUTER_API_KEY)"}
