#!/usr/bin/env python3
"""Emit Claude Code sessions active since a mark, excluding unsettled ones.

Read-only. Prints JSON to stdout; never writes to raw/.
"""
import argparse
import datetime
import json
import os
import pathlib
import sys

SETTLE_HOURS_DEFAULT = 48
OPENING_CHARS = 300

# Most sessions on disk are Claude dispatching its own subagents, not the owner
# talking. Dispatch prompts assign a role in the second person or lead with a
# briefing header; their own turns rarely do. Corpus value is in the human ones.
DISPATCH_MARKERS = (
    "you are ",
    "project context:",
    "=== shared contract",
    "base directory for this skill:",
    "research task:",
    "work only inside this directory",
    "context (established facts",
    "a session-scoped stop hook is now active",
    "read-only sweep of",
    "validate the claude code plugin at",
    "answer concisely from current claude code documentation",
    "you must use this before any creative work",
)


def authorship(opening):
    if not opening:
        return "unknown"
    low = opening.lower()
    if any(low.startswith(m) for m in DISPATCH_MARKERS):
        return "dispatch"
    if any(m in low[:140] for m in DISPATCH_MARKERS):
        return "dispatch"
    return "human"


def parse_ts(value):
    if not value:
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        dt = datetime.datetime.fromisoformat(text)
    except ValueError:
        return None
    return dt.replace(tzinfo=None) if dt.tzinfo else dt


def user_text(rec):
    """Readable text of a user turn, or None for command/meta plumbing."""
    content = (rec.get("message") or {}).get("content")
    if isinstance(content, str):
        text = content
    elif isinstance(content, list):
        text = " ".join(b.get("text", "") for b in content
                        if isinstance(b, dict) and b.get("type") == "text")
    else:
        return None
    text = " ".join(text.split())
    if not text or text.startswith("<"):
        return None
    return text[:OPENING_CHARS]


def scan_session(path):
    """aiTitle, first timestamp, cwd, opening prompt.

    aiTitle is written mid-session, so its line position is unpredictable —
    the scan runs until every field is found rather than over a fixed head.
    """
    title = first_ts = cwd = opening = None
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                title = title or rec.get("aiTitle")
                cwd = cwd or rec.get("cwd")
                first_ts = first_ts or rec.get("timestamp")
                if opening is None and rec.get("type") == "user":
                    opening = user_text(rec)
                if title and cwd and first_ts and opening:
                    break
    except OSError as exc:
        return None, None, None, None, str(exc)
    return title, first_ts, cwd, opening, None


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING
    ap = argparse.ArgumentParser()
    ap.add_argument("--since", help="ISO timestamp; omit to take everything")
    ap.add_argument("--settle-hours", type=int, default=SETTLE_HOURS_DEFAULT)
    ap.add_argument("--projects-dir",
                    default=str(pathlib.Path.home() / ".claude" / "projects"))
    args = ap.parse_args()

    since = parse_ts(args.since)
    now = datetime.datetime.now()
    settle_before = now - datetime.timedelta(hours=args.settle_hours)

    root = pathlib.Path(args.projects_dir)
    if not root.is_dir():
        json.dump({"source": "transcripts", "error": f"no such dir: {root}",
                   "candidates": []}, sys.stdout)
        return 1

    candidates = []
    counts = {"scanned": 0, "before_mark": 0, "unsettled": 0, "candidates": 0}
    newest = None

    for path in root.rglob("*.jsonl"):
        counts["scanned"] += 1
        try:
            mtime = datetime.datetime.fromtimestamp(path.stat().st_mtime)
        except OSError:
            continue
        if since and mtime <= since:
            counts["before_mark"] += 1
            continue
        if mtime > settle_before:
            counts["unsettled"] += 1
            continue

        title, first_ts, cwd, opening, err = scan_session(path)
        if err:
            continue
        candidates.append({
            "sessionId": path.stem,
            "title": title,
            "opening": opening,
            "authorship": authorship(opening),
            "project": cwd or path.parent.name,
            "path": str(path),
            "sizeBytes": path.stat().st_size,
            "firstActivity": first_ts,
            "lastActivity": mtime.replace(microsecond=0).isoformat(),
        })
        newest = mtime if newest is None or mtime > newest else newest

    counts["candidates"] = len(candidates)
    for kind in ("human", "dispatch", "unknown"):
        counts[kind] = sum(1 for c in candidates if c["authorship"] == kind)
    candidates.sort(key=lambda c: c["lastActivity"])
    json.dump({
        "source": "transcripts",
        "since": args.since,
        "settleHours": args.settle_hours,
        "newestIngestable": newest.replace(microsecond=0).isoformat() if newest else None,
        "counts": counts,
        "candidates": candidates,
    }, sys.stdout, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
