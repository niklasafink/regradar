"""LLM-Aufrufe der Pipeline über das Claude-Abo (Nutzerentscheidung 29.11.2026).

Ersatz für urllib.request.urlopen an den OpenRouter-Aufrufstellen: nimmt
dieselbe Chat-Anfrage und liefert eine Antwort im selben Format. Fehler
kommen als URLError, damit die vorhandene Behandlung greift.
LLM_BACKEND=openrouter schaltet auf die API zurück.
"""
import io
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request

TIMEOUT = 600


def use_claude() -> bool:
    return os.environ.get("LLM_BACKEND", "claude") != "openrouter"


def urlopen(req, timeout: int = TIMEOUT, model: str = "haiku"):
    """model: "haiku" zum Einordnen, "sonnet" zum Schreiben."""
    if not use_claude():
        return urllib.request.urlopen(req, timeout=timeout)
    messages = json.loads(req.data)["messages"]
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    user = "\n\n".join(m["content"] for m in messages if m["role"] != "system")
    env = {k: v for k, v in os.environ.items() if not k.startswith("ANTHROPIC_")}
    # Ohne Werkzeuge, MCP und ~/.claude: Die Meldungstexte sind fremde Inhalte.
    cmd = [shutil.which("claude") or "/usr/local/bin/claude", "-p", "--output-format", "json",
           "--model", model, "--system-prompt", system, "--tools", "", "--strict-mcp-config",
           "--setting-sources", "local", "--no-session-persistence", "--disable-slash-commands"]
    try:
        r = subprocess.run(cmd, input=user.encode(), capture_output=True,
                           timeout=max(timeout, TIMEOUT), env=env, cwd="/tmp")
        if r.returncode != 0:
            raise RuntimeError("Exit {}: {}".format(r.returncode, (r.stderr or r.stdout).decode()[-300:]))
        text = json.loads(r.stdout)["result"]
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, KeyError) as e:
        raise urllib.error.URLError("claude -p: {}".format(e))
    return io.BytesIO(json.dumps(
        {"choices": [{"message": {"content": only_json(text)}}]}).encode())


def only_json(text: str) -> str:
    """Text vor und nach dem JSON (Zäune, Einleitung) abschneiden."""
    starts = [i for i in (text.find("{"), text.find("[")) if i >= 0]
    if not starts:
        return text
    start = min(starts)
    try:
        _, end = json.JSONDecoder().raw_decode(text, start)
    except ValueError:
        return text
    return text[start:end]
