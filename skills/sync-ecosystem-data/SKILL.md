---
name: sync-ecosystem-data
description: Use when running a knowledge hub's scheduled (e.g. weekly) ecosystem sync, or when the owner asks to pull in what's new since the last sync from the hub's configured sources — Claude Code transcripts, email, browser bookmarks and history, GitHub stars, or any source the hub profile lists.
argument-hint: "[--hub <path>] [source ...]"
---

# Sync Ecosystem Data

This is the intake stage in front of the pipeline: **sync → raw/ → written layer →
output**. Each run does five things:

1. pulls only what is new since each source's last successful sync;
2. shortlists it against the hub's purpose;
3. files the keepers;
4. weaves them in;
5. writes a manifest.

**First:** read `../../references/hub-profile.md`, locate the hub, and read its rules
file and profile: `## Purpose`, `## Sources`, `## Ground rules`. **The profile's
`## Sources` section decides which sources this hub syncs, how each is collected, what
counts as a keeper, and what is excluded.** A hub with no `## Sources` section has
nothing to sync. Say so and stop.

Cadence belongs to the scheduled task, not to this skill. Never assume a seven-day
window; always measure from the recorded mark.

## State

The state file is the profile's `state` key (default `.claude/state/sync-ecosystem.json`),
with one entry per source:

```json
{
  "sources": {
    "transcripts": {
      "highWater": "2026-08-18T00:59:43",
      "lastRun": "2026-08-20T09:00:00",
      "lastStatus": "ok",
      "backfill": { "complete": false, "cursor": null, "lowWater": null }
    }
  }
}
```

`highWater` is **the timestamp of the newest item actually ingested**, never the run
time. An item skipped for being unsettled keeps its timestamp above the mark, so the
next run still catches it.

A source with no entry is **not** backfilled here. Sync only ever moves forward. Take
the trailing seven days, note in the manifest that backfill is owed (`backfill-source`),
and move on.

## Collectors

The plugin ships these read-only collectors in `scripts/`, next to this file. Each
prints JSON to stdout and never writes to raw/. The profile gives the arguments for
each hub.

| Collector               | Command                                                                                                                  | Notes                                                                                                                                                                                         |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Claude Code transcripts | `python -I "<this skill>/scripts/collect_transcripts.py" --since <mark>`                                                 | Skips sessions that haven't settled (48 h by default) and subagent dispatches. Each item has `opening` (the human's first words) and `title`. `--projects-dir` changes the transcript folder. |
| Chromium-family browser | `python -I "<this skill>/scripts/collect_browser.py" --profile "<profile dir>" --since <mark> --mode bookmarks\|history` | Never reads the bookmark `trash` root.                                                                                                                                                        |
| GitHub stars            | `python -I "<this skill>/scripts/collect_stars.py" --since <mark>`                                                       | Uses the `gh` CLI.                                                                                                                                                                            |
| Mail, calendar, chat    | the connector the profile names, in-session                                                                              | Use the profile's query verbatim.                                                                                                                                                             |

`<this skill>` is this skill's base directory.

**Browser carries two marks**, `browser-bookmarks` and `browser-history`. They advance
on different clocks, and a single shared mark would let a recent bookmark stop history
from syncing. Pass the bookmark mark to `--mode bookmarks` and the history mark to
`--mode history`.

## Run

1. **Read state.** For each source the profile lists, the window is (`highWater`, now].
   A missing entry means the trailing seven days plus a backfill-owed note.
2. **Collect.** Each source is isolated, so one failure never aborts the run.
3. **Shortlist.** Score each candidate against the profile's shortlist criteria. If it
   has none, use the hub's `## Purpose`.
4. **File keepers** with the `add-new-resource` recipe: arrival naming, content
   unaltered, an index row, a changelog entry. Send them to the destinations the
   profile's `## Sources` gives (default `raw/ecosystem/<source>/`).
   - Browser history is never filed raw. It becomes a written digest of the searches,
     the documents read, new domains and notable rabbit holes, labeled as derived and
     not as the owner's own words.
5. **Weave.** In an attended run, hand the filed paths to `weave-into-hub`. In an
   unattended (scheduled) run, nobody can answer questions, so do only the profile's
   "After filing" update. With no such update in the profile, update the index and add
   an _(inference)_-labeled entry wherever a kept item strengthens or contradicts a
   tracked thread. Then list the filed paths in the manifest as weave-owed.
6. **Manifest.** Write `YYYY-MM-DD - run manifest.md` in the profile's
   `spine.manifests` folder (default `<layers.written>/sync-runs/`).
   It records what was ingested and where it landed, per-source counts ("42 scanned, 3
   kept"), backfill-owed flags, and failures. **Positive only:** never a catalog of what
   was skipped and why.
7. **Advance marks,** only for sources that completed. Record `lastRun` and
   `lastStatus`.

## Exclusions and sensitive material

The profile's `## Sources` section lists this hub's exclusions and its sensitive-material
protocol. Two things hold everywhere:

- **Exclusions are silent.** Excluded material is never filed, digested or summarized,
  and it appears in no manifest. The no-negative-log rule applies.
- **Quarantine before weaving.** When the profile defines a quarantine folder, sensitive
  items go there first. Nothing from the quarantine reaches the written layer until the
  profile's triage steps clear it with the owner. If the profile defines no protocol,
  summarize each sensitive item in one neutral line, ask, and file nothing until the
  owner answers.

The bookmark `trash` root is never read: `collect_browser.py` enforces this, and
changing it needs the owner's explicit instruction. Network shares and mixed archives
are reached only through paths the profile names explicitly, never by crawling.

## Idempotency

Re-running inside the same window is harmless: it comes back empty. A failed source
heals itself, because its mark didn't advance and the next window reaches further back.
The collectors are read-only, so a crashed run can't corrupt raw/.

## Report

One short paragraph: what landed where, per-source counts, anything owed backfill, and
anything waiting on the owner's approval.
