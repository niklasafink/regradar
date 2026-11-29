# Abteilungsnamen

Verbindlich für jede Anzeige und jeden generierten Text mit Abteilungen (Nutzerentscheidung 29.11.2026). So heißen Abteilungen in einer Bank.

| Alt | Neu |
|---|---|
| Compliance und Geldwäsche | Compliance / Geldwäscheprävention |
| IT und Datenmanagement | IT |
| Kundengeschäft und KYC | Vertrieb / Markt |
| Zahlungsverkehr und Betrieb | Zahlungsverkehr / Marktservice |
| Recht und Gesellschaftsrecht | Rechtsabteilung |
| Spezial- und Produktbereiche | Produktmanagement / Fachbereiche |
| Auslagerungsmanagement | Zentrales Auslagerungsmanagement |
| Leitungs- und Aufsichtsorgane | Vorstand / Aufsichtsrat |
| Personal und Schulung | Personal |
| Datenschutz | Datenschutz |
| Interne Revision | Interne Revision |
| Finanzen und Einkauf | Rechnungswesen / Einkauf |

Weitere Schreibweisen derselben Abteilung (z. B. „Recht“, „HR“, „KYC“) stehen in `scraper/regradar/departments.py` (`ALIASES`). Dort wird jede generierte Abteilungsliste vor dem Speichern umbenannt. Neue Synonyme dort ergänzen.

Abteilungen außerhalb der Tabelle (z. B. Compliance ohne Geldwäschebezug, Meldewesen, Risikocontrolling, Treasury) behalten ihren Namen.
