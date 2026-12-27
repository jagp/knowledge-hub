"""Tests for scripts/search.py, the ranked search over a hub's originals.

What is pinned here: a hit names the file and line where its passage starts, the best
passage comes first, edits to raw/ show up at once, and nothing is written in the hub.

Stdlib only (repo rule 4). Run: python -I -m unittest discover -s tests
"""
import json, os, subprocess, sys, tempfile, unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "search.py")


class SearchCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root, self.cache = os.path.join(self._tmp.name, "hub"), os.path.join(self._tmp.name, "cache")
        self.write("raw/a.md", "filler line\n" * 100 + "The orchard gate code is painted on the shed door.\n")
        self.write("raw/b.md", "An orchard needs water.\n")
        self.write("wiki/index.md", "# Index\n\nThe orchard gate page.\n")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)

    def search(self, *args):
        proc = subprocess.run([sys.executable, "-I", SCRIPT, self.root, *args, "--cache", self.cache],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)["hits"]

    def test_best_passage_first_with_its_line(self):
        hit = self.search("orchard gate code")[0]
        self.assertEqual(hit["path"], "raw/a.md")
        self.assertLessEqual(hit["line"], 101)
        self.assertIn("shed door", hit["text"])

    def test_raw_only_unless_asked(self):
        self.assertEqual({h["path"] for h in self.search("orchard gate")}, {"raw/a.md", "raw/b.md"})
        self.assertIn("wiki/index.md", {h["path"] for h in self.search("orchard gate", "--layer", "all")})

    def test_changed_files_are_searched_as_they_are_now(self):
        self.search("orchard")
        self.write("raw/b.md", "A lighthouse stands here now.\n")
        self.assertEqual([h["path"] for h in self.search("lighthouse")], ["raw/b.md"])

    def test_punctuation_in_a_query_is_safe_and_the_hub_is_untouched(self):
        before = sorted(os.listdir(self.root))
        self.assertEqual(self.search('zebra" OR (NEAR -*'), [])
        self.assertEqual(sorted(os.listdir(self.root)), before)

    def test_limit(self):
        self.assertEqual(len(self.search("orchard", "--limit", "1")), 1)


if __name__ == "__main__":
    unittest.main()
