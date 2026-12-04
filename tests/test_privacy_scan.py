"""Tests for scripts/dev/privacy_scan.py, the guard that keeps this public repo clean.

What is pinned here, and why it matters:
  - check_line: the one function every hook and CI run sends text through. If a
    pattern stops matching, personal data can reach GitHub with every check green.
  - The allow-list for noreply addresses must match the whole domain, so a look-alike
    domain that merely contains it is still caught.

The sample values below are built by joining pieces ("name" + "@" + "domain"), so this
file's own source lines don't trip the scan when it is committed.

Stdlib only (repo rule 4). Run: python -I -m unittest discover -s tests
"""
import os, re, sys, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts", "dev"))
import privacy_scan  # noqa: E402  (imported after the path tweak above)

AT = "@"


def hits(text, terms=()):
    """Labels check_line reports for one line, with optional private-term regexes."""
    return privacy_scan.check_line(text, [re.compile(re.escape(t), re.I) for t in terms])


class GenericPatterns(unittest.TestCase):
    """Each generic pattern catches its kind of data and leaves ordinary text alone."""

    def test_plain_prose_is_clean(self):
        self.assertEqual(hits("Run hub.py lint against every live hub."), [])

    def test_each_kind_is_caught(self):
        # One sample per label in privacy_scan.PATTERNS (privacy_scan.py#25-33).
        samples = {
            "email address": "mail alice" + AT + "corp.io today",
            "home-directory path": "see C:" + "\\Users\\" + "bob\\notes.txt",
            "mapped network drive": "copied to Z" + ":\\Clients\\file.docx",
            "phone number": "call 555" + "-123-4567",
            "private key": "-----BEGIN RSA " + "PRIVATE KEY-----",
            "token": "token ghp" + "_" + "a" * 36,
        }
        for label, text in samples.items():
            with self.subTest(label=label):
                self.assertIn(label, hits(text))

    def test_unix_home_path_is_caught_but_placeholders_are_not(self):
        self.assertIn("home-directory path", hits("/home" + "/carol/projects"))
        self.assertEqual(hits("/home" + "/<you>/projects"), [])  # documentation placeholder

    def test_windows_home_placeholders_are_not_paths(self):
        # %USERPROFILE%-style and <name> placeholders are how docs spell a home folder.
        self.assertEqual(hits("C:" + "\\Users\\<you>\\.claude"), [])
        self.assertEqual(hits("C:" + "\\Users\\Public\\shared"), [])

    def test_each_label_reported_once_per_line(self):
        line = "a" + AT + "corp.io and b" + AT + "corp.io"
        self.assertEqual(hits(line), ["email address"])


class EmailAllowList(unittest.TestCase):
    """Noreply and example addresses are fine; everything else is a finding."""

    def test_noreply_and_example_addresses_pass(self):
        for addr in ("123+me" + AT + "users.noreply.github.com",
                     "noreply" + AT + "anthropic.com",
                     "someone" + AT + "example.org"):
            with self.subTest(addr=addr):
                self.assertEqual(hits(f"author: {addr}"), [])

    def test_lookalike_domain_is_still_caught(self):
        # The allow-list is anchored at the end ($), so a suffix after it fails.
        self.assertIn("email address", hits("me" + AT + "users.noreply.github.com.evil.io"))

    def test_allowed_address_does_not_hide_a_real_one(self):
        line = "x" + AT + "example.com cc real" + AT + "corp.io"
        self.assertIn("email address", hits(line))


class TermsAndOptOut(unittest.TestCase):
    """Private terms come from outside the repo; the allow marker silences one line."""

    def test_private_term_is_caught_case_insensitively(self):
        self.assertEqual(hits("Notes for ACME Holdings", terms=["acme holdings"]), ["private term"])

    def test_private_term_label_never_names_the_term(self):
        # The output may be pasted elsewhere, so the label must not leak the term.
        for label in hits("acme", terms=["acme"]):
            self.assertNotIn("acme", label.lower())

    def test_allow_marker_silences_the_line(self):
        line = "call 555" + "-123-4567  # privacy-scan" + ": allow"
        self.assertEqual(hits(line, terms=["call"]), [])


if __name__ == "__main__":
    unittest.main()
