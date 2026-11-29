#!/usr/bin/env python3
"""Bucket browser history into one month's aggregate, for a written digest.

Raw visit rows never leave this script — it emits counts, top domains, the
month's search queries, and domains seen for the first time. That is what a
digest is written from; the URL dump is not filed anywhere.

Usage:
  py digest_history.py --profile <dir> --list-months
  py digest_history.py --profile <dir> --month 2024-03
"""
import argparse
import datetime
import json
import pathlib
import shutil
import sqlite3
import sys
import tempfile
import urllib.parse

EPOCH = datetime.datetime(1601, 1, 1)
SEARCH_HOSTS = {
    "www.google.com": "q", "google.com": "q",
    "www.bing.com": "q", "duckduckgo.com": "q",
    "www.youtube.com": "search_query", "github.com": "q",
    "stackoverflow.com": "q", "www.reddit.com": "q",
}
TOP_DOMAINS = 30
TOP_PAGES = 40
MAX_SEARCHES = 150


def to_webkit(dt):
    return int((dt - EPOCH).total_seconds() * 1_000_000)


def from_webkit(value):
    if not value or int(value) <= 0:
        return None  # 0 is Chromium's "unset", not 1601
    try:
        return EPOCH + datetime.timedelta(microseconds=int(value))
    except (TypeError, ValueError, OverflowError):
        return None


def host_of(url):
    try:
        return urllib.parse.urlsplit(url).netloc.lower()
    except ValueError:
        return ""


def search_terms(url):
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return None
    key = SEARCH_HOSTS.get(parts.netloc.lower())
    if not key or "search" not in parts.path and parts.netloc != "www.google.com":
        return None
    qs = urllib.parse.parse_qs(parts.query)
    term = (qs.get(key) or [None])[0]
    if not term:
        return None
    term = " ".join(term.split())
    return term if 2 < len(term) < 200 else None


def open_db(profile):
    src = pathlib.Path(profile) / "History"
    if not src.is_file():
        return None, None, f"no History db at {profile}"
    tmpdir = tempfile.mkdtemp(prefix="ecobackfill_")
    copy = pathlib.Path(tmpdir) / "History"
    try:
        shutil.copy2(src, copy)
        con = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
    except (OSError, sqlite3.Error) as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return None, None, str(exc)
    return con, tmpdir, None


def list_months(con):
    rows = con.execute(
        "SELECT v.visit_time FROM visits v ORDER BY v.visit_time"
    ).fetchall()
    buckets = {}
    for (wt,) in rows:
        when = from_webkit(wt)
        if when:
            buckets[when.strftime("%Y-%m")] = buckets.get(when.strftime("%Y-%m"), 0) + 1
    return [{"month": m, "visits": n} for m, n in sorted(buckets.items())]


def month_bounds(month):
    start = datetime.datetime.strptime(month, "%Y-%m")
    end = (start.replace(day=28) + datetime.timedelta(days=8)).replace(day=1)
    return start, end


def digest(con, month):
    start, end = month_bounds(month)
    rows = con.execute(
        "SELECT u.url, u.title, v.visit_time FROM visits v "
        "JOIN urls u ON v.url = u.id "
        "WHERE v.visit_time >= ? AND v.visit_time < ? ORDER BY v.visit_time",
        (to_webkit(start), to_webkit(end)),
    ).fetchall()

    earlier_hosts = set()
    for (url,) in con.execute(
        "SELECT DISTINCT u.url FROM visits v JOIN urls u ON v.url = u.id "
        "WHERE v.visit_time < ?", (to_webkit(start),)
    ):
        earlier_hosts.add(host_of(url))

    domains, pages, searches, month_hosts = {}, {}, [], set()
    for url, title, _wt in rows:
        host = host_of(url)
        month_hosts.add(host)
        domains[host] = domains.get(host, 0) + 1
        if title:
            key = (host, title)
            pages[key] = pages.get(key, 0) + 1
        term = search_terms(url)
        if term and term not in searches:
            searches.append(term)

    top_domains = sorted(domains.items(), key=lambda kv: kv[1], reverse=True)
    top_pages = sorted(pages.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "month": month,
        "counts": {
            "visits": len(rows),
            "distinctDomains": len(month_hosts),
            "newDomains": len(month_hosts - earlier_hosts),
            "searches": len(searches),
        },
        "topDomains": [{"domain": d, "visits": n} for d, n in top_domains[:TOP_DOMAINS]],
        "newDomains": sorted(h for h in (month_hosts - earlier_hosts) if h)[:TOP_DOMAINS],
        "topPages": [{"domain": d, "title": t, "visits": n}
                     for (d, t), n in top_pages[:TOP_PAGES]],
        "searches": searches[:MAX_SEARCHES],
    }


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True)
    ap.add_argument("--month", help="YYYY-MM")
    ap.add_argument("--list-months", action="store_true")
    args = ap.parse_args()

    con, tmpdir, err = open_db(args.profile)
    if err:
        json.dump({"error": err}, sys.stdout, indent=1)
        return 1
    try:
        if args.list_months:
            payload = {"profile": args.profile, "months": list_months(con)}
        elif args.month:
            payload = digest(con, args.month)
        else:
            payload = {"error": "pass --month or --list-months"}
    except (sqlite3.Error, ValueError) as exc:
        payload = {"error": str(exc)}
    finally:
        con.close()
        shutil.rmtree(tmpdir, ignore_errors=True)

    json.dump(payload, sys.stdout, indent=1, ensure_ascii=False)
    return 0 if "error" not in payload else 1


if __name__ == "__main__":
    sys.exit(main())
