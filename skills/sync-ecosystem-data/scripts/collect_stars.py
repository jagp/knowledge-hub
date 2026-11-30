#!/usr/bin/env python3
"""Emit GitHub stars added since a mark, via the authenticated gh CLI.

Read-only. Prints JSON to stdout; never writes to raw/.
"""
import argparse
import datetime
import json
import shutil
import subprocess
import sys

ACCEPT = "Accept: application/vnd.github.star+json"
PER_PAGE = 100
MAX_PAGES = 50


def parse_ts(value):
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def fetch_page(gh, page):
    proc = subprocess.run(
        [gh, "api", f"user/starred?per_page={PER_PAGE}&page={page}", "-H", ACCEPT],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "gh api failed")
    return json.loads(proc.stdout or "[]")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="ISO timestamp; omit to take everything")
    args = ap.parse_args()

    gh = shutil.which("gh")
    result = {"source": "github-stars", "since": args.since}
    if not gh:
        result["error"] = "gh CLI not found on PATH"
        json.dump(result, sys.stdout, indent=1)
        return 1

    since = parse_ts(args.since)
    stars, scanned = [], 0
    try:
        for page in range(1, MAX_PAGES + 1):
            batch = fetch_page(gh, page)
            if not batch:
                break
            scanned += len(batch)
            for item in batch:
                repo = item.get("repo") or {}
                when = parse_ts(item.get("starred_at"))
                if since and when and when <= since:
                    continue
                stars.append({
                    "repo": repo.get("full_name"),
                    "url": repo.get("html_url"),
                    "description": repo.get("description"),
                    "language": repo.get("language"),
                    "topics": repo.get("topics") or [],
                    "starredAt": item.get("starred_at"),
                })
            if len(batch) < PER_PAGE:
                break
    except (RuntimeError, ValueError) as exc:
        result["error"] = str(exc)
        json.dump(result, sys.stdout, indent=1)
        return 1

    stars.sort(key=lambda s: s["starredAt"] or "")
    result.update({
        "counts": {"scanned": scanned, "sinceMark": len(stars)},
        "newestIngestable": stars[-1]["starredAt"] if stars else None,
        "stars": stars,
    })
    json.dump(result, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
