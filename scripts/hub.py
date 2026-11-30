"""Hub helper for the knowledge-hub plugin. Read-only except `manifest --out`.

Subcommands (all print JSON to stdout):
  locate [PATH]                 find the hub root and resolve its profile
  manifest ROOT --out FILE      write a SHA-256 manifest of the raw layer
  verify ROOT --manifest FILE   compare the raw layer to a manifest (exit 1 on change)
  lint ROOT                     dead links, index drift, orphans in the written layer
  count ROOT                    file counts per layer

A hub is a folder with a raw layer and a written layer. Its profile is
`.claude/knowledge-hub.md`: YAML-style frontmatter (paths) plus prose sections
(rules). Anything the profile leaves out is inferred from the folder layout.
"""
import argparse, hashlib, json, os, re, sys

PROFILE = os.path.join(".claude", "knowledge-hub.md")
WRITTEN_CANDIDATES = ("wiki", "pages")
OUTPUT_CANDIDATES = ("output",)


def read_text(path, **kwargs):
    """Read a whole text file and close it at once (an open handle can lock the file on Windows)."""
    with open(path, encoding=kwargs.pop("encoding", "utf-8"), **kwargs) as fh:
        return fh.read()


# ---------- profile ----------

def parse_frontmatter(text):
    """Minimal YAML subset: scalars, one level of nested maps, '#' comments."""
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    block, body = text[3:end], text[end + 4:]
    data, parent = {}, None
    for raw in block.splitlines():
        line = re.sub(r"\s+#.*$", "", raw).rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        key, _, val = line.strip().partition(":")
        key, val = key.strip(), val.strip().strip('"').strip("'")
        if indent == 0:
            if val == "":
                data[key], parent = {}, key
            else:
                data[key], parent = val, None
        elif parent is not None:
            data[parent][key] = val
    return data, body


def sections(body):
    """Map '## Heading' -> text, so a skill can ask whether a section exists."""
    out, cur = {}, None
    for line in body.splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", line)
        if m:
            cur = m.group(1)
            out[cur] = ""
        elif cur:
            out[cur] += line + "\n"
    return {k: v.strip() for k, v in out.items()}


def first_existing(root, names):
    for n in names:
        if os.path.isdir(os.path.join(root, n)):
            return n
    return None


def is_hub(path):
    return os.path.isfile(os.path.join(path, PROFILE)) or (
        os.path.isdir(os.path.join(path, "raw")) and first_existing(path, WRITTEN_CANDIDATES))


def find_root(start):
    p = os.path.abspath(start)
    while True:
        if is_hub(p):
            return p
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def resolve(root):
    prof_path = os.path.join(root, PROFILE)
    fm, body = {}, ""
    if os.path.isfile(prof_path):
        fm, body = parse_frontmatter(read_text(prof_path, encoding="utf-8-sig"))  # -sig: tolerate a BOM
    layers = dict(fm.get("layers") or {})
    layers.setdefault("raw", "raw")
    layers.setdefault("written", first_existing(root, WRITTEN_CANDIDATES) or "wiki")
    layers.setdefault("output", first_existing(root, OUTPUT_CANDIDATES) or "output")
    layers.setdefault("extractions", layers["output"] + "/extractions")
    layers.setdefault("tools", layers["output"] + "/tools")

    def spine_default(name):
        for cand in (f"{layers['written']}/{name}", name):
            if os.path.isfile(os.path.join(root, cand)):
                return cand
        return f"{layers['written']}/{name}"

    spine = dict(fm.get("spine") or {})
    spine.setdefault("index", spine_default("index.md"))
    spine.setdefault("changelog", spine_default("changelog.md"))
    rules = fm.get("rules-file") or ("CLAUDE.md" if os.path.isfile(os.path.join(root, "CLAUDE.md")) else spine["index"])
    out = {
        "root": root.replace("\\", "/"),
        "profile": PROFILE.replace("\\", "/") if fm or body else None,
        "name": fm.get("name") or os.path.basename(root),
        "owner": fm.get("owner") or "the owner",
        "conflicts": fm.get("conflicts") or "ask-now",
        "rulesFile": rules,
        "state": fm.get("state") or ".claude/state/sync-ecosystem.json",
        "layers": layers,
        "spine": spine,
        "sections": sorted(sections(body)),
    }
    out["missing"] = [p for p in [layers["raw"], layers["written"], spine["index"], spine["changelog"]]
                      if not os.path.exists(os.path.join(root, p))]
    return out


# ---------- raw manifest ----------

def walk_files(base):
    for dp, dn, fn in os.walk(base):
        dn[:] = sorted(d for d in dn if d != ".git")
        for f in sorted(fn):
            yield os.path.join(dp, f)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def raw_manifest(root):
    info = resolve(root)
    base = os.path.join(root, info["layers"]["raw"])
    return {os.path.relpath(p, root).replace("\\", "/"): sha256(p) for p in walk_files(base)}


# ---------- lint ----------

LINK = re.compile(r"\]\(<([^>]+)>\)|\]\(([^)]+?)(?:\s+\"[^\"]*\")?\)")


def lint(root):
    info = resolve(root)
    wdir = os.path.join(root, info["layers"]["written"])
    changelog = os.path.normpath(os.path.join(root, info["spine"]["changelog"]))
    index = os.path.normpath(os.path.join(root, info["spine"]["index"]))
    pages = [os.path.normpath(p) for p in walk_files(wdir) if p.endswith(".md")]
    if os.path.isfile(index) and index not in pages:
        pages.append(index)  # a root-level index (pages/ hubs) still belongs to the inventory
    inbound = {p: set() for p in pages}
    dead = []
    for p in pages:
        if p == changelog:
            continue  # history, not navigation: its old links are records
        text = read_text(p, errors="replace")
        for angle, plain in LINK.findall(text):
            target = (angle or plain).strip()
            if re.match(r"^[a-z]+:", target) or target.startswith("#"):
                continue
            t = target.split("#")[0]
            t = re.sub(r"%20", " ", t)
            dest = os.path.normpath(os.path.join(os.path.dirname(p), t))
            if not os.path.exists(dest):
                dead.append({"page": os.path.relpath(p, root).replace("\\", "/"), "link": target})
            elif dest in inbound and dest != p:
                inbound[dest].add(p)
    index_text = read_text(index, errors="replace") if os.path.isfile(index) else ""
    spine = {os.path.normpath(os.path.join(root, v)) for v in info["spine"].values() if str(v).endswith(".md")}
    # Run manifests are records, like the changelog: not topic pages.
    mdir = os.path.normpath(os.path.join(root, info["spine"].get("manifests") or info["layers"]["written"] + "/sync-runs"))
    # Only the index and changelog are structural; other spine pages are topic pages too.
    struct = {index, changelog}
    exempt = lambda p: p in struct or p.startswith(mdir + os.sep)
    def named(base):  # whole filename, not a suffix of a longer one (timeline.md vs life-timeline.md)
        return re.search(r"(?<![\w.-])" + re.escape(base) + r"(?![\w-])", index_text) is not None
    not_in_index = [os.path.relpath(p, root).replace("\\", "/") for p in pages
                    if not exempt(p) and not named(os.path.basename(p))]
    # Index entries whose page is gone: page-style names (lowercase kebab .md) that match no
    # file in the hub. Names of raw files and other folders' docs are not pages.
    known = {os.path.basename(p).lower() for p in walk_files(root)}
    # A name counts only where it starts a token: after a backtick, "(", "/", "[", "| " or a
    # line start, so the tail of "notes - full transcript.md" is not read as "transcript.md".
    kebab = set(re.findall(r"(?:(?<=[`(/\[*])|(?<=\| )|^)([a-z0-9]+(?:-[a-z0-9]+)*\.md)\b", index_text, re.M))
    index_missing = sorted(n for n in kebab if n.lower() not in known)
    orphans = [os.path.relpath(p, root).replace("\\", "/") for p in pages
               if not exempt(p) and not (inbound[p] - {index})]
    return {"pages": len(pages), "deadLinks": dead, "notInIndex": not_in_index,
            "indexMissingPage": index_missing, "orphans": orphans}


def count(root):
    info = resolve(root)
    out = {}
    for key in ("raw", "written", "output"):
        base = os.path.join(root, info["layers"][key])
        out[key] = sum(1 for _ in walk_files(base)) if os.path.isdir(base) else 0
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("locate"); s.add_argument("path", nargs="?", default=".")
    s = sub.add_parser("manifest"); s.add_argument("root"); s.add_argument("--out", required=True)
    s = sub.add_parser("verify"); s.add_argument("root"); s.add_argument("--manifest", required=True)
    s.add_argument("--allow-added", action="store_true", help="new files are expected (filing runs)")
    s = sub.add_parser("lint"); s.add_argument("root")
    s = sub.add_parser("count"); s.add_argument("root")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    if a.cmd == "locate":
        root = find_root(a.path)
        if not root:
            print(json.dumps({"root": None, "error": f"no hub at or above {os.path.abspath(a.path)}"}))
            sys.exit(2)
        print(json.dumps(resolve(root), indent=1, ensure_ascii=False))
        return
    root = os.path.abspath(a.root)
    if a.cmd == "manifest":
        m = raw_manifest(root)
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(m, fh, indent=0, ensure_ascii=False)
        print(json.dumps({"files": len(m), "out": a.out}))
    elif a.cmd == "verify":
        old = json.loads(read_text(a.manifest))
        new = raw_manifest(root)
        changed = [k for k in old if k in new and old[k] != new[k]]
        removed = [k for k in old if k not in new]
        added = [k for k in new if k not in old]
        ok = not changed and not removed and (a.allow_added or not added)
        print(json.dumps({"ok": ok, "before": len(old), "after": len(new),
                          "changed": changed, "removed": removed, "added": added}, ensure_ascii=False, indent=1))
        sys.exit(0 if ok else 1)
    elif a.cmd == "lint":
        print(json.dumps(lint(root), indent=1, ensure_ascii=False))
    elif a.cmd == "count":
        print(json.dumps(count(root)))


if __name__ == "__main__":
    main()
