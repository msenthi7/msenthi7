#!/usr/bin/env python3
"""Refresh data/open_source.json: my pull requests to other people's projects.

    python scripts/open_source.py --user msenthi7     # ask GitHub for the current status
    python scripts/open_source.py --dry-run           # print, don't save

One call to GitHub's search API (`is:pr author:<user> -user:<user>`) returns
every pull request I opened on a repository I don't own, with whether it is a
draft, open, merged or closed. build.py reads the saved file, so the README and
the playground show the status from the last successful check. If GitHub can't
be reached the old file is kept, and with no file at all build.py falls back to
the [[open_source]] entries in profile.toml.

Only fields that change when a pull request moves on are saved (no "last
checked" time), so the daily workflow commits only when a status changes.
Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "open_source.json"
API = "https://api.github.com"


def search(query: str) -> list[dict]:
    """Every issue-search result for `query`, following pages (the API caps at 1,000)."""
    items, page = [], 1
    while True:
        params = urllib.parse.urlencode({"q": query, "per_page": 100, "page": page})
        req = urllib.request.Request(f"{API}/search/issues?{params}", headers={
            "Accept": "application/vnd.github+json", "User-Agent": "profile-open-source",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        if token := os.environ.get("GITHUB_TOKEN"):
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.load(resp)
        items += body["items"]
        if len(body["items"]) < 100 or len(items) >= min(body["total_count"], 1000):
            return items
        page += 1


def status(item: dict) -> str:
    if (item.get("pull_request") or {}).get("merged_at"):
        return "merged"
    if item["state"] == "closed":
        return "closed"
    return "draft" if item.get("draft") else "open"


def to_record(item: dict) -> dict:
    """A search result -> the few fields the profile shows."""
    repo = item["repository_url"].removeprefix(f"{API}/repos/")
    merged = (item.get("pull_request") or {}).get("merged_at") or ""
    return {
        "repo": repo,
        "number": item["number"],
        "title": " ".join(item["title"].split()),
        "url": item["html_url"],
        "status": status(item),
        "opened": item["created_at"][:10],
        "merged": merged[:10],
    }


def collect(user: str) -> list[dict]:
    records = [to_record(i) for i in search(f"is:pr author:{user} -user:{user}") if "pull_request" in i]
    return sorted(records, key=lambda r: (r["repo"].lower(), r["number"]))


def save(records: list[dict], path: Path = DATA) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--user", default=os.environ.get("GITHUB_REPOSITORY_OWNER") or "msenthi7")
    parser.add_argument("--dry-run", action="store_true", help="print the list without saving it")
    args = parser.parse_args()
    try:
        records = collect(args.user)
    except (urllib.error.URLError, TimeoutError, KeyError, ValueError) as e:
        # Never fail the whole refresh over this: keep the last good list.
        print(f"could not reach GitHub search ({e}); keeping {DATA.relative_to(ROOT)} as it is", file=sys.stderr)
        return
    print(json.dumps(records, indent=2, ensure_ascii=False))
    if not args.dry_run:
        save(records)


if __name__ == "__main__":
    main()
