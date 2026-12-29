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

BINARY_EXT = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".pages", ".epub", ".zip", ".gz"}
MARKUP_EXT = {".html", ".htm", ".xhtml", ".xml"}
WORD = re.compile(r"\w+(?:['-]\w+)*|[^\w\s\"']")  # quotation marks are style: “..”, '..' and ".." all pass
MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATE = re.compile(
    r"(?<!\d)(?P<iy>\d{4})-(?P<im>\d\d)(?:-(?P<id>\d\d))?(?!\d)"
    r"|(?<!\w)(?P<d1>\d{1,2})(?:st|nd|rd|th|\.)?\s+" + MON.replace("(jan", "(?P<m1>jan") + r"(?:,?\s+(?P<y1>\d{4}))?(?!\w)"
    r"|(?<!\w)" + MON.replace("(jan", "(?P<m2>jan") + r"\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?(?!\d)(?:,?\s+(?P<y2>\d{4}))?"
    r"|(?<!\w)" + MON.replace("(jan", "(?P<m3>jan") + r"\s+(?P<y3>\d{4})(?!\d)", re.I)


def plain(s):
    """Undo typography only: curly marks, dash styles, invisible characters."""
    s = re.sub("[\u2018\u2019\u201b\u2032]", "'", s)
    s = re.sub("[\u201c\u201d\u201f\u2033]", '"', s)
    s = re.sub("(?<=\\d)\u2013(?=\\d)|[\u2010\u2011\u2212]", "-", s)
    s = re.sub("\\s*(?:-{2,}|[\u2012-\u2015])[\u2012-\u2015-]*\\s*", " - ", s)
    s = re.sub(r"\.\s?\.\s?\.", "...", s)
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
CUE = re.compile(r"^\s*(?:\*\*|__|_)?([A-Z][\w.' -]{1,30}?)[.:]?(?:\*\*|__|_)?[.:]?\s*$")  # a name alone on its line
SCRIPT = re.compile(r"^\s*_?((?:(?:Mrs?|Dr|Miss|Sir|Lady|Lord)\.? )?[A-Z][\w']+(?: [A-Z][\w']+)?)_?(?:\s*[\[(][^\])]*[\])]?)?\.(?:_)?(?=\s|--|$)")  # Nora (rising). ...
CAPS = re.compile(r"^\s*((?:(?:Mr|Mrs|Dr|Miss|Sir|MR|MRS|DR)\.? )?[A-Z][A-Z'-]+(?: [A-Z][A-Z'-]+){0,3})\s*(?=[\[(.,:]|--)")  # HOLT [rising] ...
NICK = re.compile(r"^\s*" + STAMP + r"<(?:v )?[@+]?([^>\s][^>]{0,40})>")
HEADER = {"date", "sent", "subject", "to", "cc", "bcc", "from", "note", "notes", "source", "title", "http", "https",
          "time", "location", "re", "ps", "version", "released", "chapter", "act", "scene", "enter", "exit", "exeunt", "part", "summary", "agenda", "todo", "action", "actions", "url", "file", "author"}


TITLES = {"mr", "mrs", "ms", "miss", "dr", "the", "of", "von", "van", "de", "sir", "president", "minister", "senator", "governor", "secretary",
          "professor", "general", "captain", "judge", "chair", "first", "second", "third", "lady", "lord", "king", "queen", "and"}


def person(s):
    return {w for w in re.findall(r"[^\W_]+", re.sub(r"'s\b", "", plain(s).lower())) if len(w) > 1 or not w.isascii()}


def same_person(a, b, aliases=()):
    """True if two names can be one person: a shared name, the initials, or a pair the source gives."""
    pa, pb = person(a), person(b)
    if pa & pb and (pa & pb - TITLES or pa == pb):
        # A shared surname is not enough when each also has a name the other lacks (Tess / Ned Harlow).
        return not (pa - pb - TITLES and pb - pa - TITLES)
    for x, y in ((a, b), (b, a)):
        caps = "".join(w[0] for w in re.findall(r"[^\W\d_][\w'-]*", x)).lower()
        if len(caps) > 1 and re.sub(r"\W", "", y).lower() == caps:
            return True
    return any((same_person(a, n) and i.lower() == b.lower()) or (same_person(b, n) and i.lower() == a.lower())
               for n, i in aliases)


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


SHORT = 8  # a dated line with at most this many other words is a heading or letterhead, not prose
PAIR = re.compile(r"(?=\b([^\W\d_][\w.'-]+(?: [\w.'-]+){1,3}?)\s*(?:\(|\|\s*)([A-Z]{2,4})\s*[)|])")  # Rob Park (RPK)


def in_title(name, title):
    """Is one of the person's names in a file name, whole or as the end of a run-together word (GWBush)?"""
    return any(w == t or (len(w) > 3 and t.endswith(w)) for w in person(name) - TITLES for t in person(title))


class Source:
    """One raw file as a word list, with the line, labelled speaker and date of each word."""

    def __init__(self, rel, path):
        self.rel, self.words, self.meta, self.speakers = rel, [], [], set()
        self.author, self.head = None, ""
        self.dated = []  # (word position, date) of each date line, in order
        text = hub.read_text(path, encoding="utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\u00a0", " ")
        ext = os.path.splitext(path)[1].lower()
        self.aliases = set(PAIR.findall(text)) if ext not in (".json", ".jsonl", ".ndjson") else set()
        if not (ext in (".json", ".jsonl", ".ndjson") and self._json(text, ext)):
            if ext in MARKUP_EXT:
                text = re.sub(r"(?is)<(script|style)\b.*?</\1>", lambda m: "\n" * m[0].count("\n"), text)
                text = re.sub(r"(?i)</?(?:p|div|td|th|tr|li|br|h\d|blockquote|section|dt|dd)\b[^>]*>",
                              lambda m: "\x1e" + "\n" * m[0].count("\n"), text)
                text = html.unescape(re.sub(r"<[^>]+>", lambda m: "\n" * m[0].count("\n"), text))
            self._lines([(i, part) for i, s in enumerate(text.split("\n"), 1) for part in s.split("\x1e")])
        named = dates_in(rel.replace("_", " "))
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

    @staticmethod
    def _labels(lines):
        """The speaker label on each line, or None. A label style counts only if the file uses it throughout."""
        styles = {"nick": [None] * len(lines), "label": [None] * len(lines), "cue": [None] * len(lines),
                  "caps": [None] * len(lines), "script": [None] * len(lines)}
        filled = max(1, sum(bool(s.strip()) for _, s in lines))
        for i, (_, s) in enumerate(lines):
            if not s.strip() or re.match(r"\s*#", s):
                continue
            after_gap = i == 0 or not lines[i - 1][1].strip()
            for style, m in (("nick", NICK.match(s)), ("label", LABEL.match(s)), ("cue", CUE.match(s)),
                             ("caps", CAPS.match(s) if after_gap else None),
                             ("script", SCRIPT.match(s) if after_gap else None)):
                if m and m[1].lower().split()[0].strip(".") not in HEADER and not re.search(r"-type$|-id$", m[1].lower()):
                    if style == "label" and not s[m.end():].strip():
                        style = "cue"  # a name and colon with nothing after it
                    name = m[1].strip(" .:_*")
                    if not person(name) - TITLES and style in ("caps", "script"):
                        continue
                    if style != "nick" and not all(w[0].isupper() or w in ("of", "the", "van", "von", "de", "and")
                                                   for w in re.findall(r"[^\W\d_][\w'-]*", name)):
                        continue  # prose that happens to hold a colon
                    styles[style][i] = name
                    break
        for style, found in styles.items():
            tally = collections.Counter(x for x in found if x)
            total = sum(tally.values())
            if style in ("cue", "caps", "script"):  # these look like prose, so ask for names that recur, often
                found[:] = [x if x and tally[x] > 1 else None for x in found]
                total = sum(x is not None for x in found)
                if total < 4 or total < 0.04 * filled:
                    found[:] = [None] * len(found)
            elif total < 2 or total < 0.04 * filled or (style == "label" and max(tally.values()) < 2 and total < 0.3 * filled):
                found[:] = [None] * len(found)
        return [next((styles[k][i] for k in styles if styles[k][i]), None) for i in range(len(lines))]

    def _lines(self, lines):
        labels = self._labels(lines)
        full = [s.strip() for _, s in lines if s.strip()]
        self.head = " ".join([s[:200] for s in full[:3]] + [s[:200] for s in full[3:30] if re.match(r"(?i)(by|from|author|title)\b", s)])
        stated = next((m for s in full[:60] for m in [re.match(r"(?i)author:\s*(\S.{1,60})$", s)] if m), None)
        self.author = stated[1].strip() if stated else None
        who = when = None
        seen, prev = 0, ""
        for (n, s), label in zip(lines, labels):
            seen += bool(s.strip())
            found = dates_in(s) if re.search(r"\d", s) else []
            if found:
                rest = len(re.findall(r"[^\W\d_]+", DATE.sub(" ", s)))
                heading = re.match(r"^\s*(?:#+\s|\*\*|(?:date|sent|released)\b)", s, re.I)
                stamp = re.match(r"^\s*[\[(]", s) or label
                lead = DATE.match(s.strip(" [(*"))
                alone = rest <= SHORT and (not prev.strip() or len(prev.strip()) < 50) and any(d[0] for d in found)
                if (heading and rest <= 2 * SHORT) or (stamp and lead) or alone or (seen <= 3 and found[0][0]):
                    when = found[0]
                    self.dated.append((len(self.words), when, bool(alone and not heading and not stamp)))
            sender = re.match(r"^\s*(?:\*\*)?from:(?:\*\*)?\s*([^<\n]+)", s, re.I)
            if sender and sender[1].strip():
                who = sender[1].strip().strip('"')
            elif label:
                who = label
            elif re.match(r"^#+\s", s):
                who = None
            self._add(s, n, who, when)
            prev = s

    def next_date(self, pos):
        """The date line after this place, if it is a bare one: a letter may carry its date at the foot."""
        return next((d if bare else None for p, d, bare in self.dated if p > pos), None)

    def names_itself(self, name):
        """Does the file's name or title carry this person's name? Letters and speeches often label nobody else."""
        title = re.sub(r"[^\W\d_]*\d[\w]*", " ", os.path.splitext(os.path.basename(self.rel))[0].replace("_", " ").replace("-", " "))
        return in_title(name, title) or same_person(name, title) or \
            any(same_person(name, m) for m in re.findall(r"[A-Z][\w']+(?: [A-Z][\w']+)+", self.head)) or \
            any(w.capitalize() in re.findall(r"[^\W\d_]+", self.head) for w in person(name) - TITLES)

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
        bases = collections.Counter(os.path.basename(p).lower() for p in self.raw)
        self.by_name = {os.path.basename(p).lower(): p for p in self.raw if bases[os.path.basename(p).lower()] == 1}
        self._cast, self._known = None, {}

    def cast(self, name):
        if name not in self._known:
            self._known[name] = self._in_cast(name)
        return self._known[name]

    def _in_cast(self, name):
        """Is this somebody the originals label as a speaker, or name a file after?"""
        if self._cast is None:
            readable = [s for r in self.raw for s in self.sources(r)]
            self._cast = ({x for s in readable for x in s.speakers}, {a for s in readable for a in s.aliases}, readable)
        speakers, aliases, readable = self._cast
        return (any(same_person(name, x) for x in speakers) or
                any(same_person(name, n) or i.lower() == name.lower() for n, i in aliases) or
                any(in_title(name, os.path.splitext(os.path.basename(s.rel))[0].replace("_", " ")) for s in readable) or
                any(s.author and same_person(name, s.author) for s in readable))

    def readable(self, rel):
        if os.path.splitext(rel)[1].lower() in BINARY_EXT:
            return False
        with open(os.path.join(self.root, *rel.split("/")), "rb") as fh:
            return b"\0" not in fh.read(4096)

    @property
    def aliases(self):
        self.cast("")
        return self._cast[1]

    def sources(self, rel):
        """Readable sources for a cited path; [] if it has no text."""
        if rel not in self.cache:
            if self.readable(rel):
                paths = [rel]
            else:
                base = os.path.basename(rel).lower()
                paths = self.extracted.get(os.path.splitext(base)[0], []) + self.extracted.get(base, [])
            self.cache[rel] = [Source(p, os.path.join(self.root, *p.split("/"))) for p in paths
                               if self.readable(p)]
        return self.cache[rel]

    def cited(self, text, page_dir):
        """Raw or extraction paths named in text. Returns (known paths, named but missing)."""
        found, missing = [], []
        tops = {p.split("/")[0] for p in self.raw} or {"raw"}
        names = [a or b for a, b in re.findall(r"\]\(<([^>]+)>\)|\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)", text)]
        names += re.findall(r"`([^`\n]+)`", text) + re.findall(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]", text)
        bare = re.sub(r"`[^`\n]+`|\]\([^)]*\)", " ", text)
        names += re.findall(r"(?<![\w/])((?:" + "|".join(map(re.escape, tops)) + r")/[^\s)\]>,;\"]+)", bare)
        for name in names:
            name = re.sub(r"(#.*|:\d+(?:-\d+)?)$", "", unquote(name.strip())).rstrip(".")
            tries = [name, os.path.normpath(os.path.join(page_dir, name)).replace("\\", "/")]
            hit = next((self.known[t.lower()] for t in tries if t.lower() in self.known), None)
            hit = hit or ("/" not in name and self.by_name.get(name.lower())) or None
            if hit:
                found.append(hit)
            elif any(t.split("/")[0] in tops and os.path.splitext(t)[1] for t in tries):
                missing.append(name)
        return list(dict.fromkeys(found)), missing


# ---------- pages ----------

INLINE = re.compile(r'(?<![\w"])"(?=\S)([^"]*(?:(?<=\w)"(?=\w)[^"]*)*)"(?!\w)')
CREDIT = re.compile(r"^\s*(?:-{1,2}|\u2014|\u2013)\s*(?=\S)")
STOP = re.compile(r"(?<![\s.(\"][A-Z]\.)(?<!^[A-Z]\.)(?<!\bMr\.)(?<!\bMrs\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bSt\.)(?<!\bSen\.)"
                  r"(?<=[.!?])[\")*_]*\s+(?=[\"(*_\[]*[A-Z])")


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


LINKS = r"\[\[[^\]]*\]\]|\[[^\]]*\]\([^)]*\)|`[^`]*[/.][^`]*`|(?<![\w/])\w+/[^\s,;)]+"
CITES = re.compile(LINKS + r"|\[\^[^\]]+\]")
QUOTE_COLUMNS = {"quote", "quotes", "quotation", "line", "passage", "wording", "words", "text", "what it says", "what was said",
                 "in their words"}  # their cells need no marks
NOTE = re.compile(r"\[\^([^\]]+)\](?!:)")


def quotes_on(text):
    """Each quote on a page, with the words around it: before, after, and the whole paragraph."""
    paras = list(blocks(text))
    notes, quoted = {}, None
    for _, lines in paras:
        for m in re.finditer(r"(?m)^\s*\[\^([^\]]+)\]:\s*(.+(?:\n(?!\s*\[\^).+)*)", "\n".join(lines)):
            notes[m[1]] = m[2]
    indent = lambda s: len(s) - len(s.lstrip())
    bullet = lambda s: re.match(r"^\s*(?:[-*+]|\d+[.)])\s+", s)

    def heading(n):
        """What stands over paragraph n: a parent bullet, a line ending in a colon, or a short bold or bare credit."""
        lines = paras[n][1]
        if bullet(lines[0]) and indent(lines[0]):
            for _, above in reversed(paras[:n]):
                if not bullet(above[0]):
                    return ""
                if indent(above[0]) < indent(lines[0]):
                    text = " ".join(above)
                    return "" if '"' in plain(text) else text[bullet(text).end():]
        if not n or bullet(lines[0]) or lines[0].lstrip().startswith("|"):
            return ""
        above = " ".join(paras[n - 1][1]).strip()
        if above.startswith((">", "#", "|")) or bullet(above) or '"' in plain(above):
            return ""
        if above.endswith(":"):
            return STOP.split(above)[-1]
        bold = re.fullmatch(r"(\*\*|__).+\1", above)
        return above if bold and len(above.split()) <= 12 else ""

    def under(n):
        """Sibling bullets below paragraph n that only cite a source."""
        out = []
        for _, below in paras[n + 1:n + 3]:
            text = " ".join(below)
            if not (bullet(paras[n][1][0]) and bullet(text)) or indent(text) < indent(paras[n][1][0]) or '"' in plain(text) \
                    or not CITES.search(text):
                break
            out.append(text[bullet(text).end():])
        return " ".join(out)

    with_notes = lambda s: s + "".join(" ; " + notes[k] for k in NOTE.findall(s) if k in notes)
    for n, (start, lines) in enumerate(paras):
        if lines[0].lstrip().startswith(">"):
            body = [re.sub(r"^\s*(?:>\s?)+", "", s) for s in lines]
            callout = re.match(r"\s*\[!(\w+)\][-+]?\s*(.*)", body[0])
            if callout:
                if callout[1].lower() not in ("quote", "cite") or len(body) < 2:
                    continue
                body = body[1:]
            is_credit = lambda s: CREDIT.match(s) or (CITES.search(s) and len(words(CITES.sub(" ", s))) <= 10)
            cut = next((i for i, s in enumerate(body) if i and is_credit(s)), len(body))
            after = " ".join(body[cut:])
            nxt = " ".join(paras[n + 1][1]) if n + 1 < len(paras) else ""
            if not after and '"' not in plain(nxt) and re.match(r"\s*(?:-|\u2014|\u2013|\(|\*|\[|`|\w+/|(?i:source|from)\s*:)", nxt) and is_credit(nxt) \
                    and not re.match(r"\s*(?:[-*] |\[\^[^\]]+\]:)", nxt.replace("- raw/", "")):
                after = nxt
            quote = plain(" ".join(s.strip() for s in body[:cut])).strip()
            before = callout[2] if callout else heading(n)
            named = re.match(r"\*\*([^*]{2,40}?):?\*\*\s*(\([^)]*\))?\s*:?\s*(?=\")|\*\*([^*]{2,40}?)(?::\*\*|\*\*\s*(\([^)]*\))?\s*:)\s*", quote)
            if named:
                quote, before = quote[named.end():], (named[2] or named[4] or "") + " " + (named[1] or named[3]) + ":"
            whole = re.match(r'"(.*)"\s*((?:-|\(|\[|`|\w+/).*)?$', quote, re.S)
            tail = re.search(r"\s(\((?:[^()]|\([^()]*\))*\)|" + LINKS + r"|\[\^[^\]]+\])\s*$", quote)
            if whole:
                quote, after = whole[1], (whole[2] or "") + " " + after
            elif tail and (CITES.search(tail[1])):
                quote, after = quote[:tail.start()], tail[1] + " " + after
            yield {"text": quote, "line": start + bool(callout), "before": before, "after": with_notes(after), "para": "", "kind": "block",
                   "over": before if not named else ""}
            continue
        para = re.sub("[\u201c\u201d]", '"', "\n".join(lines))
        spans = list(INLINE.finditer(para))
        row = para.lstrip().startswith("|")
        if row:
            cells = [c for c in re.split(r"(?<!\\)\|", para.strip().strip("|"))]
            above = n and paras[n - 1][1][0].lstrip().startswith("|") and paras[n - 1][0] == start - 1
            if not above:
                quoted = next((i for i, c in enumerate(cells) if c.strip(" *").lower() in QUOTE_COLUMNS), None)
            elif quoted is not None and not spans and quoted < len(cells) and re.search(r"\w", cells[quoted]):
                yield {"text": cells[quoted].strip(), "line": start, "before": "|".join(cells[:quoted]),
                       "after": with_notes("|".join(cells[quoted + 1:])), "para": "", "kind": "row"}
                continue
        masked = para
        for m in spans:  # so a full stop, a name or a date inside a quote is not read as the page's own
            masked = masked[:m.start(1)] + "\x00" * (m.end(1) - m.start(1)) + masked[m.end(1):]
        stops = {0, len(masked)} | {s.end() for s in STOP.finditer(masked)}
        for m in spans:  # a quote that ends its own sentence ends the page's sentence too
            rest = re.match(r"\s*(?:\((?:[^()]|\([^()]*\))*\)\.?|(?:" + LINKS + r"|\[\^[^\]]+\])\.?)?\s+", masked[m.end():])
            if rest and re.search(r"[.!?]\s*$", m[1] if not rest[0].strip() else m[1] + ".") and \
                    re.match(r"[\"A-Z_*]", masked[m.end() + rest.end():]):
                stops.add(m.end() + rest.end())
        for m in spans:
            lo, hi = max(s for s in stops if s <= m.start()), min(s for s in stops if s >= m.end())
            cites = re.match(r"\s*(?:\(|" + LINKS + ")", masked[hi:])
            if cites and masked[m.end():hi].strip(" .") == "":  # "Quote". (source)
                hi = min([s for s in stops if s > hi] or [len(masked)])
            if not row:
                lo = max([lo] + [s.end() for s in spans if s.end() <= m.start()])
                hi = min([hi] + [s.start() for s in spans if s.start() >= m.end()])
            line = para[:m.start()].count("\n")
            points = re.match(r"(?:Those|These|That|This) (?:is|are|was|were)\b", masked[hi:].lstrip())
            if points and hi < len(masked):  # "..." Those are Avery's words from March.
                hi = min([s for s in stops if s > hi + 1] or [len(masked)])
            before, after = masked[lo:m.start()], masked[m.end():hi]
            if len(spans) == 1:
                before, after = heading(n) + " | " + before, after + " | " + under(n)
            if row:
                before, after = masked[:m.start()].replace("\x00", ""), masked[m.end():].replace("\x00", "")
            yield {"text": m[1], "line": start + line, "before": before, "after": with_notes(after),
                   "para": with_notes(masked.replace("\x00", "")) if len(spans) == 1 else "",
                   "kind": "row" if row else "inline", "over": heading(n) if len(spans) == 1 and not row else ""}


NAME = r"(?:the )?[^\W_][\w.'&-]*(?: \(?[A-Z][\w.'&-]*\)?){0,3}"
SAID = r"(?:said|says|wrote|writes|asked|asks|answered|answers|replied|replies|told|noted|notes|put|puts|argued|argues|added|adds)"
NOT_NAMES = {"the", "it", "he", "she", "they", "this", "that", "we", "you", "as", "on", "in", "from", "source", "see", "link",
             "compare", "worth", "same", "inference", "ibid", "quoted", "page", "file", "line", "here", "original", "at", "by", "a", "an"}


def names_claimed(q):
    """Who the page says is speaking, as (name, is it in a credit?). A credit names someone even if no source does."""
    strip = lambda s: re.sub(r"\s+", " ", DATE.sub(" ", CITES.sub(" ", re.sub(r"(?<!\*)\*(?!\*)[^*\n]*\*(?!\*)", keep_name, s))))
    before, after = strip(q["before"]), strip(q["after"])
    out = []

    def credit(s):
        for part in re.split(r"[,;()|\u00b7\u2022]|\s-{1,2}\s|\s[\u2014\u2013\u2192]\s|(?<![\s.][A-Z])(?<!^[A-Z])(?<!Mr)(?<!Mrs)(?<!Ms)(?<!Dr)(?<!St)\.\s", s):
            part = part.strip(" .:*_[]\"'-\u2013\u2014")
            part = re.sub(r"^(?:the|by|said by|from)\s+", "", part, flags=re.I)
            if part and re.fullmatch(r"[^\W_][\w.'&-]*(?: [\w.'&-]+){0,3}", part) and part.lower() not in NOT_NAMES:
                return part
        return None

    over = strip(q.get("over", ""))
    if over and not over.rstrip(" *_").endswith(":") and credit(over):
        out.append((credit(over), False))
    if q["kind"] == "row":
        for cell in re.split(r"\|", before + "|" + after):
            name = credit(cell)
            if name:
                out.append((name, False))
    else:
        dash = re.match(r"\s*[\"*_]*\s*(?:[,.]\s*)?((?:-{1,2}|\u2014|\u2013|\().*)", after, re.S)
        if q["kind"] == "block" or dash:
            name = credit(dash[1] if dash else after)
            if name:
                rest = after[after.find(name) + len(name):]
                initials = re.match(r"\s*\(([A-Z]{2,4})\)", rest)
                out.append((name, bool(q["kind"] == "block" or name[0].isupper())))
                if initials:
                    out.append((initials[1], False))
        tail = before.rstrip(" \"").rstrip()
        for pat in (r"(" + NAME + r")(?:'s)?[*_]*\s*(?:\([^)]*\)\s*)?[:,]?[*_]*$",
                    r"(" + NAME + r")(?:'s)?[*_]*,?(?: ?\([^)]*\))?(?: (?!and\b|or\b)[a-z'-]+){1,6}\s*[,:]?$"):
            for m in re.finditer(r"(?<![\w'])(?=" + pat + ")", tail):
                name = re.sub(r"^the ", "", m[1])
                if name.lower() not in NOT_NAMES:
                    out.append((name, False))
        for m in (re.match(r"[\s,.\"]*(?:is how |are the words of )?(" + NAME + r") (?:\w+ )?" + SAID, after),
                  re.match(r"[\s,.\"]*" + SAID + r" (" + NAME + ")", after)):
            if m:
                out.append((m[1], False))
    tidy = []
    for name, c in out:
        if re.search(r"[A-Z]", name):  # "is Harlow", "Compare Harlow": keep from the first capital that can start a name
            parts = name.split()
            while parts and (not parts[0][:1].isupper() or parts[0].lower() in NOT_NAMES):
                parts.pop(0)
            name = " ".join(parts) or name
        if (len(name) > 2 or name.isupper()) and name.lower() not in NOT_NAMES:
            tidy.append((name, c))
    return tidy


CAPITALS = re.compile(r"(?:the )?[A-Z][\w'.-]*(?:\s+(?:(?:of|van|von|de)\s+)?[A-Z][\w'.-]*)*")


def mentions(q, source, lib):
    """Everyone the words around a quote name, if some original knows them. Catches phrasings no pattern lists."""
    text = re.sub(r"(?<!\*)\*(?!\*)[^*\n]*\*(?!\*)", keep_name, q["before"] + " | " + q["after"])
    text = DATE.sub(" | ", CITES.sub(" | ", text))
    out = []
    for m in CAPITALS.finditer(text):
        parts = re.sub(r"'s?$", "", m[0].strip(" .")).split()
        while parts and parts[0].lower() in NOT_NAMES:
            parts.pop(0)
        name = " ".join(parts)
        if len(name) > 1 and lib.cast(name):
            out.append(name)
    labels = {s.lower() for s in source.speakers}
    out += [w for w in re.findall(r"[\w-]+", text) if len(w) > 2 and w.lower() in labels and
            (re.search(r"[\d_]|[a-z][A-Z]", w) or w.lower() in ("user", "assistant", "human", "system"))]
    return out


def keep_name(m):
    """Italics usually hold a title, which is not a person; '*Jack.*' with a source beside it is a credit."""
    inner = m[0].strip("*")
    return inner if CITES.search(inner) or len(inner.split()) == 1 else " "


def known_shape(name):
    """Two or more capitalised words, or a title and a name: a person even if no original knows them."""
    parts = re.findall(r"[^\W\d_][\w'-]*", name)
    return len(parts) > 1 and all(p[0].isupper() or p in ("of", "van", "von", "de") for p in parts) and bool(person(name) - TITLES)


def judge_speaker(q, source, who, lib, authors):
    """None if the page's speaker agrees or it names nobody, else ('wrong', name, who) or ('doubt', name, None)."""
    aliases = source.aliases or lib.aliases
    authors = [a for a in [source.author] + (authors or [])[:1] if a]
    title = person(os.path.splitext(os.path.basename(source.rel))[0].replace("_", " "))
    people = []
    for name, in_credit in names_claimed(q) + [(n, None) for n in mentions(q, source, lib)]:
        if source.speakers and person(name) and person(name) <= title and not any(same_person(name, s, aliases) for s in source.speakers):
            continue  # the file's own title
        if in_credit or (known_shape(name) and in_credit is not None) or any(same_person(name, s, aliases) for s in source.speakers) or \
                (re.search(r"[A-Z]", name) and lib.cast(name)) or \
                (in_credit is False and name[0].isupper() and authors and all(len(source.at.get(w, ())) > 1 for w in words(name))):
            people.append(name)
    people = [n for n in people if not any(m.endswith(" " + n) for m in people)]  # "Mrs. Holt", not also "Holt"
    if not people:
        return None
    if who:
        for name in people:
            exact = [s for s in source.speakers if s.lower() == name.lower()]
            if (name.lower() == who.lower()) if exact else same_person(name, who, aliases):
                return None
        return "wrong", people[0], who
    if authors:
        return None if any(same_person(name, a) for name in people for a in authors) else ("wrong", people[0], authors[0])
    if any(source.names_itself(name) for name in people):
        return None
    return ("doubt", people[0], None)


def pieces_of(text):
    text = re.sub(r"\[(\w)\](?=\w)", r"\1", text)  # [w]e: the caller also tries the other case
    parts = [words(p) for p in re.split(r"\[[^\]]*\]|\.\.\.", re.sub(r"\s\.\.\.|\.\.\.", " ... ", plain(text)))]
    return [p for p in parts if any(re.match(r"\w", w) for w in p)]


def locate_quote(q, source):
    """Positions of the quote, letting a comma or full stop sit inside the closing mark."""
    texts = [q["text"]]
    if re.search(r"\[\w\]\w", q["text"]):
        texts.append(re.sub(r"\[(\w)\](?=\w)", lambda m: "[" + m[1].swapcase() + "]", q["text"]))
    if " / " in q["text"]:
        texts.append(q["text"].replace(" / ", " "))  # verse set on one line
    for text in texts:
        pieces = pieces_of(text)
        hits = source.find_pieces(pieces)
        if not hits and pieces[-1][-1] in ",." and len(pieces[-1]) > 1:
            hits = source.find_pieces(pieces[:-1] + [pieces[-1][:-1]])
        if hits:
            return hits
    return []


def check_quote(q, lib, page_dir, page_text, authors):
    """('verified' | 'mismatch' | 'unverified', details)."""
    flat = [w for p in pieces_of(q["text"]) for w in p]
    cited, gone = lib.cited(q["after"], page_dir)
    if not cited and not gone:
        cited, gone = lib.cited(q["before"], page_dir)
    if not cited and not gone:
        cited, gone = lib.cited(q["para"], page_dir)
    direct = bool(cited or gone)
    if not direct:
        cited, _ = lib.cited(page_text, page_dir)
    if gone and not cited:
        return "mismatch", {"problem": "missing-source", "cited": gone}
    sources = [s for c in cited for s in lib.sources(c)]
    found = [(s, h) for s in sources for h in locate_quote(q, s)]
    if not found:
        unread = [c for c in cited if not lib.sources(c)]
        if cited and not sources:
            return "unverified", {"why": "no-text", "cited": cited}
        elsewhere = [(s, h) for r in lib.raw if r not in cited for s in lib.sources(r)
                     for h in locate_quote(q, s)] if len(flat) > 3 else []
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
    claims = dates_in(CITES.sub(" ", q["before"]) + " | " + CITES.sub(" ", q["after"]))
    verdicts = []
    for s, h in found:
        _, who, when = s.meta[h]
        when = when or s.file_date
        doubts = []
        speaker = judge_speaker(q, s, who, lib, authors.get(s.rel))
        if speaker and speaker[0] == "wrong":
            verdicts.append((2, "mismatch", {"problem": "wrong-speaker", "claimed": speaker[1], "original": speaker[2],
                                             "foundIn": s.where(h)}))
            continue
        if speaker:
            doubts.append("speaker-not-labelled")
        if claims:
            later = s.next_date(h)
            if when and not any(same_date(c, when) for c in claims):
                if later and any(same_date(c, later) for c in claims):
                    doubts.append("date-only-after-it")  # a letter dated at its foot, or the wrong entry
                else:
                    verdicts.append((2, "mismatch", {"problem": "wrong-date", "claimed": show_date(claims[0]),
                                                     "original": show_date(when), "foundIn": s.where(h)}))
                    continue
            elif not when:
                doubts.append("date-not-recorded")
        if doubts:
            verdicts.append((1, "unverified", {"why": ", ".join(doubts), "foundIn": s.where(h)}))
        else:
            return "verified", {}
    _, kind, details = min(verdicts, key=lambda v: v[0])
    return kind, details


def file_authors(all_quotes, lib):
    """For files that label no speaker: the person the hub credits most, if the file is named after them."""
    tally = collections.defaultdict(collections.Counter)
    for page_dir, q in all_quotes:
        for rel in lib.cited(q["after"] + " " + q["before"], page_dir)[0]:
            for s in lib.sources(rel):
                if not s.speakers:
                    tally[s.rel].update(n for n, _ in names_claimed(q)
                                        if (in_title(n, os.path.basename(rel)) if s.author else s.names_itself(n)))
    full = lambda n: len(person(n) - TITLES) > 1
    return {rel: sorted(c, key=lambda n: (-full(n), -c[n])) for rel, c in tally.items() if c}


def check(root, only=None):
    info = hub.resolve(root)
    lib = Library(root, info)
    wdir = os.path.join(root, info["layers"]["written"])
    changelog = os.path.normpath(os.path.join(root, info["spine"]["changelog"]))
    pages = [os.path.normpath(p) for p in hub.walk_files(wdir) if p.endswith(".md")]
    if only:
        pages = [os.path.normpath(os.path.join(root, p)) for p in only]
    out = {"ok": True, "pages": 0, "quotes": 0, "verified": 0, "shortSkipped": 0, "mismatches": [], "unverified": []}
    work = []
    for page in pages:
        if page == changelog:
            continue  # history: it keeps removed text on purpose
        out["pages"] += 1
        text = plain_newlines(hub.read_text(page, encoding="utf-8-sig", errors="replace"))
        rel = os.path.relpath(page, root).replace("\\", "/")
        work += [(rel, text, q) for q in quotes_on(text)]
    authors = file_authors([(os.path.dirname(rel), q) for rel, _, q in work], lib)
    for rel, text, q in work:
        page_dir = os.path.dirname(rel)
        count = sum(len([w for w in p if re.match(r"\w", w)]) for p in pieces_of(q["text"]))
        if not count or (count < 3 and not any(lib.cited(q["before"] + " " + q["after"], page_dir))):
            out["shortSkipped"] += bool(count)
            continue
        out["quotes"] += 1
        kind, details = check_quote(q, lib, page_dir, text, authors)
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
