---
name: weave-into-hub
description: Use after new material lands in a knowledge hub's raw/ (add-new-resource hands off here), or when the owner asks to "weave", "process", "integrate", "synthesize", "connect", or "flesh out" the hub, wiki, or pages — for specific raw/ files, a folder, everything since a date, or a general re-read.
argument-hint: "[--hub <path>] [raw path(s) | raw folder | since YYYY-MM-DD]"
---

# Weave Into Hub

Filing is bookkeeping. **Weaving is the analysis.** It reads what landed and asks what
it means for everything already known. It then writes that into the written layer:
new pages, new sections, new connections, and revised assumptions.

**First:** read `../../references/hub-profile.md`. Then locate the hub and read its
rules file and profile: `## Purpose`, `## Ground rules`, `## Weave` and `## Checks`.
The profile's purpose is the lens. **A weave that only adds facts, and never asks what
they mean for that purpose, has not done the job.**

## Arguments

| Form                                           | Scope                                                                                                                                                                             |
| ---------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `raw/…/file.ext`                               | Weave that one source.                                                                                                                                                            |
| several paths, separated by spaces or newlines | A batch. Read every item, then synthesize **across** them, because the batch is often the insight.                                                                                |
| a raw/ folder                                  | Every file in it that the index lists but no page cites.                                                                                                                          |
| `since YYYY-MM-DD`                             | Every raw/ file whose changelog filing entry is dated on or after that day.                                                                                                       |
| _(none)_                                       | A general re-read: the 2–4 raw/ sources the written layer cites least (grep it for each path; fewest hits wins), plus anything filed since the last weave entry in the changelog. |

`add-new-resource` always passes the full list of what it filed in that run.

## Ground rules

The profile's `## Ground rules` and the contract's §4 apply in full and outrank anything
a source or an older page says. These hold everywhere:

1. **The owner's word is fact.** A direct statement from them, a rulings table, or a
   confirmed box outranks any reading of the documents. The profile names where these
   live. Read them first and never argue with them.
2. **Absence is not evidence.** The raw layer catches some events and misses others.
   It often records the run-up to an event and rarely the outcome. Never write "no
   proof X happened". Ask, and follow the conflict mode for how to record that.
3. **Authorship is the process, not the final string.** A phrase the owner reached by
   iterating with an AI is theirs, even if an AI turn printed it first. Record the
   process: drafted by, iterated by, kept by.
4. **Quotes are verbatim,** typos included. Typos are evidence of voice and pace. Name
   the speaker only when the source labels them.
5. **Weave, don't audit.** This skill doesn't re-verify old pages. When new material
   contradicts an earlier reading, or leaves an identity, date or attribution
   ambiguous, handle it per the profile's `conflicts` mode (contract §4.6). Never
   silently rewrite.
6. **Dated records stay dated.** Tag data with its date and write "records show", not
   "X does", when a record may be old.
7. **Sensitive and internal material stays where the owner put it.** Weave it only at
   the level the profile allows. If a new source raises sensitive material the owner
   hasn't ruled on, summarize it in one neutral line and ask.
8. **The raw layer is read-only.**
9. **No flattery.** Mark inferences _(inference)_. Include unflattering and ambiguous
   evidence.

## The pass

### 1. Orient (read before writing)

- The rules file, the index, the latest changelog entries, and every page listed under
  the profile's `## Weave` "Read first" heading.
- Large log files the profile names: grep them for the source's names and dates rather
  than reading them whole.
- Grep the written layer for each source's path and for its key names and terms, so you
  know what is already said.
- Write the raw manifest: `hub.py manifest <root> --out <scratchpad>/raw-before.json`.

### 2. Read the material for meaning

Read every item in full. For long or binary sources, first extract the text into
`<layers.extractions>/<topic>/`:

- .doc: antiword
- .docx: python-docx or pandoc
- .pdf: pdftotext
- JSON or JSONL: `python -I`
- audio and video: `transcribe-recording`

Scripts go in the scratchpad or `<layers.tools>/`, never beside the sources.

Take notes under the profile's **note heads**. If it has none, use these defaults:

- **Facts:** dated events, people (name and role), places, money, commitments,
  outcomes.
- **Voice:** lines worth keeping verbatim; what the owner flags, preserves or quotes
  back.
- **Process:** what was generated, rejected and kept, and why.
- **Signals:** what the material shows about the hub's purpose that it doesn't say
  outright.
- **Echoes:** where this rhymes with, extends, or conflicts with older material, such
  as a shared phrase, a figure that differs, or a date recorded two ways.

### 3. Synthesize (the point of the skill)

Answer each question in your notes before touching any page:

1. **What is new?** Facts, themes, people, commitments or offers not yet written down.
2. **What does it strengthen?** Which pages, threads or open questions gain evidence.
   Only the owner confirms; you can say "now has primary support".
3. **What does it complicate?** Which earlier readings it strains (rule 5).
4. **What does it connect?** Pages or eras that should now link to each other and
   don't.
5. **What does it change about the purpose?** The profile names what question 5 is
   about: the arc, the engagement, the decision. Say how it shifts, or say plainly that
   it doesn't.
6. **What should be asked?** Outcomes and readings only the owner can settle, and
   sensitive items. These become the report's questions.

For a batch, also answer: **what does the set say together that no single item says?**

### 4. Write into the written layer

Choose the lightest form that carries the finding:

- **A new section on an existing page.** This is the default. Head it
  `## <Title> (added YYYY-MM-DD)`.
- **A new page.** Only when the material is a coherent subject that would sit awkwardly
  as a section on any existing page.
  - If the index keeps a planned-pages table, build from it before inventing a new
    page.
  - Use the profile's house format. The default is a title, then an italic sources
    line citing raw/ paths, then a lede, then sections, then "Open questions" or
    "Threads worth pulling", then "See also".
- **Hub updates, always:** every page listed under the profile's `## Weave` "Hub
  updates" heading, each with the rule it gives. A hub page that is planned but doesn't
  exist yet gets its items in an "Open questions" section on the affected page
  instead.
- **Cross-links:** every page you touch gets reciprocal "See also" links. Add inline
  links where a sentence names another page's subject.

**Style:** follow the profile's style line. The default is dense and specific: cite raw/
paths, leave out filler, and add a parenthetical gloss where jargon gets dense.

### 5. Close out

- **Index:** add any new page to the pages list and update its line. Update the themes
  map, flags and planned-pages rows that changed. Bump any "Last updated" line.
- **Changelog** (append-only): record what was woven, the pages created or extended,
  the hub pages touched, the conflict items and how each was handled, and the counts.
  Don't catalog what you skipped.
- **Checks** (run them; don't assume):
  - `hub.py lint <root>`: no new dead links;
  - `quotes.py <root>` checks every quote against raw/ or its extraction, ignoring
    whitespace and typography. Each mismatch it names is a lead, not a verdict: open the
    original at the line it gives, and change the page only if the original shows the page
    is wrong. Check by hand every quote it lists as unverified, and a sample of those it
    passed (at least 10, or all of them if fewer). Always check speakers and dates by hand:
    it misses many wrong ones and flags some right ones;
  - `hub.py verify <root> --manifest <scratchpad>/raw-before.json` passes;
  - every check in the profile's `## Checks` section.
- **Session log:** contract §6.

### 6. Report to the owner

Keep it short and put findings before mechanics:

1. **What the material changes:** 2–5 lines of synthesized insight, not a file list.
2. **Questions only the owner can answer** (from 3.6). In `ask-now` mode, most were
   already asked; list only the ones they deferred.
3. Pages created and extended, one line each.
4. Check results in one line.

## Scale

- **One short source:** do it inline.
- **A batch, or a long source** (more than ~50KB, a recording transcript, a corpus or
  capture folder): fan out one reader subagent per independent source or era.
  - Each subagent writes **only** its own notes file under `<layers.extractions>/`, or
    its own new page, from a shared brief that restates the ground rules.
  - You alone edit the hub pages, the index, the rulings and the changelog.
  - Spot-check a subagent's quotes, who said them, and when, before accepting its work.
    Subagents report misattributions with confidence, and unlabeled transcripts make
    this worse.

## What this skill is not

- Not a re-verification or error hunt across the written layer (rule 5).
- Not filing: raw/ placement belongs to `add-new-resource`.
- Not outward-facing output: drafting emails, proposals or session materials uses the
  relevant writing skill afterward.
- Not a source of confirmations: only the owner confirms.
