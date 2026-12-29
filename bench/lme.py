"""Measure knowledge-hub on LongMemEval-V2, with a hard spending limit.

  python -I bench/lme.py trial --budget 200

Downloads the benchmark's text (1.2 GB) and its official scorer, seals half the questions,
then answers the same open questions several ways with the same model:

  nohistory  Claude with no files at all: what it already knows, or guesses
  plain      Claude over the originals, no hub
  originals  the query-the-hub skill over the originals
  wiki       the same, plus a wiki Claude first writes from the originals
  search     the originals, plus scripts/search.py

Needs Claude Code and an API key in ANTHROPIC_API_KEY. Every call runs in Claude Code's
--bare mode, which never uses a plan login, and none starts if it could pass the limit.
Stop and restart at any time: finished answers are kept and not paid for again.

The trial uses the web questions on the small size only, reads page text but not page
screenshots, and has Claude grade the free-form answers with the official grading prompt.
So it compares the setups with each other. It is not comparable to published scores, which
use another model to answer and another to grade.
"""
import argparse, collections, hashlib, importlib.util, json, os, random, re, shutil, subprocess, sys, tarfile, threading, urllib.request
from concurrent.futures import ThreadPoolExecutor

DATA_URL = "https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/resolve/main/"
SCORER_URL = "https://codeload.github.com/xiaowu0162/LongMemEval-V2/tar.gz/refs/heads/main"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SETUPS = ("nohistory", "plain", "originals", "wiki", "search")
HUBS = ("originals", "wiki", "search")
SEED = "knowledge-hub-lme-v2"
OWN = " The skill's own files and its scripts, run with python -I, are allowed."
PROTOCOL = 4  # raise when what a setup can see or do changes: older answers are then ignored, though their cost still counts

RULES = ("If you do not know the answer, output exactly \\boxed{UNKNOWN}. Do not guess. If you believe the question's premise is "
         "wrong, say in \\boxed{} why it is flawed. Otherwise put only the final answer in \\boxed{}.")
LAYOUT = ("raw/<session>/steps.md holds one past session: its goal, its outcome, and each step's URL, reasoning and action. "
          "raw/<session>/screens.md holds the text of the page at each step, under the same step numbers. "
          "raw/sessions.md lists every session's goal and outcome.")
SHELL = ("Search and read the files with plain read-only commands and pipes: ls, find, grep, sed -n, head, tail, cut, sort, uniq, wc. "
         "Loops, awk, scripts, paths outside this folder and patterns containing /$ are refused. If a command is refused, that is only "
         "this rule: write it more simply and carry on.")
# --bare offers neither the Skill tool nor Grep and Glob, so skills start as slash commands and every setup searches in the shell.
ASK = ("{how}You are an experienced colleague in a web environment with a customized shopping site, its admin site, and a forum. "
       "Your memory of it is this folder. " + LAYOUT + " " + SHELL + "{more}\n\nQuestion:\n{question}\n{image}\n" + RULES +
       " Nobody is there to answer questions, and nothing may be written. End your reply with the \\boxed{{}} line.")
BLANK = ("You are an experienced colleague in a web environment with a customized shopping site, its admin site, and a forum. You have "
         "no notes about it here, so answer from what you already know.\n\nQuestion:\n{question}\n{image}\n")
HOW = {
    "nohistory": "",
    "plain": "",
    "originals": OWN + " The hub's written layer is empty, so work from raw/.",
    "wiki": OWN + " Use the hub's wiki first, then raw/ to confirm or fill gaps.",
    "search": (OWN + " The hub's written layer is empty, so work from raw/. To find where to read, run "
               "`python -I \"{plugin}/scripts/search.py\" . \"words the page would use\"`, then open the files it names."),
}
WEAVE = ("/knowledge-hub:weave-into-hub --hub . Weave these sessions: {ids}. " + LAYOUT + " " + SHELL + OWN + " Read each steps.md in full, and "
         "screens.md where a detail matters. Nobody is there to answer questions: use note-and-list for conflicts, mark inferences, "
         "and do not ask. Create a page with the Edit tool and an empty old_string. Skip the raw manifest: raw/ can't be changed "
         "here. Write what an experienced colleague would know: where things are on each page, exact labels and options, how "
         "states change after an action, the steps of each recurring task, what fails here and the way round it, and what this "
         "environment does not have. Organise by site and feature, not by session, extend pages that exist, cite each session, and "
         "keep the index current.")


class OverBudget(Exception):
    pass


class Ledger:
    """What has been spent, and what calls in flight could still spend. A call that could pass the limit never starts."""

    def __init__(self, path, budget):
        self.path, self.budget, self.held, self.lock = path, budget, 0.0, threading.Condition()
        self.spent = sum(r["usd"] for r in read_jsonl(path))

    def hold(self, cap):
        with self.lock:
            # Calls in flight reserve their full cap and usually cost less, so wait for them before giving up.
            while self.held > 1e-9 and self.spent + cap <= self.budget and self.spent + self.held + cap > self.budget + 1e-9:
                self.lock.wait()
            if self.spent + self.held + cap > self.budget + 1e-9:
                raise OverBudget(f"${self.spent:.2f} spent, ${self.held:.2f} in flight, limit ${self.budget:.2f}")
            self.held += cap

    def settle(self, cap, usd, what):
        with self.lock:
            self.held -= cap
            self.spent += usd
            append(self.path, {"what": what, "usd": usd})
            self.lock.notify_all()


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as fh:
        return [json.loads(s) for s in fh if s.strip()]


def append(path, row):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ---------- data ----------

def fetch(url, dest):
    if os.path.exists(dest):
        return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    print("downloading", url, file=sys.stderr)
    with urllib.request.urlopen(url, timeout=120) as r, open(dest + ".part", "wb") as fh:
        shutil.copyfileobj(r, fh, 1 << 20)
    os.replace(dest + ".part", dest)


def get_data(data):
    for f in ("questions.jsonl", "haystacks/lme_v2_small.json", "trajectories.jsonl"):
        fetch(DATA_URL + f, os.path.join(data, *f.split("/")))


def get_scorer(folder):
    """The benchmark's own scoring module. Its one model call is routed to Claude by the caller."""
    module = os.path.join(folder, "evaluation", "qa_eval_metrics.py")
    if not os.path.exists(module):
        archive = os.path.join(folder, "scorer.tar.gz")
        fetch(SCORER_URL, archive)
        with tarfile.open(archive) as tar:
            name = next(n for n in tar.getnames() if n.endswith("evaluation/qa_eval_metrics.py"))
            write(module, tar.extractfile(name).read().decode("utf-8"))
    spec = importlib.util.spec_from_file_location("qa_eval_metrics", module)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def split(questions, count):
    """Seal a random half within each domain and question type, then draw the trial from the open web questions."""
    groups = collections.defaultdict(list)
    for q in questions:
        groups[q["domain"], q["question_type"]].append(q["id"])
    rng = random.Random(SEED)
    sealed, opened = [], []
    for key in sorted(groups):
        ids = sorted(groups[key])
        rng.shuffle(ids)
        half = (len(ids) + len(sealed) % 2) // 2
        sealed += ids[:half]
        opened += ids[half:]
    web = [q["id"] for q in questions if q["domain"] == "web" and q["id"] in set(opened)]
    web.sort(key=lambda i: hashlib.sha256((SEED + i).encode()).hexdigest())
    return {"sealed": sorted(sealed), "open": sorted(opened), "trial": web[:count]}


def render(work, trajectories, wanted):
    """Write the sessions once, then give each setup its own folder holding the same originals."""
    base = os.path.join(work, "hubs")
    if os.path.exists(os.path.join(base, "ready")):
        return base
    shutil.rmtree(base, ignore_errors=True)
    listing = []
    with open(trajectories, encoding="utf-8") as fh:
        for line in fh:
            t = json.loads(line)
            if t["id"] not in wanted:
                continue
            steps, screens = [f"# Session {t['id']}", "", f"Site: {t['environment']}", f"Goal: {t['goal']}", f"Outcome: {t['outcome']}", ""], []
            for s in t["states"]:
                n = s["state_index"]
                steps += [f"## Step {n}", f"URL: {s.get('url')}", f"Reasoning: {s.get('thought') or '-'}", f"Action: {s.get('action') or '-'}", ""]
                screens += [f"## Step {n}", f"URL: {s.get('url')}", s.get("accessibility_tree") or "(no page text)", ""]
            for setup in SETUPS[1:]:
                write(os.path.join(base, setup, "raw", t["id"], "steps.md"), "\n".join(steps))
                write(os.path.join(base, setup, "raw", t["id"], "screens.md"), "\n".join(screens))
            listing.append(f"- {t['id']} | {t['environment']} | {t['outcome']} | {' '.join(t['goal'].split())}")
    for setup in SETUPS[1:]:
        write(os.path.join(base, setup, "raw", "sessions.md"), "# Sessions\n\n" + "\n".join(sorted(listing)) + "\n")
        if setup != "plain":
            write(os.path.join(base, setup, "wiki", "index.md"), "# Index\n\nraw/sessions.md lists every session.\n\n## Pages\n")
            write(os.path.join(base, setup, "wiki", "changelog.md"), "# Changelog\n")
            write(os.path.join(base, setup, ".claude", "knowledge-hub.md"),
                  "---\nname: past sessions\nconflicts: note-and-list\n---\n\n## Purpose\n\nAnswer questions about how this environment "
                  "looks, behaves and fails, from past sessions in it.\n")
    write(os.path.join(base, "ready"), "")
    return base


def copy_plugin(work):
    """The hub setups read the plugin from a copy: the checkout may hold the work folder, and with it the answers."""
    dest = os.path.join(work, "plugin")
    shutil.rmtree(dest, ignore_errors=True)
    for part in (".claude-plugin", "skills", "references", "scripts"):
        shutil.copytree(os.path.join(ROOT, part), os.path.join(dest, part), ignore=shutil.ignore_patterns("__pycache__", "dev"))
    return dest.replace("\\", "/")


# ---------- calls ----------

class Runner:
    def __init__(self, a, ledger):
        self.a, self.ledger, self.stop = a, ledger, threading.Event()
        self.plugin = copy_plugin(a.work)

    def call(self, prompt, cwd, cap, what, tools=("Read", "Bash"), hub=False, system=None, writes=False):
        """One Claude Code run. Returns (reply, cost, seconds, refused tool calls, tool calls that ran). It can read only its own folder and, for a hub, the plugin."""
        cmd = [self.a.claude, "--bare", "-p", "--output-format", "stream-json", "--verbose", "--model", self.a.model, "--effort", self.a.effort,
               "--max-budget-usd", str(cap), "--no-session-persistence", "--strict-mcp-config", "--setting-sources", "",
               "--permission-mode", "dontAsk"]
        tools = list(tools)
        allowed = []  # by default, reading and read-only commands work inside the working folder and nowhere else
        if hub:
            cmd += ["--plugin-dir", self.plugin, "--add-dir", self.plugin]
            allowed += [f"Bash({py} -I {q}{self.plugin}/scripts/*)" for py in ("python", "python3") for q in ('"', "")]
        if writes:
            tools += ["Write", "Edit"]
            allowed += ["Write(./wiki/**)", "Edit(./wiki/**)"]
        cmd += ["--tools", ",".join(tools)]
        if allowed:
            cmd += ["--allowedTools", ",".join(allowed)]
        if system:
            path = os.path.join(self.a.work, "prompts", hashlib.sha256(system.encode()).hexdigest()[:12] + ".txt")
            if not os.path.exists(path):
                write(path, system)
            cmd += ["--system-prompt-file", path]
        if self.stop.is_set():
            raise OverBudget("stopped by you")
        self.ledger.hold(cap)
        if self.stop.is_set():
            self.ledger.settle(cap, 0.0, "stopped")
            raise OverBudget("stopped by you")
        usd, out = cap, {}  # if the cost is unknown, count the most it could be
        try:
            proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, encoding="utf-8", timeout=self.a.timeout, input=prompt)  # stdin: a Windows .cmd shim breaks long arguments
            try:
                events = [json.loads(s) for s in proc.stdout.splitlines() if s.strip()]
                out = events[-1]
                usd = float(out.get("total_cost_usd", cap))
            except (ValueError, IndexError):
                raise RuntimeError(f"{what}: no JSON from claude: {(proc.stderr or proc.stdout)[-400:]}")
        finally:
            self.ledger.settle(cap, usd, what)
        if out.get("is_error"):
            detail = str(out.get("result") or out.get("subtype"))
            if out.get("subtype") != "error_max_budget_usd":
                raise RuntimeError(f"{what}: {detail[-400:]}")
        refused = [refusal(d) for d in out.get("permission_denials") or []]
        return out.get("result") or "", usd, out.get("duration_ms", 0) / 1000, refused, tool_calls(events)

    def judge(self, **k):
        """Stands in for the scorer's model call: the same messages, graded by Claude."""
        system = "\n".join(m["content"] for m in k["messages"] if m["role"] == "system")
        user = "\n".join(m["content"] for m in k["messages"] if m["role"] != "system")
        return self.call(user, self.a.work, self.a.judge_cap, "grade", tools=(), system=system)[0]


def refusal(d, most=160):
    given = d.get("tool_input") or {}
    return f"{d.get('tool_name')}: {given.get('command') or given.get('file_path') or ''}"[:most]


def tool_calls(events):
    """Every tool call that was carried out, for the record: this is how a peek at the answers would show."""
    messages = [e["message"] for e in events if isinstance(e.get("message"), dict)]
    blocks = [b for m in messages if isinstance(m.get("content"), list) for b in m["content"] if isinstance(b, dict)]
    failed = {b.get("tool_use_id") for b in blocks if b.get("type") == "tool_result" and b.get("is_error")}
    return [refusal({"tool_name": b.get("name"), "tool_input": b.get("input")}, 1000) for b in blocks
            if b.get("type") == "tool_use" and b.get("id") not in failed]


PEEK = re.compile(r"questions\.jsonl|split\.json|answers\.jsonl|replies\.jsonl|haystacks")


def current(path):
    return [r for r in read_jsonl(path) if r.get("v") == PROTOCOL]


def build_wiki(run, base, a):
    """Weave the sessions in batches, with nobody there. Stops at the wiki's share of the budget."""
    folder = os.path.join(base, "wiki")
    state = os.path.join(a.work, "wiki.jsonl")
    done = {i for r in current(state) for i in r["ids"]}
    ids = sorted(d for d in os.listdir(os.path.join(folder, "raw")) if d != "sessions.md" and d not in done)
    weaves = lambda: sum(r["usd"] for r in read_jsonl(run.ledger.path) if r["what"] == "weave")  # failed weaves count too
    spent = weaves()
    while ids:
        cap = min(a.weave_cap, a.wiki_budget - spent)
        if cap < 0.5:
            return False
        batch, ids = ids[:a.batch], ids[a.batch:]
        _, usd, _, refused, _ = run.call(WEAVE.format(ids=", ".join(batch)), folder, cap, "weave", hub=True, writes=True)
        spent = weaves()
        pages = [f for _, _, fs in os.walk(os.path.join(folder, "wiki")) for f in fs if f not in ("index.md", "changelog.md")]
        if not pages:
            raise RuntimeError("the first sessions were read but no page was written, so nothing more was spent on it. "
                               f"Refused: {refused[:5]}")
        append(state, {"v": PROTOCOL, "ids": batch, "usd": usd})
        print(f"wiki: {len(ids)} sessions left, ${spent:.2f}", file=sys.stderr)
    return True


def report(a, ledger, chosen, notes):
    rows = current(os.path.join(a.work, "answers.jsonl"))
    by = collections.defaultdict(dict)
    for r in rows:
        by[r["setup"]][r["id"]] = r
    out = {"model": a.model, "effort": a.effort, "spentUsd": round(ledger.spent, 4), "limitUsd": a.budget, "questions": len(chosen),
           "notes": [n if c == 1 else f"{n} ({c} times)" for n, c in collections.Counter(notes).items()], "setups": {}}
    for setup in SETUPS:
        got = list(by[setup].values())
        if got:
            right = sum(r["correct"] for r in got)
            out["setups"][setup] = {"answered": len(got), "correct": right, "accuracy": round(right / len(got), 4),
                                    "usdPerQuestion": round(sum(r["usd"] for r in got) / len(got), 4),
                                    "secondsPerQuestion": round(sum(r["seconds"] for r in got) / len(got), 1),
                                    "refusedToolCalls": sum(len(r["refused"]) for r in got),
                                    "peeks": sum(bool(PEEK.search(x)) for r in got for x in r["tools"]),
                                    "refusedExamples": list(dict.fromkeys(x for r in got for x in r["refused"]))[:5]}
    for setup in out["setups"]:
        if setup != "plain" and "plain" in out["setups"]:
            both = [i for i in by[setup] if i in by["plain"]]
            out["setups"][setup]["vsPlain"] = {
                "shared": len(both),
                "onlyThisRight": sum(by[setup][i]["correct"] and not by["plain"][i]["correct"] for i in both),
                "onlyPlainRight": sum(by["plain"][i]["correct"] and not by[setup][i]["correct"] for i in both)}
    write(os.path.join(a.work, "report.json"), json.dumps(out, indent=1) + "\n")
    return out


def trial(a):
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY to a Claude Console key first. Nothing was run.")
    a.claude, asked = shutil.which(a.claude), a.claude
    if not shutil.which("python"):
        sys.exit("The hub's scripts are run as `python`, and that command isn't on your PATH. Make and activate a virtual "
                 "environment (python3 -m venv .venv), then run this again. Nothing was run.")
    if os.name == "nt" and not shutil.which("git"):
        sys.exit("Install Git for Windows first: Claude Code needs its Bash here. Nothing was run.")
    if not a.claude:
        sys.exit(f"Can't find Claude Code ({asked}). Install it, or pass its path with --claude.")
    a.work = os.path.abspath(a.work)
    os.makedirs(a.work, exist_ok=True)
    data = os.path.abspath(a.data or os.path.join(a.work, "data"))
    if not a.data:
        get_data(data)
    scorer = get_scorer(os.path.abspath(a.scorer or os.path.join(a.work, "scorer")))
    questions = read_jsonl(os.path.join(data, "questions.jsonl"))
    parts = split(questions, a.questions)
    write(os.path.join(a.work, "split.json"), json.dumps(parts, indent=1) + "\n")
    chosen = [q for q in questions if q["id"] in set(parts["trial"])]
    del questions
    with open(os.path.join(data, "haystacks", "lme_v2_small.json"), encoding="utf-8") as fh:
        stacks = json.load(fh)
    base = render(a.work, os.path.join(data, "trajectories.jsonl"), {t for q in chosen for t in stacks[q["id"]]})

    ledger = Ledger(os.path.join(a.work, "spending.jsonl"), a.budget)
    run = Runner(a, ledger)
    scorer._call_chat_completion = run.judge
    if hasattr(scorer, "_create_openai_client"):
        scorer._create_openai_client = lambda *x, **k: None
    notes, setups = [], [s for s in SETUPS if s in a.setups.split(",")]
    answers = os.path.join(a.work, "answers.jsonl")
    replies = os.path.join(a.work, "replies.jsonl")  # paid for, perhaps not graded yet
    paid = {(r["setup"], r["id"]): r for r in current(replies)}
    done = {(r["setup"], r["id"]) for r in current(answers)}
    lock = threading.Lock()

    def one(setup, q):
        image = ""
        if q.get("image"):
            local = os.path.join(base, setup, "question-images", os.path.basename(q["image"]))
            kept = os.path.join(data, *q["image"].split("/"))
            with lock:  # two setups can want the same image at once
                fetch(DATA_URL + q["image"], kept)
                os.makedirs(os.path.dirname(local), exist_ok=True)
                shutil.copy(kept, local)
            image = f"The question comes with an image: question-images/{os.path.basename(local)}\n"
        os.makedirs(os.path.join(base, setup), exist_ok=True)
        ask = BLANK + RULES + " End your reply with the \\boxed{{}} line." if setup == "nohistory" else ASK
        prompt = ask.replace("{how}", "" if setup == "plain" else "/knowledge-hub:query-the-hub --hub . ") \
            .replace("{more}", HOW[setup].replace("{plugin}", run.plugin)).replace("{question}", q["question"]).replace("{image}", image) \
            .replace("{{}}", "{}")
        got = paid.get((setup, q["id"]))
        if not got:
            reply, usd, seconds, refused, used = run.call(prompt, os.path.join(base, setup), a.cap, f"answer:{setup}", hub=setup in HUBS,
                                                          tools=("Read",) if setup == "nohistory" else ("Read", "Bash"))
            got = {"v": PROTOCOL, "setup": setup, "id": q["id"], "reply": reply, "usd": usd, "seconds": seconds, "refused": refused, "tools": used}
            with lock:
                append(replies, got)
        reply = got["reply"]
        final = scorer.extract_boxed_answer(reply)
        correct = False
        if reply and not scorer.is_unknown(final):
            name = scorer.eval_name(q["eval_function"])
            extra = {"question_item": q, "parsed_prediction": final, "model_response": reply, "evaluator_model": a.model,
                     "evaluator_api_key": "unused"} if name.startswith("llm") else {}
            correct = bool(scorer.eval_from_spec(q["eval_function"], reply if name.startswith("llm") else final, q["answer"], **extra))
        with lock:
            append(answers, {"v": PROTOCOL, "setup": setup, "id": q["id"], "type": q["question_type"], "correct": correct, "usd": got["usd"],
                             "seconds": got["seconds"], "refused": got["refused"], "tools": got["tools"], "answer": final, "reply": reply})
            done.add((setup, q["id"]))
            print(f"answers: {sum(s in ready for s, _ in done)}/{len(chosen) * len(ready)}, {setup}, ${ledger.spent:.2f} spent in all",
                  file=sys.stderr, flush=True)

    # Question by question across setups, so a run the budget cuts short still compares like with like.
    ready = [s for s in setups if s != "wiki"]
    if "wiki" in setups:
        try:
            if build_wiki(run, base, a):
                ready = setups
            else:
                notes.append("The wiki reached its share of the budget before covering every session, so its setup was not run.")
        except KeyboardInterrupt:
            run.stop.set()
            notes.append("Stopped by you during the wiki build. Run the same command to carry on.")
        except (OverBudget, RuntimeError, subprocess.TimeoutExpired) as e:
            notes.append(f"The wiki build stopped: {e}")
    todo = [(s, q) for q in chosen for s in ready if (s, q["id"]) not in done]
    if run.stop.is_set():
        todo = []
    with ThreadPoolExecutor(a.parallel) as pool:
        for job in [pool.submit(one, *t) for t in todo]:
            if run.stop.is_set():
                break
            try:
                job.result()
            except KeyboardInterrupt:
                run.stop.set()  # nothing queued starts now; a call cut off mid-way is counted at its full cap
                pool.shutdown(wait=False, cancel_futures=True)
                notes.insert(0, "Stopped by you. Run the same command to carry on.")
            except OverBudget as e:
                if not any(n.startswith("Stopped at the limit") for n in notes):
                    notes.append(f"Stopped at the limit: {e}")
            except (RuntimeError, ValueError, subprocess.TimeoutExpired) as e:
                notes.append(f"One answer failed and can be retried by running again: {str(e)[:300]}")
    print(json.dumps(report(a, ledger, chosen, notes), indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("trial", help="50 open questions, four setups")
    t.add_argument("--budget", type=float, required=True, help="most to spend in all, in US dollars at list price, restarts included")
    t.add_argument("--work", default="lme-work", help="folder for the data, hubs and results")
    t.add_argument("--questions", type=int, default=50)
    t.add_argument("--setups", default="nohistory,plain,originals,search")
    t.add_argument("--model", default="claude-opus-5-6")
    t.add_argument("--effort", default="medium")
    t.add_argument("--cap", type=float, default=2.0, help="most to spend on one answer")
    t.add_argument("--judge-cap", type=float, default=0.25)
    t.add_argument("--wiki-budget", type=float, default=40.0)
    t.add_argument("--weave-cap", type=float, default=8.0, help="most to spend on one weave")
    t.add_argument("--batch", type=int, default=10, help="sessions per weave")
    t.add_argument("--parallel", type=int, default=4)
    t.add_argument("--timeout", type=int, default=3600)
    t.add_argument("--claude", default="claude")
    t.add_argument("--data", help="folder that already holds the benchmark's files")
    t.add_argument("--scorer", help="folder that already holds the benchmark's code")
    trial(ap.parse_args())


if __name__ == "__main__":
    main()
