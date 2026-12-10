"""Refresh the generated sections of README.md.

Each section sits between <!-- name:start --> and <!-- name:end --> markers.
A section whose source fails is left as it was, so one bad fetch never blanks
the profile. Nothing here writes a timestamp: the file changes only when the
content does, so the workflow commits only when there is news.

Standard library only, so the workflow needs no install step.
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"
ORG = "k3nme-labs"
PRACTICE_REPO = f"{ORG}/kayavak-opensource"
SITE = "https://k3nme.dev"
POSTS = 5
REPOS = 6


def fetch(url: str) -> bytes:
    headers = {"User-Agent": "k3nme-profile-readme"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
        headers["Accept"] = "application/vnd.github+json"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
        return r.read()


def github(path: str):
    return json.loads(fetch(f"https://api.github.com/{path}"))


def day(iso: str) -> str:
    """An absolute date, not '3 days ago': a relative age would change the
    file every day and turn the commit history into a clock."""
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%d %b %Y").lstrip("0")


# ---------------------------------------------------------------- sections


def writing() -> str:
    channel = ET.fromstring(fetch(f"{SITE}/rss.xml")).find("channel")
    rows = []
    for item in channel.findall("item")[:POSTS]:
        title = item.findtext("title", "").strip()
        link = item.findtext("link", "").strip()
        when = parsedate_to_datetime(item.findtext("pubDate")).strftime("%b %Y")
        cats = [c.text for c in item.findall("category")]
        kind = cats[0] if cats else ""
        rows.append(f"- [{title}]({link}) · {kind} · {when}")
    if not rows:
        raise ValueError("feed has no items")
    return "\n".join(rows)


def kayavak() -> str:
    html = fetch(f"{SITE}/projects/").decode("utf-8", "replace")
    books = re.search(r"(\d+)\s*books", html)
    chapters = re.search(r"(\d+)\s*chapters", html)
    hours = re.search(r"~\s*(\d+)\s*h of reading", html)
    if not (books and chapters and hours):
        raise ValueError("Kayavak counts not found on the projects page")
    return (
        f"{books[1]} books · {chapters[1]} chapters · ~{hours[1]} h of reading · WCAG 2.2 AA"
    )


def practice() -> str:
    issues = github(f"repos/{PRACTICE_REPO}/issues?state=open&per_page=100")
    prs = sum("pull_request" in i for i in issues)
    first = sum(
        "pull_request" not in i and any(l["name"] == "good first issue" for l in i["labels"])
        for i in issues
    )
    url = f"https://github.com/{PRACTICE_REPO}"
    return (
        f"[{first} good first issue{'s' if first != 1 else ''}]"
        f"({url}/issues?q=is%3Aopen+label%3A%22good+first+issue%22) · "
        f"[{prs} open pull request{'s' if prs != 1 else ''}]({url}/pulls)"
    )


def labs() -> str:
    repos = github(f"orgs/{ORG}/repos?type=public&sort=pushed&per_page=100")
    repos = [r for r in repos if not r["fork"] and not r["archived"]][:REPOS]
    if not repos:
        raise ValueError("no public repositories")
    rows = ["| Repository | | Last push |", "|---|---|---|"]
    for r in repos:
        about = (r["description"] or "").replace("|", "\\|")
        lang = f"`{r['language']}` " if r["language"] else ""
        rows.append(f"| [{r['name']}]({r['html_url']}) | {lang}{about} | {day(r['pushed_at'])} |")
    return "\n".join(rows)


SECTIONS = {
    "writing": writing,
    "kayavak": kayavak,
    "practice": practice,
    "labs": labs,
}
# Sections that live inside a table cell and must stay on one line.
INLINE = {"kayavak", "practice"}


def main() -> int:
    text = original = README.read_text(encoding="utf-8")
    failed = []
    for name, build in SECTIONS.items():
        pattern = re.compile(
            rf"(<!-- {name}:start -->)(.*?)(<!-- {name}:end -->)", re.DOTALL
        )
        if not pattern.search(text):
            print(f"{name}: no markers in README, skipped")
            continue
        try:
            body = build()
        except Exception as exc:  # keep the old section, report, carry on
            failed.append(name)
            print(f"{name}: kept previous content ({exc})", file=sys.stderr)
            continue
        sep = "" if name in INLINE else "\n"
        text = pattern.sub(lambda m: f"{m[1]}{sep}{body}{sep}{m[3]}", text)
        print(f"{name}: ok")
    if text != original:
        README.write_text(text, encoding="utf-8", newline="\n")
        print("README.md updated")
    else:
        print("README.md unchanged")
    # Fail the run only if every source failed: one flaky site is not news.
    return 1 if len(failed) == len(SECTIONS) else 0


if __name__ == "__main__":
    sys.exit(main())
