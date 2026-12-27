"""Ranked search over a hub's originals. Read-only on the hub.

  search.py ROOT "QUERY" [--limit 8] [--layer raw|written|extractions|all] [--cache DIR]

Prints JSON: the best passages first, each with its path, first line and text. Use it to
find where to read, then open the file: a passage is a pointer, not the whole context.
Ranking is BM25 with word stemming, so use the words the source would use. The index
lives in a cache folder outside the hub and follows changes to the files.
"""
import argparse, hashlib, json, os, re, sqlite3, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # -I leaves this folder off the path
import hub  # noqa: E402

LINES, CHARS = 40, 2400  # a passage ends at whichever comes first
SKIP = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".zip", ".gz", ".mp3", ".mp4", ".m4a", ".wav", ".docx", ".xlsx", ".pptx"}


def passages(text):
    """(first line number, text), split at line ends."""
    start, buf, size = 1, [], 0
    for n, line in enumerate(text.split("\n"), 1):
        while len(line) > CHARS:  # one very long line, such as a JSON export
            yield n, line[:CHARS]
            line = line[CHARS:]
        if buf and (len(buf) >= LINES or size + len(line) > CHARS):
            yield start, "\n".join(buf)
            start, buf, size = n, [], 0
        buf.append(line)
        size += len(line) + 1
    if any(s.strip() for s in buf):
        yield start, "\n".join(buf)


def sync(db, root, folders):
    """Bring the index up to date with the files under the given folders."""
    db.executescript("CREATE TABLE IF NOT EXISTS files(path TEXT PRIMARY KEY, stamp TEXT);"
                     "CREATE VIRTUAL TABLE IF NOT EXISTS hits USING fts5(body, path UNINDEXED, line UNINDEXED, tokenize='porter unicode61');")
    known = dict(db.execute("SELECT path, stamp FROM files"))
    seen = set()
    for folder in folders:
        for p in hub.walk_files(os.path.join(root, *folder.split("/"))):
            rel = os.path.relpath(p, root).replace("\\", "/")
            if rel in seen or os.path.splitext(p)[1].lower() in SKIP:
                continue
            seen.add(rel)
            st = os.stat(p)
            stamp = f"{st.st_size}-{st.st_mtime_ns}"
            if known.get(rel) == stamp:
                continue
            db.execute("DELETE FROM hits WHERE path = ?", (rel,))
            text = hub.read_text(p, encoding="utf-8-sig", errors="replace")
            if "\0" not in text[:4096]:
                db.executemany("INSERT INTO hits(body, path, line) VALUES (?, ?, ?)", ((t, rel, n) for n, t in passages(text)))
            db.execute("INSERT OR REPLACE INTO files VALUES (?, ?)", (rel, stamp))
    under = tuple(f + "/" for f in folders)
    for rel in set(known) - seen:
        if rel.startswith(under):  # only judge folders this call looked at
            db.execute("DELETE FROM hits WHERE path = ?", (rel,))
            db.execute("DELETE FROM files WHERE path = ?", (rel,))
    db.commit()


def search(root, query, limit=8, layer="raw", cache=None):
    layers = hub.resolve(root)["layers"]
    folders = [layers["raw"], layers["written"], layers["extractions"]] if layer == "all" else [layers[layer]]
    cache = cache or os.path.join(tempfile.gettempdir(), "knowledge-hub-search")
    os.makedirs(cache, exist_ok=True)
    name = hashlib.sha256(os.path.realpath(root).encode()).hexdigest()[:16] + ".sqlite"
    terms = list(dict.fromkeys(re.findall(r"\w+", query.lower())))
    db = sqlite3.connect(os.path.join(cache, name), timeout=120)
    try:
        sync(db, root, folders)
        if not terms:
            return []
        rows = db.execute("SELECT path, line, body FROM hits WHERE hits MATCH ? ORDER BY bm25(hits) LIMIT ?",
                          (" OR ".join(f'"{t}"' for t in terms), limit * 20 if layer != "all" else limit)).fetchall()
    finally:
        db.close()
    under = tuple(f + "/" for f in folders)
    return [{"path": p, "line": n, "text": t} for p, n, t in rows if p.startswith(under)][:limit]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("query")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--layer", choices=("raw", "written", "extractions", "all"), default="raw")
    ap.add_argument("--cache", help="folder for the index; default: a folder in the system's temp folder")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps({"hits": search(os.path.abspath(a.root), a.query, a.limit, a.layer, a.cache)}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
