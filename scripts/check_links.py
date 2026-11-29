#!/usr/bin/env python3
"""Fail if any internal link or stylesheet in the site points to a missing file."""
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent


class LinkParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if tag in ("a", "link") and d.get("href"):
            self.links.append(d["href"])
        if tag in ("img", "script") and d.get("src"):
            self.links.append(d["src"])


def main():
    errors = []
    pages = [p for p in ROOT.rglob("*.html") if ".git" not in p.parts]
    for page in pages:
        parser = LinkParser()
        parser.feed(page.read_text(encoding="utf-8"))
        for link in parser.links:
            u = urlparse(link)
            if u.scheme or link.startswith(("#", "mailto:")):
                continue
            target = (ROOT / u.path.lstrip("/")) if u.path.startswith("/") else (page.parent / u.path)
            if not target.resolve().exists():
                errors.append(f"{page.relative_to(ROOT)} -> {link}")
    if errors:
        print("Broken links:")
        print("\n".join(f"  {e}" for e in errors))
        sys.exit(1)
    print(f"OK: {len(pages)} pages checked, no broken internal links.")


if __name__ == "__main__":
    main()
