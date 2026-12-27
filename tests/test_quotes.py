"""Tests for scripts/quotes.py, the check that every quote in the written layer is real.

What is pinned here, and why it matters:
  - each way a quote can be wrong (a changed word, wrong speaker, wrong file, wrong date)
    is caught and named, with the original beside it;
  - true quotes are not flagged for differences that are only layout or typography. A
    check that cries wolf stops being read;
  - what the check cannot settle is reported as unverified, never as passed.

Stdlib only (repo rule 4). Run: python -I -m unittest discover -s tests
"""
import json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "quotes.py")

MEETING = """# Planning call

## 2024-03-04

Avery: We should move the launch to June, not May.
Blake: I can not support that without a budget.
We tried it before and it cost us the spring.

## 2024-04-10

Avery: The budget is approved, so lets go.
"""


class QuoteCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.write("raw/calls/planning.md", MEETING)
        self.write("wiki/index.md", "# Index\n")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def check(self, page):
        self.write("wiki/page.md", page)
        proc = subprocess.run([sys.executable, "-I", SCRIPT, self.root], capture_output=True,
                              text=True, encoding="utf-8")
        self.assertIn(proc.returncode, (0, 1), proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(proc.returncode, 0 if out["ok"] else 1)
        return out

    def problems(self, page):
        return [m["problem"] for m in self.check(page)["mismatches"]]

    # ----- true quotes pass -----

    def test_true_block_quote_with_full_attribution_passes(self):
        out = self.check("> We should move the launch to June, not May.\n"
                         "> — Avery, 2024-03-04, `raw/calls/planning.md`\n")
        self.assertEqual(out["mismatches"], [])
        self.assertEqual(out["verified"], 1)
        self.assertEqual(out["unverified"], [])

    def test_true_inline_quote_in_prose_passes(self):
        out = self.check('On 2024-04-10 Avery said "The budget is approved, so lets go" '
                         '([call](../raw/calls/planning.md)).\n')
        self.assertEqual((out["mismatches"], out["verified"]), ([], 1))

    def test_line_wraps_and_curly_marks_are_not_changes(self):
        self.write("raw/note.txt", "I don't think\n   it's \"done\" yet - ask again.")
        self.assertEqual(self.problems("> I don’t think it’s “done” yet – ask\n> again.\n> — `raw/note.txt`\n"), [])

    def test_quote_across_two_source_lines_passes(self):
        self.assertEqual(self.problems('"without a budget. We tried it before" (Blake, raw/calls/planning.md)\n'), [])

    def test_ellipsis_and_bracketed_gloss_pass_when_the_pieces_are_real(self):
        self.assertEqual(self.problems('"We should move the launch […] not May" (raw/calls/planning.md)\n'), [])
        self.assertEqual(self.problems('"We [the team] should move the launch" (raw/calls/planning.md)\n'), [])

    def test_comma_inside_the_closing_mark_passes(self):
        self.assertEqual(self.problems('"We should move the launch," Avery said (raw/calls/planning.md).\n'), [])

    # ----- the four alterations -----

    def test_changed_word_is_named_with_the_original(self):
        out = self.check("> We should move the launch to July, not May.\n> — Avery, `raw/calls/planning.md`\n")
        m = out["mismatches"][0]
        self.assertEqual(m["problem"], "altered")
        self.assertIn("June", m["original"])
        self.assertEqual(m["foundIn"], "raw/calls/planning.md:5")
        self.assertEqual(m["page"], "wiki/page.md")
        self.assertEqual(m["line"], 1)

    def test_dropped_negation_inside_a_word_is_caught(self):
        self.write("raw/n.txt", "They cannot support that plan at all.")
        self.assertEqual(self.problems('"not support that plan at all" (raw/n.txt)\n'), ["altered"])

    def test_changed_case_and_fixed_typo_are_caught(self):
        self.assertEqual(self.problems('"The budget is approved, so let\'s go" (raw/calls/planning.md)\n'), ["altered"])

    def test_wrong_speaker_is_named(self):
        out = self.check("> We should move the launch to June, not May.\n> — Blake, `raw/calls/planning.md`\n")
        self.assertEqual(out["mismatches"][0]["problem"], "wrong-speaker")
        self.assertEqual(out["mismatches"][0]["original"], "Avery")

    def test_wrong_speaker_in_prose_is_caught(self):
        self.assertEqual(self.problems('Blake said "We should move the launch to June" (raw/calls/planning.md).\n'),
                         ["wrong-speaker"])

    def test_speaker_carries_over_unlabelled_continuation_lines(self):
        self.assertEqual(self.problems('"We tried it before and it cost us" (Avery, raw/calls/planning.md)\n'),
                         ["wrong-speaker"])

    def test_speaker_absent_from_the_source_is_caught(self):
        self.assertEqual(self.problems("> We should move the launch to June, not May.\n> — Casey, `raw/calls/planning.md`\n"),
                         ["wrong-speaker"])

    def test_wrong_date_is_named(self):
        out = self.check("> We should move the launch to June, not May.\n> — Avery, 2024-04-10, `raw/calls/planning.md`\n")
        self.assertEqual(out["mismatches"][0]["problem"], "wrong-date")
        self.assertEqual(out["mismatches"][0]["original"], "2024-03-04")

    def test_written_out_dates_compare_at_their_own_precision(self):
        page = "> We should move the launch to June, not May.\n> — Avery, %s, `raw/calls/planning.md`\n"
        for good in ("4 March 2024", "March 4, 2024", "March 2024", "Mar 4"):
            self.assertEqual(self.problems(page % good), [], good)
        for bad in ("5 March 2024", "April 2024", "March 4, 2023"):
            self.assertEqual(self.problems(page % bad), ["wrong-date"], bad)

    def test_date_from_the_file_name_is_used_when_the_text_has_none(self):
        self.write("raw/2023-07-01 - memo.txt", "Costs doubled over the winter months.")
        self.assertEqual(self.problems('"Costs doubled over the winter" (2023-08-01, `raw/2023-07-01 - memo.txt`)\n'),
                         ["wrong-date"])

    def test_wrong_file_names_the_right_one(self):
        self.write("raw/other.txt", "Nothing relevant is in here.")
        out = self.check("> We should move the launch to June, not May.\n> — Avery, `raw/other.txt`\n")
        self.assertEqual(out["mismatches"][0]["problem"], "wrong-file")
        self.assertEqual(out["mismatches"][0]["foundIn"], "raw/calls/planning.md:5")

    def test_invented_quote_is_not_found(self):
        self.assertEqual(self.problems('"Purple elephants danced beside the quiet harbour" (raw/calls/planning.md)\n'),
                         ["not-found"])

    def test_missing_source_file_is_named(self):
        self.assertEqual(self.problems('"Purple elephants danced beside the harbour" (raw/gone.md)\n'), ["missing-source"])

    # ----- sources that are not plain prose -----

    def test_jsonl_session_gives_speaker_and_date(self):
        rows = [{"type": "user", "timestamp": "2025-01-02T10:00:00Z",
                 "message": {"role": "user", "content": "Please keep the\nold \"names\" as they are"}},
                {"type": "assistant", "timestamp": "2025-01-03T10:00:00Z",
                 "message": {"role": "assistant", "content": [{"type": "text", "text": "Done, the names are kept."}]}}]
        self.write("raw/s.jsonl", "\n".join(json.dumps(r) for r in rows))
        self.assertEqual(self.problems('"keep the old “names” as they are" (user, 2025-01-02, raw/s.jsonl)\n'), [])
        self.assertEqual(self.problems('"Done, the names are kept." (user, 2025-01-03, raw/s.jsonl)\n'), ["wrong-speaker"])
        self.assertEqual(self.problems('"Done, the names are kept." (assistant, 2025-01-02, raw/s.jsonl)\n'), ["wrong-date"])

    def test_html_source_is_read_as_text(self):
        self.write("raw/p.html", "<p>Salt &amp; pepper <b>go</b> on last.</p>")
        self.assertEqual(self.problems('"Salt & pepper go on last." (raw/p.html)\n'), [])

    def test_binary_source_is_checked_through_its_extraction_else_unverified(self):
        self.write("raw/letter.pdf", "%PDF\0\0")
        page = '"The harvest was late that year" (raw/letter.pdf)\n'
        self.assertEqual([u["why"] for u in self.check(page)["unverified"]], ["no-text"])
        self.write("output/extractions/letters/letter.txt", "The harvest was late that year.")
        out = self.check(page)
        self.assertEqual((out["verified"], out["unverified"], out["mismatches"]), (1, [], []))

    # ----- the many ways a page cites, and a source labels -----

    def test_footnote_wikilink_and_bare_file_name_are_citations(self):
        self.write("raw/other.txt", "Nothing relevant is in here.")
        q = "We should move the launch to June"
        for page in ('"%s"[^1]\n\n[^1]: Planning call, `raw/%s`.\n', '"%s" ([[raw/%s]])\n', '"%s" (`%s`)\n'):
            self.assertEqual(self.problems(page % (q, "calls/planning.md" if "raw/" in page else "planning.md")), [], page)
            self.assertEqual(self.problems(page % (q, "other.txt")), ["wrong-file"], page)

    def test_table_row_carries_speaker_date_and_file(self):
        row = "| Line | Who | When | File |\n|---|---|---|---|\n| \"The budget is approved, so lets go.\" | %s | %s | `raw/calls/planning.md` |\n"
        self.assertEqual(self.problems(row % ("Avery", "April 10, 2024")), [])
        self.assertEqual(self.problems(row % ("Blake", "April 10, 2024")), ["wrong-speaker"])
        self.assertEqual(self.problems(row % ("Avery", "April 11, 2024")), ["wrong-date"])

    def test_nested_quote_marks_may_change_style(self):
        self.write("raw/n.txt", 'He turned and said "Good evening." to them all.')
        self.assertEqual(self.problems("\"He turned and said 'Good evening.' to them\" (raw/n.txt)\n"), [])

    def test_bracketed_capital_marks_a_changed_first_letter(self):
        self.assertEqual(self.problems('"[w]e should move the launch" (raw/calls/planning.md)\n'), [])

    def test_chat_nicknames_and_a_date_in_the_file_name(self):
        self.write("raw/chat-2005-06-27.txt", "[09:30] <ann7> what is a good text browser?\n[09:31] <bo_b> try links or lynx first\n")
        self.assertEqual(self.problems("> try links or lynx first\n> - bo_b, 2005-06-27, raw/chat-2005-06-27.txt\n"), [])
        self.assertEqual(self.problems('ann7: "try links or lynx first" (raw/chat-2005-06-27.txt)\n'), ["wrong-speaker"])
        self.assertEqual(self.problems("> try links or lynx first\n> - bo_b, 2005-06-25, raw/chat-2005-06-27.txt\n"), ["wrong-date"])

    def test_play_labels_in_html_cells_and_with_stage_directions(self):
        rows = [("Ann", "I never said so."), ("Bob", "You wrote it down twice."), ("Ann", "That was a joke."), ("Bob", "Not to me.")]
        self.write("raw/p.xhtml", "<table>%s</table>" % "".join("<tr>\n<td>%s</td>\n<td>%s</td>\n</tr>\n" % r for r in rows))
        self.write("raw/p.txt", "\n\n".join("%s (rising). %s" % r for r in rows))
        for f in ("p.xhtml", "p.txt"):
            self.assertEqual(self.problems('Bob: "You wrote it down twice." (raw/%s)\n' % f), [], f)
            self.assertEqual(self.problems('Ann: "You wrote it down twice." (raw/%s)\n' % f), ["wrong-speaker"], f)

    def test_initials_match_the_full_name_the_source_pairs_them_with(self):
        self.write("raw/m.md", "Present: Robin Park (RPK), Sam Lee (SLE)\n\nRPK: The queue is empty now.\nSLE: Then we can stop here.\n")
        self.assertEqual(self.problems('Robin Park said "The queue is empty now" (raw/m.md).\n'), [])
        self.assertEqual(self.problems('Sam Lee said "The queue is empty now" (raw/m.md).\n'), ["wrong-speaker"])

    def test_author_named_only_by_the_file_or_its_title(self):
        self.write("raw/1961-Harlow.txt", "Address by the Minister. May 25, 1961\n\nWe choose the longer road today.\nIt will cost us more.\n")
        self.write("raw/1970-Osgood.txt", "Address by the Minister. June 2, 1970\n\nNothing else.\n")
        page = ("> It will cost us more.\n> - Harlow, raw/1961-Harlow.txt\n\n"
                "> We choose the longer road today.\n> - %s, %s, raw/1961-Harlow.txt\n")
        self.assertEqual(self.problems(page % ("Minister Harlow", "25 May 1961")), [])
        self.assertEqual(self.problems(page % ("Minister Osgood", "25 May 1961")), ["wrong-speaker"])
        self.assertEqual(self.problems(page % ("Harlow", "24 May 1961")), ["wrong-date"])

    def test_short_dated_lines_date_what_follows(self):
        self.write("raw/CHANGES.rst", "Version 2\n---------\n\nReleased 2023-09-30\n\n-   Restructure the app classes.\n\n"
                   "Version 1\n---------\n\nReleased 2021-05-21\n\n-   Add the first handler.\n")
        self.assertEqual(self.problems('September 30, 2023: "Restructure the app classes" (raw/CHANGES.rst)\n'), [])
        self.assertEqual(self.problems('September 30, 2013: "Restructure the app classes" (raw/CHANGES.rst)\n'), ["wrong-date"])

    def test_more_block_and_table_layouts(self):
        for page in ("> **%s** (March 4, 2024): \"We should move the launch to June\"\n> `raw/calls/planning.md`\n",
                     "%s:\n\n> We should move the launch to June\n\nSource: `raw/calls/planning.md`\n",
                     "| Passage | Speaker | File |\n|---|---|---|\n| We should move the launch to June | %s | `raw/calls/planning.md` |\n"):
            self.assertEqual(self.check(page % "Avery")["verified"], 1, page)
            self.assertEqual(self.problems(page % "Blake"), ["wrong-speaker"], page)

    def test_dash_and_ellipsis_typing_is_not_a_change(self):
        self.write("raw/n.txt", "We still have problems--plenty of them, and more to come before the winter is out.")
        self.assertEqual(self.problems('"problems — plenty of them . . . before the winter" (raw/n.txt)\n'), [])

    def test_prose_with_colons_and_repeated_short_lines_has_no_speakers(self):
        self.write("raw/n.txt", "He made one thing clear to\nit: nobody would go.\nThe list ran\nto: bread, salt\nand oil.\n"
                   "The error was\nlike: a door left open all night\n")
        self.assertEqual(self.problems('The text has it as "a door left open all night" (raw/n.txt).\n'), [])

    def test_people_who_share_a_surname_are_told_apart(self):
        self.write("raw/play.txt", "Lady Marl: Who left the gate open?\nMarl: I shut it at dusk.\nLady Marl: Then who came in?\nMarl: Nobody.\n")
        self.assertEqual(self.problems('"I shut it at dusk." (Lady Marl, raw/play.txt)\n'), ["wrong-speaker"])
        self.assertEqual(self.problems('"I shut it at dusk." (Marl, raw/play.txt)\n'), [])
        self.write("raw/harlow-letters.txt", "The river is high.\n\nThe road is dry again.\n")
        page = '"The river is high." (Tess Harlow, raw/harlow-letters.txt)\n\n"The road is dry again." (%s, raw/harlow-letters.txt)\n\n"The river is high." (Tess Harlow, raw/harlow-letters.txt)\n'
        for good in ("Tess Harlow", "Harlow", "TH"):
            self.assertEqual(self.problems(page % good), [], good)
        self.assertEqual(self.problems(page % "Ned Harlow"), ["wrong-speaker"])

    def test_speaker_and_date_are_read_from_wherever_the_page_puts_them(self):
        q = "We should move the launch to June"
        for page in ('- %s, %s\n  - "' + q + '"\n  - `raw/calls/planning.md`\n',
                     "**%s — %s**\n\n> " + q + "\n> `raw/calls/planning.md`\n",
                     "> [!quote] %s · %s\n> " + q + "\n> `raw/calls/planning.md`\n",
                     '"' + q + '" Those are %s\'s words from %s, in `raw/calls/planning.md`.\n',
                     '%s gives the reason (%s) — "' + q + '" — in `raw/calls/planning.md`.\n',
                     '- `raw/calls/planning.md` → %s, "' + q + '", %s\n'):
            self.assertEqual(self.check(page % ("Avery", "March 4, 2024"))["verified"], 1, page)
            self.assertEqual(self.problems(page % ("Blake", "March 4, 2024")), ["wrong-speaker"], page)
            self.assertEqual(self.problems(page % ("Avery", "March 5, 2024")), ["wrong-date"], page)

    def test_abbreviated_titles_and_initials_stay_in_one_name(self):
        self.write("raw/n.txt", "Mr. J. Alder: The gate was open.\nMrs. Birch: It was shut at nine.\nMr. J. Alder: Not so.\nMrs. Birch: I saw it.\n")
        self.assertEqual(self.problems('Mr. J. Alder says "The gate was open." (raw/n.txt)\n'), [])
        self.assertEqual(self.problems('Mrs. Birch says "The gate was open." (raw/n.txt)\n'), ["wrong-speaker"])

    def test_capital_names_with_stage_directions_and_titles(self):
        self.write("raw/p.txt", "HOLT [rising] Who took the lamp?\nIt was here.\n\nMRS. HOLT. I moved it to the hall.\n\n"
                   "HOLT. You might have said.\n\nMRS. HOLT [coldly] I did say.\n")
        self.assertEqual(self.problems('Holt: "It was here." (raw/p.txt)\n\nMrs. Holt: "I did say." (raw/p.txt)\n'), [])
        self.assertEqual(self.problems('Mrs. Holt: "It was here." (raw/p.txt)\n'), ["wrong-speaker"])

    def test_letters_with_a_stated_author_credited_to_the_person_they_are_to(self):
        self.write("raw/letters.txt", "Collected letters\n\nAuthor: Ida Marsh\n\nTo Rowan:\n\nRowan, the frost came early.\nTell Rowan the barn stands.\n")
        self.assertEqual(self.problems('Marsh: "the frost came early" (raw/letters.txt)\n'), [])
        self.assertEqual(self.problems('**Rowan**: "the frost came early" (raw/letters.txt)\n'), ["wrong-speaker"])

    def test_a_named_stranger_is_never_passed_silently(self):
        self.write("raw/n.txt", "The river rose in the night.")
        out = self.check('According to Mr. Edwin Vale, "The river rose in the night" (raw/n.txt).\n')
        self.assertEqual([u["why"] for u in out["unverified"]], ["speaker-not-labelled"])

    # ----- honesty about limits -----

    def test_named_speaker_in_an_unlabelled_source_is_unverified(self):
        self.write("raw/n.txt", "The river rose in the night.")
        out = self.check("> The river rose in the night.\n> — Avery, `raw/n.txt`\n")
        self.assertEqual(out["mismatches"], [])
        self.assertEqual([u["why"] for u in out["unverified"]], ["speaker-not-labelled"])
        self.assertEqual(out["verified"], 0)

    def test_uncited_quote_is_unverified_and_scare_quotes_are_only_counted(self):
        out = self.check('She called it "done" and "The moon was very bright that evening" too.\n')
        self.assertEqual([u["why"] for u in out["unverified"]], ["uncited"])
        self.assertEqual(out["shortSkipped"], 1)

    def test_code_and_the_changelog_are_ignored(self):
        self.write("wiki/changelog.md", '"Purple elephants danced beside the harbour" (raw/calls/planning.md)\n')
        self.assertEqual(self.check('```\nx = "Purple elephants danced beside the harbour"\n```\n')["quotes"], 0)


if __name__ == "__main__":
    unittest.main()
