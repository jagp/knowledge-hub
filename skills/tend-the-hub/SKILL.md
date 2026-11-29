---
name: tend-the-hub
description: Use when the owner asks to tidy, lint, clean up, or "tend" a knowledge hub's wiki or pages — dead links, orphan pages, index drift, redundant or misnamed topics, sprawling pages, vestigial hedges — or after several weaves have piled up. Reports first; fixes only mechanical link and index breaks on its own; every merge, deletion, rename, or split goes to the owner as its own question before anything changes.
argument-hint: "[--hub <path>] [--report-only]"
---

# Tend the Hub

`weave-into-hub` adds meaning and is forbidden to audit. This skill is the audit. It
keeps the written layer navigable without changing what it says. It is structural
maintenance, not a re-reading of the evidence: never revise a finding, an inference
label or a quote here.

**First:** read `../../references/hub-profile.md`, locate the hub, and read its rules
file and profile (`## Ground rules`, `## Tend`, `## Checks`). `--report-only` runs Pass
1's report and stops. It writes nothing and needs no profile.

## The gate

**Every judgment call that would merge, delete, rename or split a topic goes to the
owner first, one item per question, with the evidence.**

- Use AskUserQuestion: one question per item (up to 4 per call), the evidence in the
  question text, the file paths in the option descriptions.
- No bundled "apply all" option, and no recommended default that applies itself.
- An unanswered item is left exactly as it was. The owner's answer applies to that item
  only.

Mechanical fixes (below) need no question. If you're unsure whether a fix is mechanical,
it is a judgment call.

## Ground rules

- The raw layer is read-only. Never write, rename or delete there.
- The changelog is append-only history. Its old filenames and links are records, not
  dead links: never "fix" them.
- Quotes stay verbatim, typos included. Text moved during a merge is copied
  byte-for-byte.
- Nothing is silently lost. Any removed or merged-away text is kept verbatim in the
  changelog before it leaves its page.
- Logs record what was done and the counts, with no catalog of what was skipped.
- **Conflicts** follow the profile's `conflicts` mode (contract §4.6). An example is two
  pages that disagree, or a hedge on one page that another page already resolves.
  - `ask-now`: ask then and there, apply the answer, and log the ruling where the
    profile says.
  - `note-and-list`: add the item to the affected page's open discrepancies.

  In `ask-now` mode, never leave or add an uncertainty marker. In either mode, never
  silently rewrite.

## Pass 1: links and index (report, then fix the mechanical ones)

Build the inventory with `hub.py lint <root>`. It covers every page in the written
layer, every `](target)` link outside the changelog, and every page the index names.
Then check its findings by hand.

Report:

1. **Dead links:** a link to a page or raw/ path that doesn't exist. Check raw/ paths
   with Glob, and strip `#anchors` first.
2. **Index drift, both directions:** pages on disk missing from the index, and index
   entries whose page is gone. Also note any index summary that no longer matches its
   page's lede. The script reports both directions (`notInIndex`, `indexMissingPage`)
   and counts a page named in backticks as indexed. Use the profile's `## Tend` for the
   index section that drift is measured against, if it names one. Rows in a
   planned-pages table also appear in `indexMissingPage`; they are plans, not drift.
3. **Orphans:** pages with no inbound link from any other page except the index. Spine
   pages and the profile's `## Tend` exemptions don't count. For each orphan, suggest
   up to 3 pages that should link to it.

Fix without asking (mechanical):

- A dead link with **exactly one** obvious target, such as a renamed page logged old→new
  in the changelog, or a case or extension typo. If it's ambiguous, report it only.
  Never create a stub page to make a link resolve.
- A missing index entry for an existing page: one line, with its lede as the summary.
- Reciprocal "See also" links for orphans, per the suggestions above.

Index entries for missing pages, stale summaries, and anything else go in the report as
questions.

## Pass 2: redundant and misnamed topics (always gated)

Work in two stages, cheap then expensive:

1. **Titles first.** List every page's filename, H1, and any "also called" names. Flag
   pairs that share key words, where one name contains the other, that are synonyms in
   any lexicon page the profile names, or that cover the same era or entity under two
   names.
2. **Bodies only for flagged pairs.** Read both pages and judge real overlap: the same
   subject, the same sources cited, the same quotes.

Give each pair a verdict with a one-sentence reason: `merge`, `keep-separate` or
`needs-review`.

- `keep-separate` pairs that should cross-link get reciprocal "See also" lines. That is
  mechanical.
- Every `merge` and `needs-review` pair goes through **the gate**, with:
  - what each page covers and how much overlaps, with a quote or two as proof;
  - which page you'd keep and why. The tiebreak order is: more inbound links, then the
    name the owner uses (their word choice is evidence, so check the pages the profile
    names), then the longer body;
  - the options: merge into A, merge into B, keep both and cross-link, or rename one
    (offer names).

### Applying an approved merge

1. Append the merged-away page's unique text to the changelog, verbatim, under this
   run's entry.
2. Move the unique content into the surviving page as a dated section,
   `## <Title> (merged from <old>.md, YYYY-MM-DD)`. Add a line near the top of that
   page: `Also called: <old name>`.
3. Delete the old page, with no redirect stub. Every link gets rewritten, and the
   changelog records old→new.
4. Rewrite every link to the old page across the written layer (except the changelog),
   then grep to confirm none remain.
5. Update the index.

Approved renames and deletions follow the same steps. A rename logs old→new, rewrites
links and updates the index. A deletion keeps the page's unique text in the changelog
first.

## Pass 3: unneeded complexity (report, then gated)

There are no mechanical fixes here: everything is a suggestion through the gate. Flag
only what clearly costs a reader something:

- **A page carrying two index-level topics,** meaning it would need two index lines to
  describe honestly. Propose a split.
- **Repeated substance:** the same paragraph, table or timeline on several pages.
  Propose one home plus links. Hub pages that summarize and link are by design, so
  leave them alone.
- **Dead weight:** empty or placeholder sections, and "TODO" headings that nothing has
  filled.
- **Structure for its own sake:** a subfolder that holds one page, or headings deeper
  than `###` on a short page.
- **Vestigial hedges:** "unnamed", "unidentified", "not asserted", "unconfirmed",
  "(identity …)" stand-ins, plus any hedge words the profile's `## Tend` section lists.
  Check whether another page already resolves each one. Either way, it is a conflict
  item now.

Don't flag a page for length alone. Long hub pages are usually dense on purpose.

## Close out

- **Checks** (run them):
  - `hub.py lint`: no dead links outside the changelog and `notInIndex` empty. Every
    `indexMissingPage` entry is accounted for as a planned-page row or a mention of a
    file that isn't a page (check the profile's orphan exemptions by hand too);
  - `hub.py count`: the raw/ file count is unchanged;
  - lint's `pages` count equals the count before − approved merges and
    deletions + approved splits.
- **Changelog:** one dated entry. Start it with a summary line:
  `TEND: N dead links (M fixed), N orphans (M linked), N index fixes, N duplicate pairs (M merged), N complexity items (M applied)`.
  Then list the mechanical fixes and each approved change, with the preserved text.
- **Session log:** one line with the same counts.

## Report to the owner

Keep it short, in this order:

1. questions still open, if any were deferred;
2. what changed, one line each;
3. the summary counts;
4. check results, in one line.

## What this skill is not

- Not a weave and not a fact-check: content, readings and inference labels stay as
  they are.
- Not for raw/ organization. That is `add-new-resource`.
- Not an auto-merger: no merge, deletion, rename or split without the owner's answer to
  that item.
