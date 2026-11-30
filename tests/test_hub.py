"""Tests for scripts/hub.py, the helper every skill calls first.

What is pinned here, and why it matters:
  - parse_frontmatter / resolve: a hub's profile decides every path a skill writes to.
    A misread profile sends writes to the wrong folder.
  - find_root: the walk-up that picks which hub a skill acts on.
  - manifest + verify: the proof that raw/ stayed byte-identical. A verify that misses a
    change would let a skill silently alter the owner's originals.
  - lint: the dead-link, index-drift and orphan report that tend-the-hub acts on.

Stdlib only (repo rule 4). Run: python -I -m unittest discover -s tests
"""
import json, os, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "scripts", "hub.py")
sys.path.insert(0, os.path.dirname(SCRIPT))
import hub  # noqa: E402  (imported after the path tweak above)


def write(root, rel, text="", newline="\n"):
    """Create root/rel (and its folders) holding text, with the chosen line ending."""
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline=newline) as fh:
        fh.write(text)
    return path


def run_cli(*args):
    """Run hub.py the way skills do (python -I), return (exit code, parsed JSON)."""
    proc = subprocess.run([sys.executable, "-I", SCRIPT, *args], capture_output=True, text=True, encoding="utf-8")
    return proc.returncode, json.loads(proc.stdout)


class HubCase(unittest.TestCase):
    """Each test gets a fresh, empty temp folder as its hub root."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()


class TestFrontmatter(unittest.TestCase):
    def test_scalars_nested_maps_quotes_and_comments(self):
        text = '---\nname: "Hub"\nconflicts: note-and-list   # inline comment\n# whole-line comment\nlayers:\n  raw: originals\n  written: pages\n---\n## Ground rules\nbody\n'
        data, body = hub.parse_frontmatter(text)
        self.assertEqual(data["name"], "Hub")                      # quotes stripped
        self.assertEqual(data["conflicts"], "note-and-list")       # inline comment dropped
        self.assertEqual(data["layers"], {"raw": "originals", "written": "pages"})
        self.assertIn("## Ground rules", body)

    def test_crlf_profile_reads_like_lf(self):
        # Profiles written on Windows are CRLF; values must not keep a trailing \r.
        lf = "---\nname: Hub\nlayers:\n  raw: originals\n---\nbody\n"
        self.assertEqual(hub.parse_frontmatter(lf)[0], hub.parse_frontmatter(lf.replace("\n", "\r\n"))[0])

    def test_no_or_unclosed_frontmatter_is_empty(self):
        self.assertEqual(hub.parse_frontmatter("# Just a page\n")[0], {})
        self.assertEqual(hub.parse_frontmatter("---\nname: x\nnever closed\n")[0], {})

    def test_sections_map_level_two_headings_only(self):
        found = hub.sections("intro\n## Ground rules\na\n### Sub\nb\n## Query\nc\n")
        self.assertEqual(sorted(found), ["Ground rules", "Query"])
        self.assertIn("### Sub", found["Ground rules"])            # level 3 stays inside its parent


class TestFindRoot(HubCase):
    def test_walks_up_to_raw_plus_written_layout(self):
        os.makedirs(os.path.join(self.root, "raw"))
        deep = os.path.join(self.root, "pages", "a", "b")
        os.makedirs(deep)
        self.assertEqual(hub.find_root(deep), self.root)

    def test_profile_alone_marks_a_hub(self):
        write(self.root, ".claude/knowledge-hub.md", "---\nname: x\n---\n")
        self.assertEqual(hub.find_root(self.root), self.root)

    def test_raw_without_written_layer_is_not_a_hub(self):
        os.makedirs(os.path.join(self.root, "raw"))
        self.assertFalse(hub.is_hub(self.root))

    def test_cli_exit_2_when_no_hub(self):
        code, out = run_cli("locate", self.root)
        self.assertEqual(code, 2)
        self.assertIsNone(out["root"])


class TestResolve(HubCase):
    def test_inferred_layout_without_profile(self):
        os.makedirs(os.path.join(self.root, "raw"))
        write(self.root, "pages/x.md")
        write(self.root, "index.md")                               # pages/ hubs keep the index at the root
        info = hub.resolve(self.root)
        self.assertIsNone(info["profile"])
        self.assertEqual(info["layers"]["written"], "pages")
        self.assertEqual(info["spine"]["index"], "index.md")
        self.assertEqual(info["rulesFile"], "index.md")            # no CLAUDE.md -> the index
        self.assertIn("pages/changelog.md", info["missing"])

    def test_profile_overrides_and_rules_file(self):
        write(self.root, ".claude/knowledge-hub.md",
              "---\nname: H\nrules-file: RULES.md\nlayers:\n  raw: originals\n  written: wiki\nspine:\n  index: wiki/home.md\n---\n## Query\nq\n",
              newline="\r\n")
        info = hub.resolve(self.root)
        self.assertEqual(info["layers"]["raw"], "originals")
        self.assertEqual(info["spine"]["index"], "wiki/home.md")
        self.assertEqual(info["rulesFile"], "RULES.md")
        self.assertEqual(info["sections"], ["Query"])
        self.assertEqual(info["layers"]["extractions"], "output/extractions")  # derived default


class TestManifestVerify(HubCase):
    """verify must catch every kind of change to raw/, including same-size edits."""

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.root, "wiki"))
        write(self.root, "raw/a.txt", "alpha")
        write(self.root, "raw/sub/é note.md", "unicode name")    # non-ASCII filename
        self.manifest = os.path.join(self.root, "m.json")
        code, out = run_cli("manifest", self.root, "--out", self.manifest)
        self.assertEqual((code, out["files"]), (0, 2))

    def verify(self, *extra):
        return run_cli("verify", self.root, "--manifest", self.manifest, *extra)

    def test_untouched_raw_passes(self):
        code, out = self.verify()
        self.assertEqual((code, out["ok"]), (0, True))

    def test_same_size_edit_is_caught(self):
        write(self.root, "raw/a.txt", "ALPHA")                     # same length, different bytes
        code, out = self.verify()
        self.assertEqual((code, out["changed"]), (1, ["raw/a.txt"]))

    def test_removed_file_is_caught_even_with_allow_added(self):
        os.remove(os.path.join(self.root, "raw", "a.txt"))
        code, out = self.verify("--allow-added")
        self.assertEqual((code, out["removed"]), (1, ["raw/a.txt"]))

    def test_added_file_fails_unless_allowed(self):
        write(self.root, "raw/new.txt", "n")
        self.assertEqual(self.verify()[0], 1)
        code, out = self.verify("--allow-added")
        self.assertEqual((code, out["added"]), (0, ["raw/new.txt"]))

    def test_rename_counts_as_removed_plus_added(self):
        os.rename(os.path.join(self.root, "raw", "a.txt"), os.path.join(self.root, "raw", "b.txt"))
        code, out = self.verify("--allow-added")
        self.assertEqual((code, out["removed"], out["added"]), (1, ["raw/a.txt"], ["raw/b.txt"]))


class TestLint(HubCase):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.root, "raw"))

    def lint(self):
        return hub.lint(self.root)

    def test_clean_hub_reports_nothing(self):
        write(self.root, "wiki/index.md", "[A](a.md) [B](<b page.md>)\n")
        write(self.root, "wiki/a.md", "[B](b%20page.md)\n")       # %20 and <angle> links both resolve
        write(self.root, "wiki/b page.md", "[A](a.md#part)\n")    # anchors are ignored
        write(self.root, "wiki/changelog.md", "")
        report = self.lint()
        self.assertEqual((report["deadLinks"], report["notInIndex"], report["orphans"]), ([], [], []))

    def test_dead_link_found_but_changelog_history_exempt(self):
        write(self.root, "wiki/index.md", "[A](a.md)\n")
        write(self.root, "wiki/a.md", "[gone](gone.md) [web](https://example.com)\n")
        write(self.root, "wiki/changelog.md", "[old](deleted.md)\n")
        self.assertEqual(self.lint()["deadLinks"], [{"page": "wiki/a.md", "link": "gone.md"}])

    def test_orphan_linked_only_from_index(self):
        write(self.root, "wiki/index.md", "[A](a.md) [B](b.md)\n")
        write(self.root, "wiki/a.md", "[B](b.md)\n")
        write(self.root, "wiki/b.md", "")
        write(self.root, "wiki/changelog.md", "")
        self.assertEqual(self.lint()["orphans"], ["wiki/a.md"])   # only the index points at a.md

    def test_index_name_must_match_whole_filename(self):
        # life-timeline.md in the index must not count as listing timeline.md
        write(self.root, "wiki/index.md", "- [L](life-timeline.md)\n")
        write(self.root, "wiki/life-timeline.md", "[T](timeline.md)\n")
        write(self.root, "wiki/timeline.md", "[L](life-timeline.md)\n")
        write(self.root, "wiki/changelog.md", "")
        self.assertEqual(self.lint()["notInIndex"], ["wiki/timeline.md"])

    def test_index_entry_with_no_page(self):
        write(self.root, "wiki/index.md", "| `ghost-page.md` | gone |\nnotes - full transcript.md\n")
        write(self.root, "wiki/changelog.md", "")
        self.assertEqual(self.lint()["indexMissingPage"], ["ghost-page.md"])  # transcript.md tail ignored

    def test_sync_run_manifests_are_exempt(self):
        write(self.root, "wiki/index.md", "")
        write(self.root, "wiki/changelog.md", "")
        write(self.root, "wiki/sync-runs/2026-11-01.md", "")
        report = self.lint()
        self.assertEqual((report["notInIndex"], report["orphans"]), ([], []))


if __name__ == "__main__":
    unittest.main()
