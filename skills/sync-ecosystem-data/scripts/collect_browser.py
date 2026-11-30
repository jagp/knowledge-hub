#!/usr/bin/env python3
"""Emit bookmarks and/or history from a Chromium-family profile directory.

Works on a live Chromium-family profile (Vivaldi, Chrome, Edge, Brave) and on archived profile snapshots alike:
point --profile at any directory holding a Bookmarks file and/or History db.

The `trash` bookmark root is never read. The owner deleted those; they stay
deleted. Changing that needs their explicit say-so, not a flag.

Read-only. Prints JSON to stdout; never writes to raw/.
"""
import argparse
import datetime
import json
import os
import pathlib
import shutil
import sqlite3
import sys
import tempfile

EPOCH = datetime.datetime(1601, 1, 1)
SKIP_ROOTS = {"trash"}


def from_webkit(value):
    try:
        value = int(value)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    try:
        return EPOCH + datetime.timedelta(microseconds=value)
    except OverflowError:
        return None


def to_webkit(dt):
    return int((dt - EPOCH).total_seconds() * 1_000_000)


def parse_ts(value):
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def iso(dt):
    return dt.replace(microsecond=0).isoformat() if dt else None


def walk_bookmarks(node, trail, out):
    kind = node.get("type")
    if kind == "url":
        out.append({
            "guid": node.get("guid"),
            "name": node.get("name"),
            "url": node.get("url"),
            "folder": "/".join(trail),
            "dateAdded": iso(from_webkit(node.get("date_added"))),
            "dateLastUsed": iso(from_webkit(node.get("date_last_used"))),
        })
    elif kind == "folder" or "children" in node:
        trail = trail + [node.get("name") or ""]
        for child in node.get("children", []):
            walk_bookmarks(child, trail, out)


def collect_bookmarks(profile, since):
    path = profile / "Bookmarks"
    if not path.is_file():
        return None
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        data = json.load(fh)

    entries = []
    skipped_roots = []
    for name, root in (data.get("roots") or {}).items():
        if not isinstance(root, dict):
            continue
        if name in SKIP_ROOTS:
            skipped_roots.append(name)
            continue
        walk_bookmarks(root, [name], entries)

    dated = [e for e in entries if e["dateAdded"]]
    undated = [e for e in entries if not e["dateAdded"]]
    if since:
        mark = iso(since)
        fresh = [e for e in dated if e["dateAdded"] > mark]
    else:
        fresh = dated

    newest = max((e["dateAdded"] for e in dated), default=None)
    oldest = min((e["dateAdded"] for e in dated), default=None)
    return {
        "counts": {
            "total": len(entries),
            "dated": len(dated),
            "undated": len(undated),
            "sinceMark": len(fresh),
            "excludedRoots": skipped_roots,
        },
        "oldestDated": oldest,
        "newestDated": newest,
        "entries": fresh,
        "undatedEntries": undated if not since else [],
    }


def collect_history(profile, since):
    path = profile / "History"
    if not path.is_file():
        return None
    tmpdir = tempfile.mkdtemp(prefix="ecosync_")
    copy = pathlib.Path(tmpdir) / "History"
    try:
        shutil.copy2(path, copy)
        con = sqlite3.connect(f"file:{copy}?mode=ro", uri=True)
        cur = con.cursor()
        floor = to_webkit(since) if since else 0
        rows = cur.execute(
            "SELECT u.url, u.title, v.visit_time, u.visit_count "
            "FROM visits v JOIN urls u ON v.url = u.id "
            "WHERE v.visit_time > ? ORDER BY v.visit_time",
            (floor,),
        ).fetchall()
        span = cur.execute(
            "SELECT MIN(visit_time), MAX(visit_time) FROM visits"
        ).fetchone()
        con.close()
    except sqlite3.Error as exc:
        shutil.rmtree(tmpdir, ignore_errors=True)
        return {"error": str(exc)}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)

    visits = []
    domains = {}
    for url, title, wt, count in rows:
        when = from_webkit(wt)
        visits.append({"url": url, "title": title, "visitTime": iso(when)})
        host = (url or "").split("/")[2] if "://" in (url or "") else "?"
        domains[host] = domains.get(host, 0) + 1

    top = sorted(domains.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "counts": {"visitsSinceMark": len(visits), "distinctDomains": len(domains)},
        "oldestVisit": iso(from_webkit(span[0])) if span else None,
        "newestVisit": iso(from_webkit(span[1])) if span else None,
        "topDomains": [{"domain": d, "visits": n} for d, n in top[:100]],
        "visits": visits,
    }


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", required=True,
                    help="directory holding Bookmarks and/or History")
    ap.add_argument("--since", help="ISO timestamp; omit to take everything")
    ap.add_argument("--mode", choices=["bookmarks", "history", "both"],
                    default="both")
    ap.add_argument("--summary", action="store_true",
                    help="omit per-item lists; counts and spans only")
    args = ap.parse_args()

    profile = pathlib.Path(args.profile)
    since = parse_ts(args.since)
    result = {"source": "browser", "profile": str(profile), "since": args.since}

    if not profile.is_dir():
        result["error"] = f"no such profile dir: {profile}"
        json.dump(result, sys.stdout, indent=1)
        return 1

    if args.mode in ("bookmarks", "both"):
        result["bookmarks"] = collect_bookmarks(profile, since)
    if args.mode in ("history", "both"):
        result["history"] = collect_history(profile, since)

    if args.summary:
        for key in ("bookmarks", "history"):
            block = result.get(key)
            if isinstance(block, dict):
                block.pop("entries", None)
                block.pop("undatedEntries", None)
                block.pop("visits", None)

    json.dump(result, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
