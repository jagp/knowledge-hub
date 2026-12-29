# knowledge-hub

One set of Claude Code skills that runs any **knowledge hub**: a folder with a frozen
layer of originals (`raw/`) and a layer Claude maintains (`wiki/` or `pages/`). The
skills hold the method. Each hub keeps its own paths, purpose and house rules in a
profile at `<hub>/.claude/knowledge-hub.md`, so the same skills serve a personal archive,
a client engagement, or a research corpus.

```text
/plugin marketplace add jagp/interface-layer
/plugin install knowledge-hub@interface-layer
```

Contributing: run `git config core.hooksPath .githooks` after cloning. The hooks run a
privacy scan on every commit and push (see `CLAUDE.md`, rule 7).

## Skills

| Skill | When | Writes to |
|---|---|---|
| `setup-hub` | Turn a folder into a hub, or give an existing hub its profile | `raw/`, spine files, `CLAUDE.md`, profile (after sign-off) |
| `add-new-resource` | The owner shares a file | `raw/`, index, changelog; then hands off to the weave |
| `weave-into-hub` | After filing; "weave / process / flesh out" | the written layer |
| `query-the-hub` | "What do we know about…" | nothing until the owner approves |
| `tend-the-hub` | "Tidy / lint"; after several weaves | the written layer's structure; each merge or deletion is asked one by one |
| `sync-ecosystem-data` | Scheduled sync of the profile's sources | `raw/` per the profile, manifests, state |
| `backfill-source` | A source's first full pull, or a gap | same as sync |
| `build-contact-log` | One timeline of every contact with a person or client | a log page and CSV in the written layer |
| `transcribe-recording` | A recording needs a transcript or speaker labels | extractions (or raw/ via filing) |

Pipeline: **file → weave → tend**, with **query** reading across all three layers, and
**sync / backfill** feeding filing.

## How a skill finds its hub

1. An explicit `--hub <path>` (or a leading folder path) in the arguments.
2. Otherwise, walk up from the working directory to a folder with a profile, or with
   `raw/` beside `wiki/` or `pages/`.
3. Otherwise, stop and offer `setup-hub`.

`python -I scripts/hub.py locate <path>` does this and prints the resolved layout.
[`references/hub-profile.md`](references/hub-profile.md) is the contract every skill
reads first: resolution order, the profile format, and the rules that hold in every hub.
[`references/profile-template.md`](references/profile-template.md) is a blank profile.

## Helper script

`scripts/hub.py` is read-only, except for `manifest --out`:

- `locate [path]`: the hub root, layers, spine files, and profile sections.
- `manifest ROOT --out F` / `verify ROOT --manifest F [--allow-added]`: proves the raw
  layer is byte-identical after a pass.
- `lint ROOT`: dead links, pages missing from the index, and orphans. The changelog and
  run manifests are exempt.
- `count ROOT`: file counts for each layer.

`scripts/quotes.py ROOT [--page PATH]` is read-only. It checks every quote in the written
layer against its original and names each altered word and each wrong speaker, file or
date. What it can't settle is listed as unverified. On a sealed test of 400 quotes from
sources it had not been tuned on, it caught 94% of changed words, 74% of wrong files, 70%
of wrong dates and 38% of wrong speakers, and wrongly flagged 23.5% of true quotes. Use it
to find what to check, not to settle it.

`scripts/search.py ROOT "QUERY"` is a ranked search over the originals, for trying out. No
skill uses it yet.

## Development

Gitflow: `develop` is the working branch, releases go through `release/X.Y.Z` into
`main`, and `vX.Y.Z` tags are what InterfaceLayer pins. Keep hub- and client-specific
content out of this repo: it belongs in each hub's profile.

Tests: `python -I -m unittest discover -s tests`. CI runs them on every push and pull
request.
