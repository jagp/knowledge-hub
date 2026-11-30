#!/usr/bin/env python3
"""Export each bookmark profile verbatim, and report how they overlap.

Each profile is written as its own export file — originals stay separate,
per the owner's call. The union exists only as the analysis printed to stdout,
for the wiki to interpret.

The `trash` root is never read, so an export is not a byte-copy of the
source Bookmarks file. Say so when filing.

Usage:
  py merge_bookmarks.py --out-dir <dir> \
     --profile "live=C:/.../<Browser>/User Data/Default" \
     --profile "old laptop=<path to an archived profile folder>"
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import sys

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
        return (EPOCH + datetime.timedelta(microseconds=value)).replace(microsecond=0)
    except OverflowError:
        return None


def walk(node, trail, out):
    kind = node.get("type")
    if kind == "url":
        added = from_webkit(node.get("date_added"))
        out.append({
            "guid": node.get("guid"),
            "name": node.get("name"),
            "url": node.get("url"),
            "folder": "/".join(trail),
            "dateAdded": added.isoformat() if added else None,
        })
    elif kind == "folder" or "children" in node:
        trail = trail + [node.get("name") or ""]
        for child in node.get("children", []):
            walk(child, trail, out)


def read_profile(path):
    """Accepts a profile directory or a Bookmarks file copied out of one.

    The archives live on an often-disconnected share, so hand-staged copies
    are a first-class input, not a workaround.
    """
    target = pathlib.Path(path)
    bookmarks = target if target.is_file() else target / "Bookmarks"
    if not bookmarks.is_file():
        return None, f"no Bookmarks file at {path}"
    try:
        with open(bookmarks, "r", encoding="utf-8", errors="replace") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        return None, str(exc)

    entries = []
    for name, root in (data.get("roots") or {}).items():
        if isinstance(root, dict) and name not in SKIP_ROOTS:
            walk(root, [name], entries)
    return entries, None


def fingerprint(entries):
    key = "\n".join(sorted(f"{e['url']}|{e['dateAdded']}" for e in entries if e["url"]))
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # -I ignores PYTHONIOENCODING
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", action="append", required=True,
                    metavar="LABEL=PATH", help="repeatable")
    ap.add_argument("--out-dir", help="write exports here; omit for analysis only")
    args = ap.parse_args()

    profiles, errors = {}, {}
    for spec in args.profile:
        if "=" not in spec:
            errors[spec] = "expected LABEL=PATH"
            continue
        label, path = spec.split("=", 1)
        entries, err = read_profile(path.strip())
        if err:
            errors[label] = err
        else:
            profiles[label.strip()] = {"path": path.strip(), "entries": entries}

    if not profiles:
        json.dump({"error": "no readable profiles", "errors": errors},
                  sys.stdout, indent=1)
        return 1

    # Identical snapshots are common (same profile copied twice); collapse them
    # so the same corpus is not filed under two names.
    seen, dupes = {}, {}
    for label, block in profiles.items():
        fp = fingerprint(block["entries"])
        block["fingerprint"] = fp
        if fp in seen:
            dupes.setdefault(seen[fp], []).append(label)
        else:
            seen[fp] = label

    canonical = [l for l in profiles if l not in
                 {d for group in dupes.values() for d in group}]

    # Which profiles hold each URL, and what only one of them holds.
    holders = {}
    for label in canonical:
        for entry in profiles[label]["entries"]:
            if entry["url"]:
                holders.setdefault(entry["url"], set()).add(label)

    unique = {l: 0 for l in canonical}
    for url, who in holders.items():
        if len(who) == 1:
            unique[next(iter(who))] += 1

    written = {}
    if args.out_dir and errors:
        print("not writing exports: the profile set is incomplete", file=sys.stderr)
    if args.out_dir and not errors:
        out = pathlib.Path(args.out_dir)
        out.mkdir(parents=True, exist_ok=True)
        for label in canonical:
            block = profiles[label]
            dated = [e["dateAdded"] for e in block["entries"] if e["dateAdded"]]
            payload = {
                "profile": label,
                "sourcePath": block["path"],
                "alsoFoundAs": dupes.get(label, []),
                "excludedRoots": sorted(SKIP_ROOTS),
                "counts": {"total": len(block["entries"]), "dated": len(dated)},
                "span": {"oldest": min(dated, default=None),
                         "newest": max(dated, default=None)},
                "entries": block["entries"],
            }
            safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in label)
            target = out / f"bookmarks - {safe}.json"
            with open(target, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=1, ensure_ascii=False)
            written[label] = str(target)

    summary = {}
    for label in canonical:
        block = profiles[label]
        dated = [e["dateAdded"] for e in block["entries"] if e["dateAdded"]]
        folders = {}
        for entry in block["entries"]:
            folders[entry["folder"]] = folders.get(entry["folder"], 0) + 1
        summary[label] = {
            "total": len(block["entries"]),
            "dated": len(dated),
            "uniqueToThisProfile": unique[label],
            "oldest": min(dated, default=None),
            "newest": max(dated, default=None),
            "duplicateSnapshots": dupes.get(label, []),
            "topFolders": sorted(folders.items(), key=lambda kv: kv[1],
                                 reverse=True)[:25],
        }

    # A disconnected network drive reads as "profile missing". Marking the backfill
    # complete on a partial set would skip those archives for good, so the
    # partial state is reported loudly and exits non-zero.
    incomplete = bool(errors)
    json.dump({
        "profiles": summary,
        "profilesRequested": len(args.profile),
        "profilesRead": len(profiles),
        "incompleteProfileSet": incomplete,
        "unionUniqueUrls": len(holders),
        "sharedByAll": sum(1 for w in holders.values() if len(w) == len(canonical)),
        "written": written,
        "errors": errors,
    }, sys.stdout, indent=1, ensure_ascii=False)
    return 2 if incomplete else 0


if __name__ == "__main__":
    sys.exit(main())
