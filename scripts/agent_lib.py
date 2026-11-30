"""Shared helpers for the agents: model call, JSON parsing, audit log.

No third-party dependencies. Authentication is the workflow's built-in
GITHUB_TOKEN (permission `models: read`), so there is no API key to leak.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API = "https://models.github.ai/inference/chat/completions"
DEFAULT_MODEL = "openai/gpt-4.1-mini"


class KeepPostRedirect(urllib.request.HTTPRedirectHandler):
    """Follow redirects but keep POST and the body (urllib would turn it into an empty GET).

    The Authorization header is dropped if the redirect goes to another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlparse(req.full_url), urllib.parse.urlparse(newurl)
        print(f"Redirect {code}: {old.netloc}{old.path} -> {new.netloc}{new.path}", file=sys.stderr)
        keep = {k: v for k, v in req.headers.items()
                if old.netloc == new.netloc or k.lower() != "authorization"}
        return urllib.request.Request(newurl, data=req.data, headers=keep, method="POST")


OPENER = urllib.request.build_opener(KeepPostRedirect)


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
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/vnd.github+json",
        "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"],
        "X-GitHub-Api-Version": "2022-11-28",
    }
    last = ""
    for attempt in range(3):
        req = urllib.request.Request(API, data=body, headers=headers)
        try:
            with OPENER.open(req, timeout=120) as resp:
                status = resp.status
                ctype = resp.headers.get("Content-Type", "")
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as err:
            status = err.code
            ctype = err.headers.get("Content-Type", "")
            raw = err.read().decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
            if status < 400 and data.get("choices"):
                return data["choices"][0]["message"]["content"]
        except ValueError:
            pass
        # Show what the server really said, without printing any secret.
        last = f"HTTP {status}, content-type {ctype!r}, model {model_name()!r}, body: {raw[:600]!r}"
        print(f"Model call failed (attempt {attempt + 1}/3): {last}", file=sys.stderr)
        if status in (400, 401, 403, 404):
            break  # retrying will not help
        time.sleep(5 * (attempt + 1))
    print("Giving up. Last response: " + last, file=sys.stderr)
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