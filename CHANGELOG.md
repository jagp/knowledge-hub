# Changelog

## Unreleased

- **New:** `scripts/quotes.py` checks every quote in the written layer against its
  original: altered words, wrong speaker, wrong file, wrong date. It is read-only and
  prints JSON. Sealed test on unfamiliar sources: 69% of altered quotes caught (words 94%,
  files 74%, dates 70%, speakers 38%) and 23.5% of true quotes wrongly flagged, so the
  skills treat its findings as leads to check, not corrections to apply.
- **New:** `scripts/search.py`, a ranked search over the originals. No skill uses it yet:
  the benchmark decides whether it earns a place.
- **New:** `bench/lme.py` measures the hub on LongMemEval-V2 against plain Claude, with a
  hard spending limit. The first run tied: plain Claude 47 of 50,
  hub 48, search 46. It is unconfirmed; see `bench/README.md`.
- **Rule mapping:** the weave's close-out rule "a sample of quotes (at least 10, or all of
  them if fewer) is found verbatim, ignoring whitespace differences, in raw/ or its
  extraction" is kept in `weave-into-hub`. `quotes.py` now checks every quote first, and the
  sample is drawn from those it passed. `query-the-hub`'s "sampled quotes are verbatim"
  now names the script.

## 0.1.1 — 2026-12-04

Housekeeping only; no skill behavior changed.

- **Skill formatting:** six skills (`add-new-resource`, `backfill-source`,
  `build-contact-log`, `query-the-hub`, `sync-ecosystem-data`, `weave-into-hub`) were
  run through a Markdown formatter: `*emphasis*` became `_emphasis_`, tables are
  column-aligned, and the JSON examples are pretty-printed. No rule sentence changed.
- **Privacy scan:** the commit-email check is off in the pre-push hook and in CI (owner's
  call, 2026-11-30: a public commit email is fine, and GitHub's own merge commits failed
  it). The whole-tree and staged-line scans still run. The repo rule "Commits use the
  GitHub noreply address" was dropped from `CLAUDE.md` with it.
- **Tests:** `tests/test_privacy_scan.py` pins the scan's line check: each generic
  pattern, the noreply allow-list (anchored, so a look-alike domain is still caught),
  private terms, and the `privacy-scan: allow` marker. The suite is now 32 tests.

## 0.1.0 — 2026-11-28

First release. Brings the knowledge-hub skills that had lived in two hubs' project scope
into one plugin, made hub-agnostic through a per-hub profile (`.claude/knowledge-hub.md`).

- **From the identity hub:** `add-new-resource`, `weave-into-wiki` → `weave-into-hub`,
  `query-the-hub`, `tend-the-wiki` → `tend-the-hub`, `sync-ecosystem-data` (with its
  transcript, browser and GitHub-stars collectors), and `backfill-source` (with the
  bookmark merger and the history digester).
- **From the consulting hub:** its `add-new-resource` variant (hash dedupe, the "not raw"
  test, credential redaction) and `weave-into-pages` (the `note-and-list` conflict mode,
  dated records), both merged into the shared skills. Its communication-log build is now
  `build-contact-log`, with a generic merger. Its recording transcription and diarization
  tools are now `transcribe-recording`, with speaker names as arguments.
- **From the user-level `knowledge-base-setup`:** `setup-hub`, which now also writes the
  profile. Three rules changed on the way: the hub CLAUDE.md limit is 100 lines (was
  60), duplicate hashing is SHA-256 (was MD5), and a hub's rules file may allow rare,
  logged renames inside raw/ (was: move time is the only rename window).
- **New:** `references/hub-profile.md` (the contract), `references/profile-template.md`,
  and `scripts/hub.py` (locate, raw manifest and verify, lint, count).
- **Repo guard:** the repo is public, so `scripts/dev/privacy_scan.py` runs from the
  git hooks in `.githooks/` (every commit and push) and from CI, blocking personal and
  client data.
- **Tests:** `tests/test_hub.py` (stdlib `unittest`) pins `hub.py`: profile parsing
  (CRLF included), hub discovery, the raw manifest and verify (same-size edits,
  removals, renames, `--allow-added`), and lint. CI runs it on Ubuntu and Windows.
  `hub.py` now closes every file it reads.
- **Skill descriptions:** seven descriptions now say only when to use the skill, not
  how it works, so an agent loads the body and doesn't act on a summary. No rule was
  lost; each dropped clause already lived in its skill's body:
  - `add-new-resource`: "files it unaltered … hands off to weave-into-hub" → steps 3
    and 7.
  - `backfill-source`: "chunked and resumable" → the **Chunked and resumable** rule;
    the description now triggers on resuming a stopped backfill.
  - `query-the-hub`: "written layer first, then raw/; offers (never assumes) to keep the
    answer" → steps 2–4 and the ground rules.
  - `setup-hub`: "proposes first; nothing moves without sign-off" → step 1. The
    description now names the raw/ + wiki/ shape, to tell it apart from generic
    knowledge-base skills.
  - `tend-the-hub`: "reports first; mechanical fixes only; each merge, deletion, rename
    or split asked as its own question" → the opening rules and Pass 1.
  - `transcribe-recording`: "derived transcript beside the extractions; the recording
    stays in raw/" → the opening paragraph.
  - `weave-into-hub`: "reads for meaning … does not re-verify or rewrite existing
    pages" → rule 5, **Weave, don't audit**.
