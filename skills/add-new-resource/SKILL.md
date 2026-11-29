---
name: add-new-resource
description: Use when the owner shares a new source file for a knowledge hub (transcript, chat export, meeting recording, notes from memory, contract, invoice, proposal, image, email or text export, portal capture, web snapshot, or their own writing), or asks to file something into raw/. Files it unaltered, indexes it, logs it, then hands off to weave-into-hub.
argument-hint: "[--hub <path>] <file or files to file>"
---

# Add New Resource

File new originals into the hub's raw layer and update every index entry that should
reference them. Filing is bookkeeping. What the material means belongs to
`weave-into-hub`.

**First:** read `../../references/hub-profile.md`. Then locate the hub and read its
rules file and profile, especially `## Raw map`, `## Filing rules` and
`## Ground rules`. Those outrank this recipe.

Before the first file moves, run `hub.py manifest` into the scratchpad. The close-out
check needs it.

## The recipe, in order

1. **Type → destination.** Use the profile's `## Raw map`. If there's no map, read the
   raw/ subfolders the index already describes and follow the pattern.
   - A genuinely new type of source gets a new raw/ subfolder. Adding is allowed;
     reorganizing existing content is not.
   - **Not raw:** anything derived or meant to be edited, such as extracts with
     Claude's summaries, build inputs or scripts. Those go to the hub's tools or output
     layer. The test is whether anyone will ever edit the file, not who made it. A
     verbatim extraction, such as a text-message export or a page snapshot, *is* raw.
2. **Name it before it lands:** `YYYY-MM-DD - short descriptive title.ext`.
   - Take the date from the content or from the owner. Use `undated - …` when it is
     unknown.
   - Record an inferred date as an inference, never as fact.
   - Mark recollections as such, for example "notes dictated from memory, written 4
     days later".
3. **Move it in unaltered.** Content stays byte-identical. Hash every file with SHA-256
   before and after the move. A mismatch is a
   stop, not a footnote.
   - Before filing, compare the hash against files already in raw/. If it's a
     duplicate, don't file it. Report it and let the owner decide whether to delete
     the incoming copy.
   - Never touch neighboring raw/ files while filing.
4. **Update the index** (`spine.index`).
   - Add a row or bullet in the matching section: date, file, and one line on what it
     holds. Follow the format the index already uses.
   - Then revisit the sections that track meaning: themes, flags, pages, and
     planned-pages tables. If the new source strengthens, contradicts, or adds a theme,
     an open question, or a stale or planned page, note that too.
5. **Append to the changelog** (`spine.changelog`).
   - Record the original name and location, the name it was filed as, the destination,
     and the date basis or inference.
   - Also record that the hashes matched, any duplicates you didn't file, and any new
     subfolder.
   - A batch gets one section, for example `## YYYY-MM-DD: <batch name>` with a table.
6. **Report in one short line:** where it went, what the index now says, and anything
   flagged for the owner.
7. **Hand off to weaving.** Invoke `weave-into-hub` with the **full list** of raw/
   paths filed in this run, whether one or many. The batch is the argument, never only
   the last item. Include companions filed alongside, such as the recording that goes
   with a transcript or the attachments a message references.

**Batch arrivals:** repeat steps 1–5 for each file, then make one changelog section and
one step-7 handoff for the whole batch.

## Close-out check

Run `hub.py verify <root> --manifest <file> --allow-added`. Nothing may come back
`changed` or `removed`, and `added` must equal the files you filed.

## Always, in every hub

- **Credentials:** if a source contains passwords, logins or account numbers, redact
  them in any copy or quote you make. Never copy that passage verbatim outside raw/.
- **Personal material:** when a source mixes the hub's subject with unrelated personal
  material, the profile's `## Filing rules` decides what gets filed. Without a rule,
  file only the relevant extract and ask about the rest.
- Intimate material is never filed, wherever it comes from.
