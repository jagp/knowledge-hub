---
name: backfill-source
description: Use when a knowledge hub's source needs its one-time historical ingest before scheduled syncing can take over — "backfill my bookmarks", "backfill email", "fill the history gap" — when a sync run reports that a source is owed backfill, or when an earlier backfill stopped partway and should continue.
argument-hint: "[--hub <path>] <source name> [notes, e.g. a specific profile copy or date gap]"
---

# Backfill Source

This is the one-time deep pass over a source's history. `sync-ecosystem-data` only ever
moves forward; this reaches back. Run it once per source (or once per gap), and then
sync keeps the source current.

**First:** read `../../references/hub-profile.md`, locate the hub, and read its rules
file and profile: `## Sources`, `## Backfill`, `## Ground rules`. The profile's
`## Backfill` section holds this hub's notes for each source: which profiles or archives
to read, known coverage, and the number of chunks expected. Never describe a source's
coverage as longer than the profile records.

**Chunked and resumable.** Each run does one chunk and stops, recording a cursor.
Re-invoke until `complete: true`. Nothing here needs to finish in a single session.

Invoke as `backfill-source <name>`, where the name is a source the profile lists. The
usual ones are `transcripts`, `bookmarks`, `history`, `github` and `email`.

## State

Backfill shares the sync state file (profile `state`). It writes the `backfill` block of
the named source:

```json
"backfill": { "complete": false, "cursor": "2026-03", "lowWater": "2025-10-01" }
```

When a source is finished:

- set `complete: true`;
- set `lowWater` to the oldest item processed;
- set **`highWater` to the newest item processed.** Skip that and the next sync
  re-covers everything backfill just did.

When a run fills a gap rather than the whole history, record the filled span in the
source's entry (for example
`"gapFilled": {"from": …, "to": …, "on": …, "source": …}`), and remove any `gap` note
it closes.

## Exclusions and sensitive material

These are identical to the sync skill and not negotiable here either. Exclusions are
silent: never cataloged, never explained in a manifest.

The quarantine protocol is defined in the profile and follows the sync skill. The
**triage** step happens at the end of the source's backfill, not after each chunk.

## Per source

`<this skill>` is this skill's base directory.

Collectors live with the sync skill, at `<this skill>/../sync-ecosystem-data/scripts/`. Backfill adds
two more in `scripts/`, next to this file.

### transcripts (one chunk)

Run `python -I "<this skill>/../sync-ecosystem-data/scripts/collect_transcripts.py"` with no
`--since`. Claude Code keeps only a few weeks of sessions, so this is a bounded set.

If the profile says transcripts were filed before the sync existed, compare each
candidate's `opening` and `title` with those files and skip evident repeats. Their
filenames carry date and topic rather than session IDs. Shortlist the rest against the
hub's purpose, and file them to the transcripts destination.

### bookmarks (one chunk)

```
python -I "<this skill>/scripts/merge_bookmarks.py" --out-dir "<hub>/<bookmarks destination>" \
  --profile "<label>=<profile dir or copied Bookmarks file>" [--profile …]
```

The profile's `## Backfill` lists the labels and paths.

- Each profile is exported to its own file, so the originals stay separate. The union
  exists only as analysis.
- The `trash` root is excluded, so an export is **not** a byte-copy of the source file.
  Say so in the changelog entry.
- **If the script exits 2 or reports `incompleteProfileSet: true`,** some profile was
  unreadable, usually because a network drive was disconnected. Don't mark the backfill
  complete in that state, and don't file a partial export as if it were the whole
  corpus. Report which profiles were missing and stop.
- `--profile` accepts a profile directory or a `Bookmarks` file copied out of one, so a
  disconnected share isn't a hard block. The owner can copy the files into the hub's
  staging folder (default `.claude/staging/bookmarks/`) and the run continues from
  there. Staged copies are machine scratch, not originals, and they don't belong in
  raw/.

A bookmark folder taxonomy is evidence in its own right: years of interests, named by
the owner. Write that reading into the written layer, labeled *(inference)*.

### history (one month per chunk)

Run `python -I "<this skill>/scripts/digest_history.py" --profile <dir> --list-months`
for the plan, then `--month YYYY-MM` for each chunk. The cursor is the last completed
month.

- Each month gets one written digest: what was searched, what was read, and which
  domains were new. Raw visit rows are never filed.
- `newDomains` is measured against every earlier row in that profile. If the profile
  holds merged or imported history, the counts come out lower. Say so in the digest.
- A history copy taken from a backup can hold more than the live profile ever showed.
  Check the range with `--list-months` before writing anything that states coverage.

### github (one chunk)

Run `python -I "<this skill>/../sync-ecosystem-data/scripts/collect_stars.py"` with no `--since`.
Write one digest covering what the owner saves and when.

### email (two phases, one correspondent per chunk)

**Phase 1: the correspondent map.** Page through sent mail (for example
`in:sent -in:draft`) with metadata-only thread views: no bodies, no subjects. Build the
map: who the owner writes to, how often, and across which years. This is a written-layer
artifact in its own right. Present it before phase 2 begins.

**Phase 2: correspondents, all-time,** one per chunk. The cursor is the address last
completed. Pull exchanges in both directions. Sensitive correspondents go to the
quarantine and follow its protocol. Newsletters and promotional mail stay out unless the
profile says otherwise.

### other sources

Follow the profile's `## Backfill` notes for that source. If there are none, ask the
owner how far back to go and what a chunk is before starting.

## Manifest

Append to the source's run manifest in the manifests folder: what was ingested, where it
landed, per-source counts, and what remains for the next chunk. **Positive only:** never
a catalog of what was skipped.

## Report

For each chunk: what landed, where the cursor now is, how many chunks remain, and
anything waiting on the owner's approval.
