#!/usr/bin/env python3
"""Fail the build if something that looks like a secret is found in the repository.

No third-party dependencies. Add patterns below if you need more.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

PATTERNS = {
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{36,}",
    "GitHub fine-grained token": r"github_pat_[A-Za-z0-9_]{50,}",
    "AWS access key id": r"AKIA[0-9A-Z]{16}",
    "OpenAI/Anthropic style key": r"sk-[A-Za-z0-9_\-]{32,}",
    "Google API key": r"AIza[0-9A-Za-z_\-]{35}",
    "Private key block": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "Hardcoded credential": r"(?i)\b(api[_-]?key|secret|password|token)\b\s*[:=]\s*['\"][^'\"\s]{12,}['\"]",
}

SKIP_DIRS = {".git", "node_modules", "_site"}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".woff", ".woff2"}


def main():
    findings = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or SKIP_DIRS & set(path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in SKIP_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for lineno, line in enumerate(text.splitlines(), 1):
            for name, pattern in PATTERNS.items():
                if re.search(pattern, line):
                    findings.append(f"{path.relative_to(ROOT)}:{lineno}: possible {name}")
    if findings:
        print("Possible secrets found (values not printed):")
        print("\n".join(f"  {f}" for f in findings))
        sys.exit(1)
    print("OK: no secrets found.")


if __name__ == "__main__":
    main()
