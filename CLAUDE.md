# knowledge-hub: repo rules

A Claude Code plugin: shared skills for any knowledge hub. **This repo is public.**

1. **Hub-agnostic.** No hub's paths, client names, people, sources, or rulings in
   `skills/`, `references/` or `scripts/`. Anything that differs between hubs goes in
   that hub's `.claude/knowledge-hub.md`. If a skill needs a new kind of setting, add a
   profile section to `references/hub-profile.md` and the template. Don't hard-code it.
2. **Every skill reads the contract first** (`references/hub-profile.md`), and resolves
   paths through `scripts/hub.py locate`, never by assuming `wiki/` or `raw/`.
3. **No rule is lost in a rewrite.** When changing a skill, every rule sentence it held
   must land in the new text or in the hubs' profiles. Record the mapping in that hub's
   changelog.
4. **Scripts:** stdlib Python only, except `transcribe-recording`'s ML scripts. They are
   read-only on raw/, print JSON, and are run with `python -I`.
5. **Gitflow:** work on `develop` or `feature/*`; release via `release/X.Y.Z`, tag
   `vX.Y.Z` on `main`, with `plugin.json`'s version matching. InterfaceLayer pins the
   tag.
6. **Validate** before release: the `plugin-dev:plugin-validator` agent, plus
   `hub.py locate` and `hub.py lint` run against every live hub.
7. **Public repo: no personal or client data, ever.** Hooks in `.githooks/` run
   `scripts/dev/privacy_scan.py` on every commit (staged lines) and every push (whole
   tree; the commit-email check is disabled, since a public commit email is fine).
   In a new clone, run `git config core.hooksPath .githooks`
   first. Never bypass them with `--no-verify`. Client and private project names go in
   `.git/info/private-terms` or `~/.config/privacy-scan/terms.txt`, never in a tracked
   file. CI repeats the generic scan.
