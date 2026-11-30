"""Shared helpers for the agents: model call, JSON parsing, audit log.

No third-party dependencies. The model is any OpenAI-compatible chat endpoint
(default: Google Gemini's free tier). The API key lives only in the GitHub
Actions secret AGENT_API_KEY: never in the repository, the logs or a prompt.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

VERSION = "agent_lib v4"
DEFAULT_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
DEFAULT_MODEL = "gemini-3.8-flash"


def model_name():
    return os.environ.get("AGENT_MODEL") or DEFAULT_MODEL


def api_url():
    return os.environ.get("AGENT_API_URL") or DEFAULT_URL


def call_model(system, user, max_tokens=6000):
    print(f"{VERSION}, model {model_name()!r}", file=sys.stderr)
    payload = {
        "model": model_name(),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }
    if "googleapis.com" in api_url():
        payload["reasoning_effort"] = "low"  # keep thinking short so the answer fits
    body = json.dumps(payload).encode()
    headers = {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + os.environ["AGENT_API_KEY"],
    }
    for attempt in range(3):
        req = urllib.request.Request(api_url(), data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                status, raw = resp.status, resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as err:
            status, raw = err.code, err.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
            if status < 400 and data.get("choices"):
                return data["choices"][0]["message"]["content"]
        except ValueError:
            pass
        print(f"Model call failed (attempt {attempt + 1}/3): HTTP {status}, body {raw[:400]!r}",
              file=sys.stderr)
        if status in (400, 401, 403, 404, 422):
            sys.exit(2)  # retrying will not help
        time.sleep(10 * (attempt + 1))  # 429 / 5xx: wait and try again
    sys.exit(2)


def extract_json(text):
    text = text.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def audit(ticket, actor, action, **extra):
    """Record one agent action: who, what, when, and the ticket it served."""
    entry = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "actor": actor,
        "action": action,
        "ticket": int(ticket),
    }
    entry.update(extra)
    print("AUDIT " + json.dumps(entry))
    body = "Audit log entry\n```json\n" + json.dumps(entry, indent=2) + "\n```"
    subprocess.run(["gh", "issue", "comment", str(ticket), "--body", body], check=True)
