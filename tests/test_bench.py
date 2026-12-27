"""Tests for bench/lme.py, the benchmark runner. A stand-in `claude` replaces the real one.

What is pinned here, because it spends the owner's money or decides what a score means:
  - nothing runs without an API key, and every call is in --bare mode, which never uses
    a plan login;
  - the spending limit holds: no call starts that could pass it;
  - answers never reach the working folder, and sealed questions are never run;
  - finished answers are kept, so a restart doesn't pay twice.

Stdlib only. Run: python -I -m unittest discover -s tests
"""
import json, os, stat, subprocess, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "bench", "lme.py")
FAKE = '''#!%s
import json, os, sys
log = os.environ["FAKE_LOG"]
with open(log, "a") as fh: fh.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "stdin": sys.stdin.read()}) + "\\n")
print(json.dumps({"result": "It is \\\\boxed{blue}", "total_cost_usd": float(os.environ.get("FAKE_COST", "0.5")),
                  "duration_ms": 1000, "usage": {"input_tokens": 10, "output_tokens": 5}, "subtype": "success"}))
'''
SCORER = '''
def extract_boxed_answer(t): return t.split("boxed{")[-1].split("}")[0]
def is_unknown(a): return a.lower() == "unknown"
def _call_chat_completion(**k): raise RuntimeError("must be replaced")
def eval_name(s): return s.split("|")[0]
def eval_from_spec(spec, prediction, answer, **k): return extract_boxed_answer(prediction) == answer
'''


@unittest.skipIf(os.name == "nt", "the stand-in claude is a POSIX script")
class BenchCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        t = self.tmp = self._tmp.name
        self.data, self.work, self.log = t + "/data", t + "/work", t + "/calls.jsonl"
        os.makedirs(self.data + "/haystacks")
        os.makedirs(t + "/scorer/evaluation")
        with open(t + "/scorer/evaluation/qa_eval_metrics.py", "w") as fh:
            fh.write(SCORER)
        qs = [{"id": f"q{i}", "domain": "web", "environment": "shop", "question_type": "static", "question": f"What colour is {i}?",
               "image": None, "answer": "blue" if i % 2 else "SECRETRED", "eval_function": "exact"} for i in range(12)]
        ts = [{"id": f"t{i}", "domain": "web", "environment": "shop", "goal": "g", "outcome": "success", "start_url": "u",
               "states": [{"state_index": "0", "url": "http://x", "action": "click(1)", "thought": "hm", "accessibility_tree": "button blue"}]}
              for i in range(3)]
        self.jsonl("questions.jsonl", qs)
        self.jsonl("trajectories.jsonl", ts)
        with open(self.data + "/haystacks/lme_v2_small.json", "w") as fh:
            json.dump({q["id"]: ["t0", "t1", "t2"] for q in qs}, fh)
        self.claude = t + "/claude"
        with open(self.claude, "w") as fh:
            fh.write(FAKE % sys.executable)
        os.chmod(self.claude, os.stat(self.claude).st_mode | stat.S_IEXEC)

    def tearDown(self):
        self._tmp.cleanup()

    def jsonl(self, name, rows):
        with open(os.path.join(self.data, name), "w") as fh:
            fh.write("\n".join(json.dumps(r) for r in rows))

    def run_trial(self, *args, key="test", cost="0.5"):
        env = dict(os.environ, FAKE_LOG=self.log, FAKE_COST=cost)
        env.pop("ANTHROPIC_API_KEY", None)
        if key:
            env["ANTHROPIC_API_KEY"] = key
        return subprocess.run([sys.executable, "-I", SCRIPT, "trial", "--data", self.data, "--work", self.work, "--claude", self.claude,
                               "--scorer", self.tmp + "/scorer", "--questions", "4", *args], capture_output=True, text=True, env=env)

    def calls(self):
        if not os.path.exists(self.log):
            return []
        with open(self.log) as fh:
            return [json.loads(s) for s in fh]

    def test_refuses_without_an_api_key(self):
        proc = self.run_trial("--budget", "50", key=None)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("ANTHROPIC_API_KEY", proc.stderr)
        self.assertEqual(self.calls(), [])

    def test_every_call_is_bare_and_scores_are_reported(self):
        proc = self.run_trial("--budget", "50", "--setups", "plain,originals,search")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertTrue(all("--bare" in c["argv"] for c in self.calls()))
        with open(self.work + "/report.json") as fh:
            rep = json.load(fh)
        self.assertEqual({s: r["answered"] for s, r in rep["setups"].items()}, {"plain": 4, "originals": 4, "search": 4})
        self.assertEqual(rep["spentUsd"], 6.0)

    def test_budget_is_never_passed(self):
        self.run_trial("--budget", "5", "--setups", "plain,originals,search", "--cap", "1", cost="1")
        with open(self.work + "/report.json") as fh:
            self.assertLessEqual(json.load(fh)["spentUsd"], 5)
        self.assertEqual(len(self.calls()), 5)

    def test_restart_does_not_pay_twice(self):
        self.run_trial("--budget", "50", "--setups", "plain")
        n = len(self.calls())
        self.run_trial("--budget", "50", "--setups", "plain")
        self.assertEqual(len(self.calls()), n)

    def test_answers_stay_out_of_the_working_folders_and_sealed_questions_are_not_run(self):
        self.run_trial("--budget", "50", "--setups", "plain,wiki")
        with open(self.work + "/split.json") as fh:
            split = json.load(fh)
        self.assertEqual(len(split["sealed"]), 6)
        self.assertFalse(set(split["trial"]) & set(split["sealed"]))
        prompts = " ".join(" ".join(c["argv"]) + c["stdin"] for c in self.calls())
        self.assertIn("What colour is", prompts)
        for q in split["sealed"]:
            self.assertNotIn(f"colour is {q[1:]}?", prompts)
        for cwd in {c["cwd"] for c in self.calls()}:
            for dp, _, fn in os.walk(cwd):
                for f in fn:
                    with open(os.path.join(dp, f), errors="replace") as fh:
                        self.assertNotIn("SECRETRED", fh.read())


if __name__ == "__main__":
    unittest.main()
