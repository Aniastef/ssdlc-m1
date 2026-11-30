"""Shared helpers for the agents: model call, JSON parsing, audit log.

No third-party dependencies. Authentication is the workflow's built-in
GITHUB_TOKEN (permission `models: read`), so there is no API key to leak.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

VERSION = "agent_lib v3"
API = "https://models.github.ai/inference/chat/completions"
DEFAULT_MODEL = "openai/gpt-4.1-mini"
SHOW_HEADERS = ("server", "via", "location", "content-length", "x-github-request-id",
                "x-ratelimit-remaining", "x-ratelimit-limit", "retry-after")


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


def _parse(status, raw):
    """Return the model text if the response is a valid completion, else None."""
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if status < 400 and isinstance(data, dict) and data.get("choices"):
        return data["choices"][0]["message"]["content"]
    return None


def _via_urllib(body, headers):
    req = urllib.request.Request(API, data=body, headers=headers, method="POST")
    try:
        with OPENER.open(req, timeout=120) as resp:
            status, hdrs = resp.status, resp.headers
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as err:
        status, hdrs = err.code, err.headers
        raw = err.read().decode("utf-8", errors="replace")
    shown = {k: v for k, v in hdrs.items() if k.lower() in SHOW_HEADERS}
    diag = f"urllib: HTTP {status}, content-type {hdrs.get('Content-Type')!r}, headers {shown}, body {raw[:400]!r}"
    return status, raw, diag


def _via_curl(body, headers):
    """Same request as in the GitHub docs: curl -L -X POST. Token goes through a temp file, not argv."""
    with tempfile.TemporaryDirectory() as tmp:
        hfile, ofile, dfile = (os.path.join(tmp, n) for n in ("h", "o", "d"))
        with open(hfile, "w") as fh:
            os.chmod(hfile, 0o600)
            fh.write("\n".join(f"{k}: {v}" for k, v in headers.items()) + "\n")
        cmd = ["curl", "-sS", "-L", "-X", "POST", "-H", "@" + hfile, "--data-binary", "@-",
               "-D", dfile, "-o", ofile, "-w", "%{http_code} %{url_effective}", API]
        try:
            done = subprocess.run(cmd, input=body, capture_output=True, timeout=150)
        except (OSError, subprocess.TimeoutExpired) as err:
            return 0, "", f"curl could not run: {err}"
        out = done.stdout.decode().split(" ", 1)
        status = int(out[0]) if out and out[0].isdigit() else 0
        final_url = out[1] if len(out) > 1 else "?"
        raw = open(ofile, encoding="utf-8", errors="replace").read() if os.path.exists(ofile) else ""
        heads = open(dfile, encoding="utf-8", errors="replace").read() if os.path.exists(dfile) else ""
        statuses = [ln.strip() for ln in heads.splitlines() if ln.startswith("HTTP/")]
        diag = (f"curl: HTTP {status}, final url {final_url}, status lines {statuses}, "
                f"stderr {done.stderr.decode()[:200]!r}, body {raw[:400]!r}")
        return status, raw, diag


def call_model(system, user, max_tokens=3500):
    print(f"{VERSION}, model {model_name()!r}", file=sys.stderr)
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
    for attempt in range(2):
        for method in (_via_urllib, _via_curl):
            status, raw, diag = method(body, headers)
            text = _parse(status, raw)
            if text is not None:
                return text
            print(f"Model call failed (round {attempt + 1}): {diag}", file=sys.stderr)
            if status in (400, 401, 403, 404, 422):
                sys.exit(2)  # retrying will not help
        time.sleep(5)
    print("Giving up after urllib and curl.", file=sys.stderr)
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
