"""Shared helpers for the agents: model call, JSON parsing, audit log.

No third-party dependencies. Authentication is the workflow's built-in
GITHUB_TOKEN (permission `models: read`), so there is no API key to leak.
"""
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://models.github.ai/inference/chat/completions"
DEFAULT_MODEL = "openai/gpt-4.1-mini"


def model_name():
    return os.environ.get("AGENT_MODEL") or DEFAULT_MODEL


def call_model(system, user, max_tokens=3500):
    body = json.dumps({
        "model": model_name(),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": 0.2,
        "max_tokens": max_tokens,
    }).encode()
    req = urllib.request.Request(
        API,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as err:
        print(f"Model API error {err.code}: {err.read().decode()[:500]}", file=sys.stderr)
        sys.exit(2)
    return data["choices"][0]["message"]["content"]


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
