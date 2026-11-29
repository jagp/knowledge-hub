---
name: <hub name>
owner: <first name>
conflicts: ask-now            # ask-now | note-and-list
# rules-file: CLAUDE.md
state: .claude/state/sync-ecosystem.json
layers:
  raw: raw
  written: wiki
  output: output
  extractions: output/extractions
  tools: output/tools
spine:
  index: wiki/index.md
  changelog: wiki/changelog.md
  manifests: wiki/sync-runs
---

# <hub name>: knowledge-hub profile

*This file is read by every skill in the knowledge-hub plugin. The frontmatter gives
paths. Each section below is used by the skills that name it; delete any section the
hub doesn't need. Rules the owner set are quoted verbatim with their date.*

## Purpose

<What this hub is for, in the owner's words. What a weave or a query should always ask
about.>

## Ground rules

<Rules that outrank the generic skills: where rulings and confirmations live, sensitive
areas and the level they may be woven at, internal vs outward-facing material, style.>

## Raw map

- <source type> → `raw/<folder>/`

## Filing rules

- <credentials, personal material, duplicates, anything filing must do here>

## Weave

**Read first:** <pages to read before every weave>

**Note heads:** <Facts / Voice / Process / Signals / Echoes, or the hub's own>

**Question 5 asks about:** <the arc / the engagement / the decision this hub serves>

**Hub updates, always:**
- `<page>`: <what goes there>

**House format and style:** <page format; voice and vocabulary notes>

## Query

**Check first:** <rulings and confirmation boxes>

**Output resources:** `<path pattern>`

## Tend

**Orphan-exempt pages:** <spine pages beyond index and changelog>

**Hedge words to flag:** <extra words>

## Sources

| Source | State key | Collect with | Files to |
|---|---|---|---|

**Shortlist criteria:** <what makes an item worth keeping>

**Exclusions:** <never read, never filed; these stay silent>

**Sensitive material:** <quarantine folder and triage steps>

## Backfill

<Notes for each source: profiles, archive paths, known coverage, chunking.>

## Contact log

<Who it covers, the build folder, the merge command, the output.>

## Recordings

<Default speakers, where transcripts go.>

## Checks

- <extra close-out checks>
