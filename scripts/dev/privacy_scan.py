"""Block personal and client data from entering this public repo.

Runs from the git hooks in .githooks/ (pre-commit, pre-push) and from CI.

  privacy_scan.py --staged        scan lines being added in the index (pre-commit)
  privacy_scan.py --all [REV]     scan every file in REV's tree, default HEAD (pre-push, CI)
  privacy_scan.py --authors A..B  check commit author/committer emails in a range

Two kinds of check:
  1. Generic patterns, kept in this file: email addresses, home-directory paths,
     mapped network drives, phone numbers, keys and tokens.
  2. Private terms that must never be written down here (client names, private
     project names). They live OUTSIDE the repo, one per line, case-insensitive:
       .git/info/private-terms          (this clone only)
       ~/.config/privacy-scan/terms.txt  (every repo on this machine)
     CI has neither file, so CI runs the generic patterns only.

A line can opt out with the marker `privacy-scan: allow` (use sparingly, and say
why in the commit message). Exit 1 on any finding.
"""
import argparse, os, re, subprocess, sys

ALLOWED_EMAILS = re.compile(
    r"@(users\.noreply\.github\.com|noreply\.github\.com|anthropic\.com|example\.(com|org|net))$", re.I)
PATTERNS = [
    ("email address", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("home-directory path", re.compile(r"\b[A-Za-z]:[\\/]+Users[\\/]+(?!<|\{|\$|%|USER|Public\b)[^\\/\s\"'`]+", re.I)),
    ("home-directory path", re.compile(r"(?<![\w.])/(?:home|Users)/(?!<|\{|\$|user\b|you\b|me\b)[A-Za-z0-9._-]+")),
    ("mapped network drive", re.compile(r"(?<![\w$%])[D-Z]:[\\/](?![\\/])[^\s\"'`]{2,}")),
    ("phone number", re.compile(r"(?<![\w.])(?:\+?1[ .-]?)?\(?\d{3}\)?[ .-]\d{3}[ .-]\d{4}(?![\w.])")),
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("token", re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}|\bsk-[A-Za-z0-9-]{20,}|\bAKIA[0-9A-Z]{16}\b|\bxox[abpr]-[A-Za-z0-9-]{10,}")),
]
ALLOW_MARK = "privacy-scan: allow"
SKIP_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".pdf", ".zip")


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=True).stdout


def private_terms():
    paths = [os.path.join(git("rev-parse", "--git-common-dir").strip(), "info", "private-terms"),
             os.path.expanduser("~/.config/privacy-scan/terms.txt")]
    terms = []
    for p in paths:
        if os.path.isfile(p):
            for line in open(p, encoding="utf-8-sig"):
                t = line.strip()
                if t and not t.startswith("#"):
                    terms.append(t)
    return [re.compile(re.escape(t), re.I) for t in terms]


def check_line(text, terms):
    if ALLOW_MARK in text:
        return []
    hits = []
    for label, rx in PATTERNS:
        if label in hits:
            continue
        for m in rx.finditer(text):
            if label == "email address" and ALLOWED_EMAILS.search(m.group(0)):
                continue
            hits.append(label)
            break
    if any(rx.search(text) for rx in terms):
        hits.append("private term")  # never echo which one: the output may be pasted somewhere
    return hits


def staged_lines():
    diff = git("diff", "--cached", "--no-color", "--unified=0", "--diff-filter=ACMR")
    path, num = None, 0
    for line in diff.splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else None
        elif line.startswith("@@"):
            num = int(re.search(r"\+(\d+)", line).group(1))
        elif line.startswith("+") and path:
            yield path, num, line[1:]
            num += 1
    for path in git("diff", "--cached", "--name-only", "--diff-filter=ACR").splitlines():
        yield path, 0, path  # file names are content too


def tracked_lines(rev):
    for path in git("ls-tree", "-r", "--name-only", rev).splitlines():
        yield path, 0, path
        if path.lower().endswith(SKIP_SUFFIXES):
            continue
        try:
            text = git("show", f"{rev}:{path}")
        except subprocess.CalledProcessError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            yield path, i, line


def check_authors(rev_range):
    bad = []
    for line in git("log", "--format=%h %ae %ce", rev_range).splitlines():
        sha, *emails = line.split()
        for e in emails:
            if not ALLOWED_EMAILS.search(e):
                bad.append((sha, "commit email is not a noreply address"))
                break
    return bad


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--staged", action="store_true")
    g.add_argument("--all", nargs="?", const="HEAD", metavar="REV")
    g.add_argument("--authors", metavar="RANGE")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    findings = []
    if a.authors:
        findings = [(sha, 0, why) for sha, why in check_authors(a.authors)]
    else:
        terms = private_terms()
        for path, num, text in (staged_lines() if a.staged else tracked_lines(a.all)):
            if path.replace("\\", "/") == "scripts/dev/privacy_scan.py":
                continue  # this file holds the patterns themselves
            for label in check_line(text, terms):
                findings.append((path, num, label))
    for where, num, label in findings:
        print(f"privacy-scan: {where}{':' + str(num) if num else ''}: {label}")
    if findings:
        print(f"privacy-scan: {len(findings)} finding(s). Remove them, or mark a line that is "
              f"genuinely safe with '{ALLOW_MARK}'. Do not bypass with --no-verify.")
        sys.exit(1)


if __name__ == "__main__":
    main()
