"""LLM-Impact-Einstufung: die einzige Stelle, die den Impact-Status einer Meldung festlegt.

Jede Meldung wird nach scraper/IMPACT.md (Abschnitt zwischen den PROMPT-Markern = System-Prompt) als
high/medium/low eingestuft, über claude -p (Haiku, Claude-Abo-Kontingent, keine API-Kosten). Website,
Detailseiten und Conformis übernehmen diesen Wert. Gespeichert in llm_impact:
- model = "haiku": Urteil der KI, reason = Begründung.
- model = "fallback": die KI hat nicht geliefert; impact = medium, reason = Fehler. Wird beim nächsten Lauf erneut versucht.
Jeder Fehlschlag steht zusätzlich dauerhaft in llm_impact_failures. Hat eine Meldung schon ein KI-Urteil
(ältere FORMAT-Version) und die Neubewertung scheitert, bleibt das alte Urteil stehen.

Aufruf: python3 -m regradar impact [--limit N]
"""
import json
import os
import re
import shutil
import sqlite3
import subprocess
from typing import Dict, List, Optional, Tuple

DEFAULT_MODEL = "haiku"
BATCH_SIZE = 10
TIMEOUT = 600
# So viele Pakete ohne jede Antwort in Folge: Claude ist nicht erreichbar (Kontingent, Login). Abbrechen statt
# den ganzen Bestand auf "mittel" zu setzen; der Rest bleibt unbewertet und kommt beim nächsten Lauf dran.
MAX_DEAD_BATCHES = 3

# Format-Version der Einstufung. Bei Änderungen am Regelwerk in IMPACT.md
# hochzählen – dann werden alle Meldungen neu eingestuft.
FORMAT = 2

RULES_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "IMPACT.md")

VALID = ("high", "medium", "low")

# Modelle antworten trotz Formatvorgabe gelegentlich mit den deutschen
# Stufenbezeichnungen aus dem Regelwerk.
NORMALIZE = {"high": "high", "hoch": "high",
             "medium": "medium", "mittel": "medium",
             "low": "low", "gering": "low", "niedrig": "low"}


def _rules() -> str:
    with open(RULES_PATH, encoding="utf-8") as f:
        text = f.read()
    m = re.search(r"<!-- PROMPT-START -->(.*?)<!-- PROMPT-END -->",
                  text, re.DOTALL)
    if not m:
        raise ValueError("IMPACT.md: PROMPT-Marker nicht gefunden")
    return m.group(1).strip()


def _ensure_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS llm_impact (
               document_id INTEGER PRIMARY KEY REFERENCES documents(document_id),
               impact      TEXT NOT NULL,
               reason      TEXT NOT NULL,
               model       TEXT NOT NULL,
               created_at  TEXT NOT NULL,
               fmt         INTEGER NOT NULL
           )""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS llm_impact_failures (
               document_id INTEGER NOT NULL,
               error       TEXT NOT NULL,
               created_at  TEXT NOT NULL
           )""")
    conn.commit()


def parse(content: str, ids: List[int]) -> Dict[int, Dict[str, str]]:
    # Haiku liefert manchmal mehrere JSON-Objekte hintereinander statt eines: alle zusammenführen.
    parsed, pos = {}, content.find("{")
    while pos >= 0:
        try:
            obj, end = json.JSONDecoder().raw_decode(content, pos)
        except ValueError:
            end = pos + 1
        else:
            parsed.update(obj)
        pos = content.find("{", end)
    out: Dict[int, Dict[str, str]] = {}
    for i in ids:
        v = parsed.get(str(i), parsed.get(i))
        if not isinstance(v, dict):
            continue
        impact = NORMALIZE.get(str(v.get("impact", "")).strip().lower())
        if impact:
            out[i] = {"impact": impact,
                      "reason": str(v.get("grund") or v.get("reason") or "").strip()[:500]}
    return out


def _chat(model: str, prompt: str, items: List[Tuple[int, str]]) -> Dict[int, Dict[str, str]]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    exe = shutil.which("claude") or "/usr/local/bin/claude"
    # Ohne Werkzeuge, MCP und ~/.claude: Die Meldungstexte sind fremde Inhalte.
    cmd = [exe, "-p", "--model", model, "--system-prompt", prompt, "--tools", "", "--strict-mcp-config",
           "--setting-sources", "local", "--no-session-persistence", "--disable-slash-commands"]
    user = json.dumps([{"id": i, "text": t} for i, t in items], ensure_ascii=False)
    p = subprocess.run(cmd, input=user.encode(), capture_output=True, timeout=TIMEOUT, env=env, cwd="/tmp")
    if p.returncode != 0:
        raise RuntimeError("claude -p Exit {}: {}".format(p.returncode, (p.stderr or p.stdout).decode()[-300:]))
    return parse(p.stdout.decode(), [i for i, _ in items])


def _try(model: str, prompt: str, batch: List[Tuple[int, str]]):
    try:
        return _chat(model, prompt, batch), ""
    except (OSError, ValueError, AttributeError, RuntimeError, subprocess.TimeoutExpired) as e:
        return {}, "{}: {}".format(type(e).__name__, e)[:400]


def assess(conn: sqlite3.Connection,
           items: List[Tuple[int, str]], limit: Optional[int] = None,
           progress=None) -> Dict[int, str]:
    """items: Liste (document_id, Kontexttext). Rückgabe: document_id -> "high" | "medium" | "low".

    Bewertet nur, was noch kein KI-Urteil im aktuellen FORMAT hat (also auch frühere Fehlschläge).
    """
    _ensure_table(conn)
    stored = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
        "SELECT document_id, impact, model, fmt FROM llm_impact")}
    result = {i: stored[i][0] for i, _ in items if i in stored}
    todo = [(i, t) for i, t in items
            if i not in stored or stored[i][1] == "fallback" or stored[i][2] != FORMAT]
    if limit is not None:
        todo = todo[:limit]
    if not todo:
        return result

    from .db import utcnow
    prompt = _rules()
    model = os.environ.get("IMPACT_MODEL", DEFAULT_MODEL)
    dead = 0
    for start in range(0, len(todo), BATCH_SIZE):
        batch = todo[start:start + BATCH_SIZE]
        got, error = _try(model, prompt, batch)
        # Zweiter Versuch nur für die fehlenden Meldungen.
        missing = [x for x in batch if x[0] not in got]
        if missing:
            more, error2 = _try(model, prompt, missing)
            got.update(more)
            error = error2 or error or "Antwort ohne gültige Einstufung für diese Meldung"
        dead = 0 if got else dead + 1
        for i, _ in batch:
            if i in got:
                v = got[i]
                result[i] = v["impact"]
                conn.execute("INSERT OR REPLACE INTO llm_impact VALUES (?,?,?,?,?,?)",
                             (i, v["impact"], v["reason"], model, utcnow(), FORMAT))
                continue
            print("LLM-Impact: Meldung {} nicht bewertet ({})".format(i, error))
            conn.execute("INSERT INTO llm_impact_failures VALUES (?,?,?)", (i, error, utcnow()))
            if i not in stored or stored[i][1] == "fallback":
                result[i] = "medium"
                conn.execute("INSERT OR REPLACE INTO llm_impact VALUES (?,?,?,?,?,?)",
                             (i, "medium", "Bewertung fehlgeschlagen: " + error, "fallback", utcnow(), FORMAT))
        conn.commit()
        if progress:
            progress(min(start + BATCH_SIZE, len(todo)), len(todo))
        if dead >= MAX_DEAD_BATCHES:
            print("LLM-Impact: Abbruch, {} Pakete ohne Antwort in Folge".format(dead))
            break
    return result


def backfill(conn: sqlite3.Connection, limit: Optional[int] = None, progress=None) -> Dict[str, int]:
    """Alle einschlägigen Meldungen ohne aktuelles KI-Urteil bewerten, auch nicht exportierte."""
    from .big4 import related_articles
    from .webexport import _classify, _clean, _doc_type
    _ensure_table(conn)
    cur = conn.cursor()
    cur.row_factory = sqlite3.Row
    has_summary = cur.execute("SELECT 1 FROM sqlite_master WHERE name='llm_summary'").fetchone()
    rows = cur.execute(
        """SELECT d.*, {} AS ki FROM documents d
           JOIN llm_relevance r ON r.document_id = d.document_id AND r.relevant = 1
           {}
           LEFT JOIN llm_impact i ON i.document_id = d.document_id
           WHERE i.document_id IS NULL OR i.model = 'fallback' OR i.fmt <> ?
           ORDER BY i.document_id IS NOT NULL, d.publication_date DESC""".format(
            "s.de" if has_summary else "NULL",
            "LEFT JOIN llm_summary s ON s.document_id = d.document_id" if has_summary else ""),
        (FORMAT,)).fetchall()
    if limit is not None:
        rows = rows[:limit]
    items = []
    for r in rows:
        forced = "amla" if r["source_id"] == "amla" else None
        fw = _classify("{} {}".format(r["title"] or "", r["summary"] or ""), forced=forced,
                       source_id=r["source_id"], title=r["title"], url=r["canonical_url"])
        date = (r["publication_date"] or r["first_seen_at"] or "")[:10]
        arts = related_articles(conn, r["document_id"], fw,
                                "{} – {}".format(_clean(r["title"], 200), _clean(r["summary"])),
                                doc_date=date or None) if fw else []
        lines = ["Titel: " + _clean(r["title"], 300), "Typ: " + _doc_type(r),
                 "Behörde: " + (r["authority"] or ""), "Datum: " + date]
        if r["consultation_deadline"]:
            lines.append("Konsultationsfrist: " + r["consultation_deadline"][:10])
        if r["effective_from"]:
            lines.append("Anwendbar ab: " + r["effective_from"][:10])
        if r["reference_number"]:
            lines.append("Referenz: " + r["reference_number"])
        lines.append("Teaser: " + (_clean(r["summary"], 1000) or "(kein Teaser)"))
        if arts:
            lines.append("Fachbeiträge dazu: " + "; ".join("{}: {}".format(a["f"], a["ti"]) for a in arts))
        if r["ki"]:
            lines.append("Zusammenfassung: " + r["ki"])
        items.append((r["document_id"], "\n".join(lines)))
    assess(conn, items, progress=progress)
    counts = dict(conn.execute(
        "SELECT CASE WHEN i.fmt<>? THEN 'alt' ELSE i.model END, count(*) FROM llm_impact i "
        "JOIN llm_relevance r USING(document_id) WHERE r.relevant=1 GROUP BY 1", (FORMAT,)).fetchall())
    counts["relevant"] = conn.execute("SELECT count(*) FROM llm_relevance WHERE relevant=1").fetchone()[0]
    return counts


def sync_rich(conn: sqlite3.Connection, rich: dict) -> int:
    """Detailseiten (rich.json) vergeben keinen eigenen Status: den aus llm_impact übernehmen. Ändert rich."""
    lib = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "web", "lib")
    with open(os.path.join(lib, "live.json"), encoding="utf-8") as f:
        live = json.load(f)
    by_url = dict(conn.execute(
        "SELECT d.canonical_url, i.impact FROM documents d JOIN llm_impact i USING(document_id) "
        "ORDER BY i.model = 'fallback' DESC"))
    german = {"high": "hoch", "medium": "mittel", "low": "gering"}
    changed = 0
    for fw, ups in live.get("updates", {}).items():
        for u in ups:
            t, m, y = u["d"].split(".")
            entry = rich.get("-".join(x for x in (fw, "{}-{}-{}".format(y, m, t), u.get("sl")) if x))
            value = german.get(by_url.get(u.get("url")))
            if entry and value and entry.get("impact") != value:
                entry["impact"] = value
                changed += 1
    return changed
