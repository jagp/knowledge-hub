# Changelog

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
