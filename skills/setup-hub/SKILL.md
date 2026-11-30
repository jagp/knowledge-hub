---
name: setup-hub
description: Use when a folder of accumulated files (transcripts, chat exports, notes, images, client documents) should become a knowledge hub — a frozen raw/ layer of originals plus a Claude-maintained wiki/ or pages/ layer — when an existing hub has no `.claude/knowledge-hub.md` profile yet, or when asked to "set up a knowledge base / hub here", "organize this source material", or "write the hub profile".
argument-hint: "[path to the folder] [--profile-only]"
---

# Set Up a Hub

Turn a folder into a hub the other skills can run on. The hub gets a raw layer that is
frozen, a written layer that Claude maintains, a rules file, and a profile. Read
`../../references/hub-profile.md` first for the profile format.

**Core principle:** originals freeze, the written layer lives, and nothing moves
without the owner's sign-off.

`--profile-only` skips to step 5. Use it for a hub that already has its layers and only
needs a profile.

## 1. Scan, then propose (touch nothing)

Inventory every file. Hash suspected duplicates with SHA-256 and diff near-duplicates.
If the folder is empty, go to step 2. Otherwise present a restructuring plan in five
sections and **stop for explicit sign-off**:

1. **Stays in place:** tooling and configs.
2. **Moves into raw/:** with the renames applied at move time (step 2).
3. **Moves elsewhere:** derived or curated layers, labeled provisional.
4. **Extraction or reframing candidates:** for a later phase. List them only.
5. **Needs a decision:** every deletion candidate, item by item.

No file operation happens before sign-off, not even obvious cleanup. Duplicates, 0-byte
files and superseded versions are the owner's decisions, never defaults. If the owner is
unavailable, the plan is the deliverable: present it and stop.

## 2. The raw layer: the owner's originals, immutable

Create `raw/` with subfolders by source type (for example `transcripts/`, `exports/`,
`meetings/`). Originals move in with corrected names: an ISO prefix
`YYYY-MM-DD - title.ext`, or `undated - title.ext`. Files freeze on arrival, so by
default move time is the only legal rename window. A hub's rules file can relax that to
rare renames logged old→new, so nothing becomes unfindable. Never edit content or
delete inside raw/: it is add-only, and existing content is never reorganized.

## 3. The written layer: maintained by Claude

Ask which name the owner wants: `wiki/` (default) or `pages/`. Claude manages it; the
owner never edits it. Markdown by default.
Create two spine files:

- `index.md`: an annotated TOC over raw/ plus themes and flags. Regenerate it freely.
- `changelog.md`: an append-only before→after manifest of every structural change. It
  keeps verbatim any unique content that a deletion removes.

Don't scaffold empty topic pages. Topics appear when evidence does.

## 4. The rules file: pin the contract

Write `CLAUDE.md` at the hub root, **under 100 lines**. It holds:

- the four rules: propose before touching, raw/ is immutable, the written layer is
  Claude's, and this file pins the contract;
- a folder map;
- the hub's purpose in the owner's words;
- a line saying the hub runs on the knowledge-hub plugin, with its profile at
  `.claude/knowledge-hub.md`.

Rule changes come from the owner. If the hub already keeps its rules in `index.md`,
leave them there and point `rules-file` at it.

## 5. The profile

Write `.claude/knowledge-hub.md` from `../../references/profile-template.md`.

- Set the frontmatter paths to what exists. Check them with
  `python -I "<plugin>/scripts/hub.py" locate <root>`: `missing` must come back empty.
- Fill only the sections the hub has evidence for. Ask the owner for `## Purpose`,
  meaning what the hub is for and what a good weave should answer, and quote them.
- Ask which conflict mode they want: `ask-now` settles each conflict on the spot,
  `note-and-list` keeps dated notes and an open-discrepancies list. Ask one question at
  a time.
- Copy any rule the hub already states, in its own skills or its index, into the right
  section verbatim, with the date it was set. Don't paraphrase a rule the owner wrote.

## 6. Version control

If the hub isn't a git repo, offer `git init` and a private remote once. Creating the
remote needs the owner's yes. If raw/ holds client or personal data, add a
`.gitignore` the owner approves before the first commit.

## Verification

Reconcile counts: files before = files after + approved deletions − files created. A
mismatch means something was silently lost, so find it before reporting done.

## Report

Summarize the process, what was created, and the rules as written, restated in full, not just
referenced. Then list the questions still open.

## Red flags: stop, you are about to break the process

- Moving, renaming or deleting anything before sign-off ("it's obviously a duplicate",
  "it's empty anyway").
- Inventing a topic taxonomy for the originals instead of raw/ plus the written layer.
- Editing, renaming (outside a rule that allows it) or reorganizing anything already
  inside raw/.
- One README that mixes synthesis, index and conventions, instead of the split between
  index and changelog.
- Declaring done without the file-count reconciliation.
