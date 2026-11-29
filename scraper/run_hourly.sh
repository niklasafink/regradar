#!/bin/zsh
# Stündlicher Scraper-Lauf: run all + big4 + dedup + export-web + gap-report +
# Auto-Push + Vercel-Deploy; am Ende Herzschlag an die Scraper-Überwachung
# (web/lib/health.ts). Wird von launchd aufgerufen (com.regradar.scraper),
# Logs unter scraper/logs/. Secrets (DIP_API_KEY, OPENROUTER_API_KEY,
# HEALTH_SECRET) liegen in scraper/.env (gitignoriert).
#
# Kein `set -e`: Jeder Schritt wird einzeln erfasst (ok/failed/skipped) und
# gemeldet; ein Absturz im Crawl blockiert nicht mehr den Export (02.–05.09.
# 2026: KeyError bei einer Quelle → drei Tage ohne Export/Deploy, unbemerkt).
set -u
# Homebrew hinten anhängen (pdftotext für Detailseiten), /usr/bin/python3 bleibt vorn.
export PATH="/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin"

cd "$(dirname "$0")"
SCRAPER="$PWD"
REPO="$(dirname "$PWD")"
mkdir -p logs data

# Netz abwarten: Direkt nach dem Aufwachen (launchd holt verpasste Läufe nach)
# ist DNS oft noch nicht da – am 01./02.10.2026 schlugen so ganze Läufe mit
# „nodename nor servname provided“ fehl. Bis zu 90 s warten, sonst Lauf
# auslassen (ohne Netz gelingen weder Crawl noch Push noch Herzschlag).
online() { /usr/bin/python3 -c 'import socket; socket.setdefaulttimeout(5); socket.getaddrinfo("regradar.de", 443)' 2>/dev/null; }
for i in {1..9}; do online && break; sleep 10; done
if ! online; then
  echo "=== Lauf ausgelassen $(date '+%Y-%m-%d %H:%M:%S'): kein Netz (DNS) ==="
  exit 0
fi

# Lauf-Sperre: launchd-Lauf und Reparatur-Agent (repair_agent.py) dürfen nicht
# parallel laufen (SQLite-Locks, doppelte Commits). Verwaiste Sperren (>2 h)
# werden entfernt.
LOCK="$SCRAPER/data/.run.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +120 2>/dev/null)" ]; then
    echo "Verwaiste Sperre entfernt: $LOCK"
    rm -rf "$LOCK"; mkdir "$LOCK" || exit 1
  else
    echo "=== Lauf übersprungen $(date '+%Y-%m-%d %H:%M:%S'): anderer Lauf aktiv (PID $(cat "$LOCK/pid" 2>/dev/null)) ==="
    exit 0
  fi
fi
echo $$ > "$LOCK/pid"
STARTED="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
typeset -a STEPS
STEPS=()
RC=0
EXPORT_OK=0

finish() {
  local rc=$?
  cd "$SCRAPER"
  rm -rf "$LOCK"
  /usr/bin/python3 -m regradar heartbeat "${STEPS[@]}" --exit=$rc --started="$STARTED" \
    || echo "heartbeat fehlgeschlagen (ignoriert)"
  echo "=== Lauf beendet:   $(date '+%Y-%m-%d %H:%M:%S') (Exit $rc) ==="
}
trap finish EXIT

# step <name> <kommando…>: ausführen, Ergebnis als ok/failed merken
step() {
  local name="$1"; shift
  if "$@"; then
    STEPS+=("--step=$name=ok"); return 0
  else
    STEPS+=("--step=$name=failed"); echo "Schritt $name fehlgeschlagen (weiter)"; return 1
  fi
}

echo "=== Lauf gestartet: $(date '+%Y-%m-%d %H:%M:%S') ==="
step crawl /usr/bin/python3 -m regradar run all || RC=1
step big4  /usr/bin/python3 -m regradar big4
# Dubletten (Joint Releases über mehrere Feeds, Doppel-Posts) unterdrücken,
# bevor der Export läuft; unsichere Fälle meldet die Gap-Report-Mail.
step dedup /usr/bin/python3 -m regradar dedup
if step export /usr/bin/python3 -m regradar export-web; then EXPORT_OK=1; else RC=1; fi
# Protokoll, was nicht angezeigt wird und warum (Tabelle triage_log).
[ "$EXPORT_OK" = 1 ] && { /usr/bin/python3 -m regradar.triage record || echo "triage fehlgeschlagen (weiter)"; }
# Impact-Status für alle einschlägigen Meldungen ohne aktuelles KI-Urteil (auch nicht exportierte und frühere
# Fehlschläge), über das Claude-Abo; begrenzt je Lauf.
/usr/bin/python3 -m regradar impact --limit 100 || echo "impact fehlgeschlagen (weiter)"
# LinkedIn-Tagespost (Aufhänger, Folge, Kurzzeilen je Posttag → web/lib/linkedin.json).
# Erzeugt nur neu, wenn sich die Meldungen eines Posttags ändern; Fehler brechen nichts ab.
if [ "$EXPORT_OK" = 1 ]; then
  /usr/bin/python3 -m regradar linkedin || echo "linkedin fehlgeschlagen (weiter)"
fi
# Lücken-Report: Big4-Artikel ohne gescrapte Primärquelle. Verschickt intern
# max. eine Mail pro Kalendertag (Tabelle big4_gap_runs).
/usr/bin/python3 -m regradar gap-report || echo "gap-report fehlgeschlagen (weiter)"
# NEWSLETTER_PENDING.md leeren, sobald der wöchentliche Rahmenwerk-Newsletter
# tatsächlich verschickt wurde (Zeitstempel via /api/newsletter/frameworks?status=1)
/usr/bin/python3 clear_newsletter_pending.py || echo "newsletter-pending-check fehlgeschlagen (weiter)"

# Auto-Push + Deploy: nur nach erfolgreichem Export und nur, wenn sich
# live.json inhaltlich geändert hat (mehr als der generated_at-Zeitstempel)
cd "$REPO"
if [ "$EXPORT_OK" = 1 ] && { git diff -U0 -- web/lib/live.json | grep '^[+-][^+-]' | grep -v generated_at | grep -q . \
     || ! git diff --quiet -- web/lib/linkedin.json \
     || ! git diff --quiet -- web/lib/relevance/scopes.json web/lib/relevance/ecb-entities.json; }; then
  echo "live.json oder linkedin.json inhaltlich geändert → Commit, Push, Deploy"
  if git add web/lib/live.json web/lib/sources.json web/lib/linkedin.json \
       web/lib/relevance/scopes.json web/lib/relevance/ecb-entities.json \
     && git commit -m "Auto-Update: live.json ($(date '+%Y-%m-%d %H:%M'))" \
     && git push origin main; then
    STEPS+=("--step=push=ok")
    echo "Push abgeschlossen — Vercel deployt automatisch via Git-Integration"
  else
    STEPS+=("--step=push=failed"); echo "Push fehlgeschlagen"; RC=1
  fi
else
  git checkout -- web/lib/live.json web/lib/sources.json 2>/dev/null || true
  git checkout -- web/lib/relevance/scopes.json 2>/dev/null || true
  STEPS+=("--step=push=skipped")
  echo "Keine inhaltlichen Änderungen in live.json → kein Deploy"
fi

# Newsletter-QS: ab Donnerstag 10:00 UTC einmal pro Woche (sonst sofort fertig).
# Prüft die fälligen Meldungen per Claude Code nach scraper/NEWSLETTER_QA.md,
# pusht Korrekturen und löst danach die Freigabe-Mail aus. Läuft innerhalb der
# Lauf-Sperre, weil sie committet.
cd "$SCRAPER"
/usr/bin/python3 newsletter_qa.py || echo "newsletter-qa fehlgeschlagen (weiter)"
# Radar-Entscheidungen aus der Checklisten-Mail: KI-Analysen erstellen und
# freigegebene Punkte umsetzen (Anweisung: scraper/RADAR_ACTIONS.md).
/usr/bin/python3 radar_actions.py || echo "radar-actions fehlgeschlagen (weiter)"
# Einschlägigkeit: für alle Kontoprofile fehlende Paare aus Profil und
# Update/Rahmenwerk einmal prüfen (neue Updates, unterbrochene Komplettläufe).
# Gespeicherte Ergebnisse kosten nichts; kein erneuter Lauf.
/usr/bin/python3 relevance_prefill.py || echo "relevance-prefill fehlgeschlagen (weiter)"
# Angereicherte Detailseiten für neue Meldungen (Format wie /u/-Top-10, seit
# 07.11.2026): je Meldung ein claude -p-Aufruf über das Abo-Kontingent, Ziel
# unter 20.000 Tokens, max. 5 je Lauf und 40 je Tag; committet nur rich.json.
/usr/bin/python3 richpages_auto.py || echo "richpages fehlgeschlagen (weiter)"
# Tote Links: kleine Portion je Lauf, jeder veröffentlichte Link einmal im Monat
# (ohne KI). Tote Kanzlei-Links entfallen, tote Quellen meldet die Überwachung.
/usr/bin/python3 linkcheck.py || echo "linkcheck fehlgeschlagen (weiter)"
exit $RC
