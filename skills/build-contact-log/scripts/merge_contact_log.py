"""Merge contact rows from several collectors into one log page (+ CSV).

Usage:
  python -I merge_contact_log.py <build dir> <output dir>

<build dir> holds:
  rows-*.jsonl      one JSON object per contact (schema in SKILL.md), one file per collector
  log-header.md     the page's opening: title, sources, how to read it, known gaps
  log-config.json   optional: {"owner": "...", "people": {"needle": "Short name"},
                     "timezone": "America/New_York", "utcOffsetHours": -5,
                     "kinds": {"<summary>": "<kind>"}, "kindLabels": {"<kind>": "Label"},
                     "drop": ["<_id>", ...], "rank": {"<type>": 3},
                     "outName": "communication-log"}

Rows sharing a dedupe_key collapse to the best-evidenced one: the highest
`rank` for its type (default: recording/transcript/meeting > notes > invite).
Read-only on the build dir; writes only <output dir>/<outName>.md and .csv.
"""
import csv, datetime as dt, glob, json, os, sys

DEFAULT_RANK = {"training-session": 5, "meeting-in-person": 5, "teams-meeting": 4, "phone-call": 4,
                "notes-from-memory": 3, "email": 2, "text": 2, "teams-chat": 2, "voicemail": 2,
                "document-delivered": 2, "invoice-payment": 2, "calendar-invite": 1,
                "auto-reply": 0, "bounce": 0}
TYPE = {"email": "Email", "text": "Text", "teams-meeting": "Teams meeting", "teams-chat": "Teams chat",
        "calendar-invite": "Calendar invite", "meeting-in-person": "In person",
        "training-session": "Training session", "phone-call": "Phone call", "voicemail": "Voicemail",
        "notes-from-memory": "Notes (from memory)", "document-delivered": "Document",
        "invoice-payment": "Invoice/payment", "auto-reply": "Auto-reply", "bounce": "Bounce"}


def load_rows(build):
    rows = []
    for path in sorted(glob.glob(os.path.join(build, "rows-*.jsonl"))):
        tag = os.path.basename(path)[5:-6]
        for i, line in enumerate(open(path, encoding="utf-8")):
            if line.strip():
                r = json.loads(line)
                r.setdefault("_id", f"{tag}{i}")
                rows.append(r)
    return rows


def tzinfo(cfg):
    name = cfg.get("timezone")
    if name:
        try:
            from zoneinfo import ZoneInfo
            return ZoneInfo(name), None
        except Exception:
            if "utcOffsetHours" not in cfg:
                sys.exit(f"timezone {name!r} is not resolvable here: pip install tzdata, "
                         "or set utcOffsetHours in log-config.json (fixed offset, no DST)")
    off = float(cfg.get("utcOffsetHours", 0))
    return dt.timezone(dt.timedelta(hours=off)), f"UTC{off:+g}"


def local(ts, tz, fixed_label):
    if len(ts) == 10:
        return ts, ""
    d = dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    if d.tzinfo is None:
        return d.strftime("%Y-%m-%d"), d.strftime("%H:%M")
    loc = d.astimezone(tz)
    return loc.strftime("%Y-%m-%d"), loc.strftime("%H:%M") + " " + (fixed_label or loc.strftime("%Z"))


def short(party, people):
    low = party.lower()
    for needle, name in people.items():
        if needle.lower() in low:
            return name
    name = party.split("<")[0].strip()
    return name if name and "@" not in name and not any(c.isdigit() for c in name) else "(unnamed: add to people)"


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: python -I merge_contact_log.py <build dir> <output dir>")
    build, outdir = sys.argv[1], sys.argv[2]
    cfg_path = os.path.join(build, "log-config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8")) if os.path.isfile(cfg_path) else {}
    people, owner = cfg.get("people", {}), cfg.get("owner", "")
    kinds, kind_labels = cfg.get("kinds", {}), cfg.get("kindLabels", {})
    rank = {**DEFAULT_RANK, **cfg.get("rank", {})}
    drop = set(cfg.get("drop", []))
    tz, fixed = tzinfo(cfg)
    name = cfg.get("outName", "communication-log")

    rows = [r for r in load_rows(build) if r["_id"] not in drop]
    bad = [r["_id"] for r in rows if not all(r.get(k) for k in ("ts", "type", "from")) or "summary" not in r]
    if bad:
        sys.exit(f"rows missing ts/type/from/summary: {bad[:10]}")
    best = {}
    for r in rows:
        key = r.get("dedupe_key") or r["_id"]
        if key not in best or rank.get(r["type"], 1) > rank.get(best[key]["type"], 1):
            best[key] = r
    rows = list(best.values())

    for r in rows:
        r["_date"], r["_time"] = local(r["ts"], tz, fixed)
        if r.get("ts_approx") and r["_time"]:
            r["_time"] = "~" + r["_time"]
        kind = kinds.get(r["summary"], "")
        r["_kind"] = kind
        r["_type"] = kind_labels.get(kind) or TYPE.get(r["type"], r["type"])
        sender = short(r["from"], people)
        tos = [short(t, people) for t in r.get("to", [])] + [f"cc {short(c, people)}" for c in r.get("cc", [])]
        if owner and sender == owner:
            tos = [t for t in tos if t not in (owner, f"cc {owner}")] or tos
        tos = list(dict.fromkeys(tos))
        tos = [t for t in tos if not (t.startswith("cc ") and t[3:] in tos)]
        r["_who"] = f"{sender} → {', '.join(tos) or '—'}"
    rows.sort(key=lambda r: (r["_date"], r["_time"].lstrip("~") or "99:99", r["_id"]))

    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, name + ".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["date", "time", "type", "kind", "status", "from", "to", "cc", "summary", "source", "notes"])
        for r in rows:
            w.writerow([r["_date"], r["_time"], TYPE.get(r["type"], r["type"]), r["_kind"], r.get("status", ""),
                        r["from"], "; ".join(r.get("to", [])), "; ".join(r.get("cc", [])), r["summary"],
                        r.get("source", ""), r.get("notes", "")])

    counts = {}
    for r in rows:
        t = TYPE.get(r["type"], r["type"])
        counts[t] = counts.get(t, 0) + 1
    header_path = os.path.join(build, "log-header.md")
    md = [open(header_path, encoding="utf-8").read().rstrip() if os.path.isfile(header_path) else "# Contact log", "",
          "**Rows by type:** " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda x: -x[1]))
          + f" (total {len(rows)})", ""]
    month = None
    for r in rows:
        m = r["_date"][:7]
        if m != month:
            month = m
            md += ["", f"## {dt.datetime.strptime(m, '%Y-%m'):%B %Y}", "",
                   "| Date | Time | Type | From → To | Summary | Status | Source |", "|---|---|---|---|---|---|---|"]
        src = r.get("source", "").replace("|", "/")
        if len(src) > 70:
            src = src[:67] + "…"
        md.append(f"| {r['_date'][5:]} | {r['_time'] or '—'} | {r['_type']} | {r['_who']} | "
                  f"{r['summary']} | {r.get('status', '')} | `{src}` |")
    with open(os.path.join(outdir, name + ".md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(json.dumps({"rows": len(rows), "byType": counts}))


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
