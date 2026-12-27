"""Check every quote in a hub's written layer against its original. Read-only.

  quotes.py ROOT [--page PATH ...]      (prints JSON; exit 1 if any quote is wrong)

A quote is a `>` block or text between double quotation marks. Its source is the raw
file cited nearest to it: in its attribution or sentence, else its paragraph, else the
page. Whitespace, Markdown emphasis and the style of quotation marks and dashes are
layout; any other difference is a change. `...` may stand for omitted text and
`[...]` for omitted or added text.

Each mismatch names its problem and the original:
  altered         the words differ from the cited file
  wrong-file      the words are real, but in another raw file
  wrong-speaker   the source labels someone else
  wrong-date      the source dates it differently
  not-found       nothing like it is in the cited file or elsewhere
  missing-source  the cited file does not exist

`unverified` lists what the check cannot settle: no source cited, a source with no
readable text, or a speaker or date the source does not record. Marked quotes under
three words with no source in the same sentence are only counted (`shortSkipped`).
"""
import argparse, collections, difflib, html, json, os, re, sys
from urllib.parse import unquote

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves this folder off the path
import hub  # noqa: E402

TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".html", ".htm",
            ".xml", ".eml", ".vtt", ".srt", ".log", ".yaml", ".yml", ".rst", ".org", ".ics", ".mbox", ""}
WORD = re.compile(r"\w+(?:['-]\w+)*|[^\w\s]")
MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATE = re.compile(
    r"(?<!\d)(?P<iy>\d{4})-(?P<im>\d\d)(?:-(?P<id>\d\d))?(?!\d)"
    r"|(?<!\w)(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s+" + MON.replace("(jan", "(?P<m1>jan") + r"(?:,?\s+(?P<y1>\d{4}))?(?!\w)"
    r"|(?<!\w)" + MON.replace("(jan", "(?P<m2>jan") + r"\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?(?!\d)(?:,?\s+(?P<y2>\d{4}))?"
    r"|(?<!\w)" + MON.replace("(jan", "(?P<m3>jan") + r"\s+(?P<y3>\d{4})(?!\d)", re.I)


def plain(s):
    """Undo typography only: curly marks, dash styles, invisible characters."""
    s = re.sub("[\u2018\u2019\u201b\u2032]", "'", s)
    s = re.sub("[\u201c\u201d\u201f\u2033]", '"', s)
    s = re.sub("[\u2010-\u2015\u2212]", "-", s)
    return re.sub("[\u200b-\u200d\ufeff\u00ad]", "", s).replace("\u2026", "...")


def words(s):
    return WORD.findall(plain(re.sub(r"\*+|(?<!\w)_+|_+(?!\w)|`", "", s)))


def dates_in(text):
    """Every date in text as (year, month, day), None where the text leaves a part out."""
    out = []
    for m in DATE.finditer(text):
        g = m.groupdict()
        if g["iy"]:
            d = (int(g["iy"]), int(g["im"]), int(g["id"]) if g["id"] else None)
        else:
            mon = g["m1"] or g["m2"] or g["m3"]
            day, year = g["d1"] or g["d2"], g["y1"] or g["y2"] or g["y3"]
            d = (int(year) if year else None, MONTHS[mon[:3].lower()], int(day) if day else None)
        if 1 <= d[1] <= 12 and (d[2] is None or 1 <= d[2] <= 31):
            out.append(d)
    return out


def same_date(a, b):
    return all(x is None or y is None or x == y for x, y in zip(a, b))


def show_date(d):
    return "-".join(f"{x:02d}" if x is not None else "??" for x in d)


# ---------- sources ----------

STAMP = r"(?:[\[(]?[\d:/.,T Z+-]{4,30}(?:[AP]M)?[\])]?\s*[-|]?\s*)?"
LABEL = re.compile(r"^\s*(?:[-*]\s+)?" + STAMP +
                   r"(?:\*\*|__)?([^\W\d_][\w.'&-]*(?: [\w.'&()-]+){0,3})(?:\*\*|__)?"
                   r"\s*(?:[\[(][^\])]{0,30}[\])])?:(?:\*\*|__)?(?=\s|$)")
CUE = re.compile(r"^\s*([A-Z][A-Z.' -]{1,30}[A-Z])[.:]?\s*$")
VTT = re.compile(r"^<v ([^>]+)>")
HEADER = {"date", "sent", "subject", "to", "cc", "bcc", "from", "note", "notes", "source", "title", "http", "https",
          "time", "location", "re", "ps", "summary", "agenda", "todo", "action", "actions", "url", "file", "author"}


def person(s):
    return {w for w in re.findall(r"\w+", plain(s).lower()) if len(w) > 1 or not w.isascii()}


def json_segments(value, speaker=None, date=None):
    """(text, speaker, date) for each string in a parsed JSON value, with inherited context."""
    if isinstance(value, dict):
        for k in ("speaker", "role", "sender", "author", "from", "user", "name"):
            if isinstance(value.get(k), str) and value[k].strip():
                speaker = value[k]
                break
        for k in ("timestamp", "date", "created_at", "createdAt", "ts", "time", "sent_at"):
            if isinstance(value.get(k), str) and dates_in(value[k].replace("T", " ")):
                date = dates_in(value[k].replace("T", " "))[0]
                break
        for v in value.values():
            yield from json_segments(v, speaker, date)
    elif isinstance(value, list):
        for v in value:
            yield from json_segments(v, speaker, date)
    elif isinstance(value, str) and value.strip():
        yield value, speaker, date


class Source:
    """One raw file as a word list, with the line, labelled speaker and date of each word."""

    def __init__(self, rel, path):
        self.rel, self.words, self.meta, self.speakers = rel, [], [], set()
        text = hub.read_text(path, encoding="utf-8-sig", errors="replace")
        ext = os.path.splitext(path)[1].lower()
        if not (ext in (".json", ".jsonl", ".ndjson") and self._json(text, ext)):
            if ext in (".html", ".htm", ".xml"):
                text = re.sub(r"(?is)<(script|style)\b.*?</\1>", lambda m: "\n" * m[0].count("\n"), text)
                text = html.unescape(re.sub(r"<[^>]+>", lambda m: "\n" * m[0].count("\n"), text))
            self._lines(text)
        named = dates_in(re.sub(r"_", " ", rel))
        self.file_date = named[-1] if named else None
        self.at = collections.defaultdict(list)
        for i, w in enumerate(self.words):
            self.at[w].append(i)

    def _add(self, text, line, speaker, date):
        ws = words(text)
        self.words += ws
        self.meta += [(line, speaker, date)] * len(ws)
        if speaker:
            self.speakers.add(speaker)

    def _json(self, text, ext):
        try:
            rows = ([(1, json.loads(text))] if ext == ".json" else
                    [(i, json.loads(s)) for i, s in enumerate(text.split("\n"), 1) if s.strip()])
        except ValueError:
            return False
        for line, value in rows:
            for s, who, when in json_segments(value):
                self._add(s, line, who, when)
        return True

    def _lines(self, text):
        lines = text.split("\n")
        labels = []
        for s in lines:
            m = VTT.match(s) or LABEL.match(s) or CUE.match(s)
            name = m[1].strip() if m else None
            labels.append(None if name is None or name.lower().split()[0] in HEADER else name)
        # A lone "Word:" in prose is not a speaker; a transcript has turns.
        turns = sum(x is not None for x in labels)
        who = when = None
        for i, s in enumerate(lines):
            found = dates_in(s)
            header = re.match(r"^\s*(?:#+\s|[\[(*]*\d|\*\*|(?:date|sent)\s*:)", s, re.I)
            dated = len(found) and (header or DATE.match(s.strip()))
            if dated:
                when = found[0]
            sender = re.match(r"^\s*(?:\*\*)?from:(?:\*\*)?\s*([^<\n]+)", s, re.I)
            if sender and sender[1].strip():
                who = sender[1].strip().strip('"')
            elif labels[i] and turns > 1:
                who = labels[i]
            elif re.match(r"^#+\s", s):
                who = None
            self._add(s, i + 1, who, when)

    def find(self, q):
        """Start positions of the exact word run q."""
        if not q:
            return []
        rare = min(range(len(q)), key=lambda i: len(self.at.get(q[i], ())))
        return [p - rare for p in self.at.get(q[rare], ())
                if p >= rare and self.words[p - rare:p - rare + len(q)] == q]

    def find_pieces(self, pieces):
        """Starts of the first piece where every later piece follows in order, close by."""
        out = []
        for start in self.find(pieces[0]):
            end = start + len(pieces[0])
            for piece in pieces[1:]:
                nxt = [p for p in self.find(piece) if end <= p <= end + 400]
                if not nxt:
                    break
                end = nxt[0] + len(piece)
            else:
                out.append(start)
        return out

    def nearest(self, q):
        """(similarity, start, end) of the passage most like q."""
        votes = collections.Counter()
        for i, w in enumerate(q):
            hits = self.at.get(w, ())
            if len(hits) <= 2000:
                for p in hits:
                    votes[p - i] += 1
        best = (0.0, 0, 0)
        for off, _ in votes.most_common(8):
            lo, hi = max(0, off - 3), min(len(self.words), off + len(q) + 3)
            sm = difflib.SequenceMatcher(None, q, self.words[lo:hi], autojunk=False)
            blocks = [b for b in sm.get_matching_blocks() if b.size]
            if not blocks:
                continue
            start = lo + max(0, blocks[0].b - blocks[0].a)
            tail = len(q) - blocks[-1].a - blocks[-1].size
            end = min(len(self.words), lo + blocks[-1].b + blocks[-1].size + tail)
            score = 2 * sum(b.size for b in blocks) / (len(q) + end - start)
            best = max(best, (score, start, end))
        return best

    def text(self, start, end):
        s = " ".join(self.words[start:end])
        s = re.sub(r"\s+([,.;:!?)\]])", r"\1", s)
        return re.sub(r"([(\[])\s+", r"\1", s)

    def where(self, pos):
        return f"{self.rel}:{self.meta[pos][0]}"


class Library:
    """The hub's originals, read once each. A binary original is read through its extraction."""

    def __init__(self, root, info):
        self.root, self.cache = root, {}
        rel = lambda p: os.path.relpath(p, root).replace("\\", "/")
        self.raw = [rel(p) for p in hub.walk_files(os.path.join(root, info["layers"]["raw"]))]
        self.extracted = collections.defaultdict(list)
        for p in hub.walk_files(os.path.join(root, info["layers"]["extractions"])):
            self.extracted[os.path.splitext(os.path.basename(p))[0].lower()].append(rel(p))
        self.known = {p.lower(): p for p in self.raw}
        self.known.update({p.lower(): p for ps in self.extracted.values() for p in ps})

    def sources(self, rel):
        """Readable sources for a cited path; [] if it has no text."""
        if rel not in self.cache:
            if os.path.splitext(rel)[1].lower() in TEXT_EXT:
                paths = [rel]
            else:
                base = os.path.basename(rel).lower()
                paths = self.extracted.get(os.path.splitext(base)[0], []) + self.extracted.get(base, [])
            self.cache[rel] = [Source(p, os.path.join(self.root, *p.split("/"))) for p in paths
                               if os.path.splitext(p)[1].lower() in TEXT_EXT]
        return self.cache[rel]

    def cited(self, text, page_dir):
        """Raw or extraction paths named in text. Returns (known paths, named but missing)."""
        found, missing = [], []
        tops = {p.split("/")[0] for p in self.raw} or {"raw"}
        names = [a or b for a, b in re.findall(r"\]\(<([^>]+)>\)|\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text)]
        names += re.findall(r"`([^`\n]+)`", text)
        bare = re.sub(r"`[^`\n]+`|\]\([^)]*\)", " ", text)
        names += re.findall(r"(?<![\w/])((?:" + "|".join(map(re.escape, tops)) + r")/[^\s)\]>,;\"]+)", bare)
        for name in names:
            name = re.sub(r"(#.*|:\d+(?:-\d+)?)$", "", unquote(name.strip())).rstrip(".")
            tries = [name, os.path.normpath(os.path.join(page_dir, name)).replace("\\", "/")]
            hit = next((self.known[t.lower()] for t in tries if t.lower() in self.known), None)
            if hit:
                found.append(hit)
            elif any(t.split("/")[0] in tops and os.path.splitext(t)[1] for t in tries):
                missing.append(name)
        return list(dict.fromkeys(found)), missing


# ---------- pages ----------

INLINE = re.compile(r'(?<![\w"])"(?=\S)([^"]*(?:(?<=\w)"(?=\w)[^"]*)*)"(?!\w)')
CREDIT = re.compile(r"^\s*(?:-{1,2}|\u2014|\u2013)\s*(?=\S)")
STOP = re.compile(r"(?<=[.!?])[\")*_]*\s+(?=[\"(*_\[]*[A-Z])")


def blocks(text):
    """(first line number, lines) for each paragraph, outside frontmatter and code fences."""
    lines, cur, start, fence = text.split("\n"), [], 0, None
    skip = 0
    if lines and lines[0].strip() == "---":
        skip = next((i + 1 for i, s in enumerate(lines[1:], 1) if s.strip() == "---"), 0)
    for i, s in enumerate(lines + [""], 1):
        mark = re.match(r"^\s*(?:>\s*)?(```|~~~)", s)
        if i <= skip or fence or mark:
            if mark:
                fence = None if fence == mark[1] else fence or mark[1]
            s = ""
        quoted = s.lstrip().startswith(">")
        item = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+|^#+\s|^\s*\|", s)
        if cur and (not s.strip() or quoted != cur[0].lstrip().startswith(">") or item):
            yield start, cur
            cur = []
        if s.strip():
            if not cur:
                start = i
            cur.append(s)


def quotes_on(text):
    """Each quote on a page: text, line, near context (attribution or sentence), paragraph."""
    paras = list(blocks(text))
    for n, (start, lines) in enumerate(paras):
        if lines[0].lstrip().startswith(">"):
            body = [re.sub(r"^\s*(?:>\s?)+", "", s) for s in lines]
            if re.match(r"\s*\[!\w+\]", body[0]):
                continue
            cut = next((i for i, s in enumerate(body) if i and CREDIT.match(s)), len(body))
            near = " ".join(body[cut:])
            if n + 1 < len(paras) and not near and re.match(r"\s*(?:-{2}|\u2014|\u2013|\()", paras[n + 1][1][0]):
                near = " ".join(paras[n + 1][1])
            quote = " ".join(s.strip() for s in body[:cut]).strip()
            tail = re.search(r"\s\(([^()]*(?:raw/|\]\()[^()]*(?:\([^()]*\))?[^()]*)\)\s*$", quote)
            if tail and not near:
                quote, near = quote[:tail.start()], tail[1]
            quote = re.sub(r'^\s*["\u201c](.*)["\u201d]\s*$', r"\1", quote, flags=re.S)
            before = " ".join(paras[n - 1][1]) if n and paras[n - 1][1][-1].rstrip().endswith(":") else ""
            yield {"text": quote, "line": start, "near": near, "lead": STOP.split(before)[-1] if before else "",
                   "para": near + " " + before, "block": True}
            continue
        if n and paras[n - 1][1][0].lstrip().startswith(">") and re.match(r"\s*(?:-{2}|\u2014|\u2013)", lines[0]):
            continue  # the attribution of the block above
        para = re.sub("[\u201c\u201d]", '"', "\n".join(lines))
        spans = [m for m in INLINE.finditer(para)]
        masked = para
        for m in spans:  # so a full stop, a name or a date inside a quote is not read as the page's own
            masked = masked[:m.start(1)] + "\x00" * (m.end(1) - m.start(1)) + masked[m.end(1):]
        for m in spans:
            stops = [0] + [s.end() for s in STOP.finditer(masked)] + [len(masked)]
            lo = max(s for s in stops if s <= m.start())
            hi = min(s for s in stops if s >= m.end())
            nxt = masked[hi:hi + 1]
            if nxt == "(":  # "Quote." (source) - the citation follows the full stop
                hi = min([s for s in stops if s > hi] or [len(masked)])
            others = [s for s in spans if s is not m]
            lo = max([lo] + [s.end() for s in others if lo <= s.end() <= m.start() and "(" in masked[s.end():m.start()]])
            hi = min([hi] + [s.start() for s in others if m.end() <= s.start() <= hi and ")" in masked[m.end():s.start()]])
            sentence = masked[lo:hi].replace("\x00", "")
            yield {"text": m[1], "line": start + para[:m.start()].count("\n"), "near": sentence, "lead": "",
                   "para": masked.replace("\x00", ""), "block": False}


def credited_name(near):
    """The name an attribution gives, e.g. 'Avery' in '-- Avery, 2024-03-04, `raw/x`'."""
    s = CREDIT.sub("", near.strip())
    s = re.sub(r"\[[^\]]*\]\([^)]*\)|`[^`]*`|\b\w+/\S+", " ", s)
    s = DATE.sub(" ", s)
    first = re.split(r"[,;(|\u00b7]|\s-\s", s.strip(" ,;()"))[0].strip(" .:*_")
    return first if re.match(r"^[^\W\d_][\w.'-]*(?: [\w.'-]+){0,3}$", first) else None


def claimed_speaker(q, source):
    """(name the page gives, is it one of the source's labels). (None, False) if it names nobody."""
    m = re.search(r"\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*[.,;]?\s*$", q["near"])
    credit = q["near"] if q["block"] else (m[1] if m else "")
    prose = q["lead"] if q["block"] else q["near"]
    name = credited_name(credit) if credit else None
    if name:
        known = [s for s in source.speakers if person(s) & person(name)]
        if known or q["block"]:
            return name, bool(known)
    bare = re.sub(r"\[[^\]]*\]\([^)]*\)|`[^`]*`|\b\w+/\S+", " ", prose)
    text = person(bare)
    named = [s for s in source.speakers if person(s) and
             (person(s) <= text or any(w.capitalize() in bare for w in person(s) if len(w) > 2))]
    return (" / ".join(sorted(named)), True) if named else (None, False)


def pieces_of(text):
    parts = [words(p) for p in re.split(r"\[[^\]]*\]|\.\.\.|\u2026", text)]
    return [p for p in parts if any(re.match(r"\w", w) for w in p)]


def locate_quote(pieces, source):
    """Positions of the quote, letting a comma or full stop sit inside the closing mark."""
    hits = source.find_pieces(pieces)
    if not hits and pieces[-1][-1] in ",." and len(pieces[-1]) > 1:
        hits = source.find_pieces(pieces[:-1] + [pieces[-1][:-1]])
    return hits


def check_quote(q, lib, page_dir, page_text):
    """('verified' | 'mismatch' | 'unverified', details)."""
    pieces = pieces_of(q["text"])
    flat = [w for p in pieces for w in p]
    near, gone = lib.cited(q["near"], page_dir)
    cited = near
    if not cited and not gone:
        cited, gone = lib.cited(q["para"], page_dir)
    direct = bool(cited or gone)
    if not direct:
        cited, _ = lib.cited(page_text, page_dir)
    if gone and not cited:
        return "mismatch", {"problem": "missing-source", "cited": gone}
    sources = [s for c in cited for s in lib.sources(c)]
    found = [(s, h) for s in sources for h in locate_quote(pieces, s)]
    if not found:
        unread = [c for c in cited if not lib.sources(c)]
        if cited and not sources:
            return "unverified", {"why": "no-text", "cited": cited}
        elsewhere = [(s, h) for r in lib.raw if r not in cited for s in lib.sources(r)
                     for h in locate_quote(pieces, s)] if len(flat) > 3 else []
        if elsewhere and direct:
            s, h = elsewhere[0]
            return "mismatch", {"problem": "wrong-file", "cited": cited, "foundIn": s.where(h)}
        if elsewhere:
            found = elsewhere
        else:
            pool = sources or [s for r in lib.raw for s in lib.sources(r)]
            best = max(((s.nearest(flat), s) for s in pool), key=lambda x: x[0][0], default=None)
            if best and best[0][0] >= 0.6:
                (_, a, b), s = best
                return "mismatch", {"problem": "altered", "cited": cited, "original": s.text(a, b), "foundIn": s.where(a)}
            if unread:
                return "unverified", {"why": "no-text", "cited": unread}
            if not direct:
                return "unverified", {"why": "uncited"}
            return "mismatch", {"problem": "not-found", "cited": cited}

    # The words are real. Accept any one occurrence whose speaker and date both agree.
    claims = dates_in(re.sub(r"\]\([^)]*\)|`[^`]*`|\b\w+/\S+", " ", q["near"] + " " + q["lead"]))
    verdicts = []
    for s, h in found:
        _, who, when = s.meta[h]
        when = when or s.file_date
        name, known = claimed_speaker(q, s)
        doubts = []
        if name:
            if who and not person(who) & person(name):
                verdicts.append((2, "mismatch", {"problem": "wrong-speaker", "claimed": name, "original": who,
                                                 "foundIn": s.where(h)}))
                continue
            if not who:
                doubts.append("speaker-not-labelled")
        if claims:
            if when and not any(same_date(c, when) for c in claims):
                verdicts.append((2, "mismatch", {"problem": "wrong-date", "claimed": show_date(claims[0]),
                                                 "original": show_date(when), "foundIn": s.where(h)}))
                continue
            if not when:
                doubts.append("date-not-recorded")
        if doubts:
            verdicts.append((1, "unverified", {"why": ", ".join(doubts), "foundIn": s.where(h)}))
        else:
            return "verified", {}
    _, kind, details = min(verdicts, key=lambda v: v[0])
    return kind, details


def check(root, only=None):
    info = hub.resolve(root)
    lib = Library(root, info)
    wdir = os.path.join(root, info["layers"]["written"])
    changelog = os.path.normpath(os.path.join(root, info["spine"]["changelog"]))
    pages = [os.path.normpath(p) for p in hub.walk_files(wdir) if p.endswith(".md")]
    if only:
        pages = [os.path.normpath(os.path.join(root, p)) for p in only]
    out = {"ok": True, "pages": 0, "quotes": 0, "verified": 0, "shortSkipped": 0, "mismatches": [], "unverified": []}
    for page in pages:
        if page == changelog:
            continue  # history: it keeps removed text on purpose
        out["pages"] += 1
        text = plain_newlines(hub.read_text(page, encoding="utf-8-sig", errors="replace"))
        rel = os.path.relpath(page, root).replace("\\", "/")
        page_dir = os.path.dirname(rel)
        for q in quotes_on(text):
            count = sum(len([w for w in p if re.match(r"\w", w)]) for p in pieces_of(q["text"]))
            if not count or (count < 3 and not any(lib.cited(q["near"], page_dir))):
                out["shortSkipped"] += bool(count)
                continue
            out["quotes"] += 1
            kind, details = check_quote(q, lib, page_dir, text)
            if kind == "verified":
                out["verified"] += 1
            else:
                item = {"page": rel, "line": q["line"], "quote": re.sub(r"\s+", " ", q["text"]), **details}
                out["mismatches" if kind == "mismatch" else "unverified"].append(item)
    out["ok"] = not out["mismatches"]
    return out


def plain_newlines(s):
    return s.replace("\r\n", "\n").replace("\r", "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("--page", action="append", help="check only this page (path from the hub root); repeatable")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    out = check(os.path.abspath(a.root), a.page)
    print(json.dumps(out, indent=1, ensure_ascii=False))
    sys.exit(0 if out["ok"] else 1)


if __name__ == "__main__":
    main()
