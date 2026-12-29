"""Tests for bench/lme.py, the benchmark runner. A stand-in `claude` replaces the real one.

What is pinned here, because it spends the owner's money or decides what a score means:
  - nothing runs without an API key, and every call is in --bare mode, which never uses
    a plan login;
  - the spending limit holds: no call starts that could pass it;
  - answers never reach the working folder, and sealed questions are never run;
  - finished answers are kept, so a restart doesn't pay twice.

Stdlib only. Run: python -I -m unittest discover -s tests
"""
import json, os, signal, stat, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "bench", "lme.py")
FAKE = '''#!%s
import json, os, sys
log, said = os.environ["FAKE_LOG"], sys.stdin.read()
with open(log, "a") as fh: fh.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(), "stdin": said}) + "\\n")
if "weave-into-hub" in said and not os.environ.get("FAKE_NO_PAGES"):
    with open("wiki/page.md", "w") as fh: fh.write("# Page")
import time
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
print(json.dumps({"permission_denials": [{"tool_name": "Bash"}], "result": "It is \\\\boxed{blue}", "total_cost_usd": float(os.environ.get("FAKE_COST", "0.5")),
                  "duration_ms": 1000, "usage": {"input_tokens": 10, "output_tokens": 5}, "subtype": "success"}))
'''
SCORER = '''
def extract_boxed_answer(t): return t.split("boxed{")[-1].split("}")[0]
def is_unknown(a): return a.lower() == "unknown"
def _call_chat_completion(**k): raise RuntimeError("must be replaced")
import os
def eval_name(s): return s.split("|")[0]
def eval_from_spec(spec, prediction, answer, **k):
    if os.environ.get("FAKE_BAD_GRADE"): raise ValueError("unreadable grade")
    return extract_boxed_answer(prediction) == answer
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

    def run_trial(self, *args, key="test", cost="0.5", **extra):
        env = self.env(key, cost, extra)
        return subprocess.run(self.command(*args), capture_output=True, text=True, env=env)

    def env(self, key="test", cost="0.5", extra=()):
        env = dict(os.environ, FAKE_LOG=self.log, FAKE_COST=cost, **dict(extra))
        env.pop("ANTHROPIC_API_KEY", None)
        if key:
            env["ANTHROPIC_API_KEY"] = key
        return env

    def command(self, *args):
        return [sys.executable, "-I", SCRIPT, "trial", "--data", self.data, "--work", self.work, "--claude", self.claude,
                               "--scorer", self.tmp + "/scorer", "--questions", "4", *args]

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

    def test_a_call_waits_for_those_in_flight_instead_of_being_dropped(self):
        self.run_trial("--budget", "4", "--setups", "plain", "--cap", "2", "--parallel", "4", FAKE_SLEEP="0.2")
        self.assertEqual(len(self.calls()), 4)

    def test_hub_setups_get_a_copy_of_the_plugin_not_the_checkout(self):
        self.run_trial("--budget", "50", "--setups", "originals")
        for c in self.calls():
            given = c["argv"][c["argv"].index("--add-dir") + 1]
            self.assertEqual(os.path.realpath(given), os.path.realpath(self.work + "/plugin"))
            self.assertNotIn("Read", c["argv"][c["argv"].index("--allowedTools") + 1])  # an allowed Read reaches any path

    def test_nohistory_gets_no_files_and_no_shell(self):
        self.run_trial("--budget", "50", "--setups", "nohistory")
        for c in self.calls():
            self.assertEqual(os.listdir(c["cwd"]), [])
            self.assertEqual(c["argv"][c["argv"].index("--tools") + 1], "Read")
            self.assertNotIn("raw/", c["stdin"])

    def test_tool_calls_that_ran_are_logged_and_refused_ones_are_not(self):
        sys.path.insert(0, os.path.dirname(SCRIPT))
        import lme
        use = lambda i, path: {"type": "tool_use", "id": i, "name": "Read", "input": {"file_path": path}}
        events = [{"type": "system", "message": "plain text"}, {"type": "assistant", "message": {"content": [use("a", "raw/x"), use("b", "../questions.jsonl")]}},
                  {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "b", "is_error": True}]}},
                  {"type": "user", "message": {"content": "text"}}, {"type": "result"}]
        self.assertEqual(lme.tool_calls(events), ["Read: raw/x"])

    def test_restart_does_not_pay_twice(self):
        self.run_trial("--budget", "50", "--setups", "plain")
        n = len(self.calls())
        self.run_trial("--budget", "50", "--setups", "plain")
        self.assertEqual(len(self.calls()), n)

    def test_ctrl_c_starts_no_more_calls_and_still_reports(self):
        proc = subprocess.Popen(self.command("--budget", "50", "--setups", "plain,originals", "--parallel", "1"), text=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=self.env(extra={"FAKE_SLEEP": "2"}), start_new_session=True)
        while not self.calls():
            self.assertIsNone(proc.poll())
            time.sleep(0.05)
        os.killpg(proc.pid, signal.SIGINT)
        out, err = proc.communicate(timeout=30)
        self.assertLessEqual(len(self.calls()), 2)
        self.assertIn("Stopped by you", json.loads(out)["notes"][0], err)

    def test_a_failed_grading_does_not_buy_the_answer_again(self):
        self.run_trial("--budget", "50", "--setups", "plain", FAKE_BAD_GRADE="1")
        self.assertEqual(len(self.calls()), 4)
        self.run_trial("--budget", "50", "--setups", "plain")
        self.assertEqual(len(self.calls()), 4)
        with open(self.work + "/report.json") as fh:
            self.assertEqual(json.load(fh)["setups"]["plain"]["answered"], 4)

    def test_progress_and_refused_tool_calls_are_shown(self):
        proc = self.run_trial("--budget", "50", "--setups", "plain")
        self.assertIn("4/4", proc.stderr)
        with open(self.work + "/report.json") as fh:
            self.assertEqual(json.load(fh)["setups"]["plain"]["refusedToolCalls"], 4)

    def test_plain_gets_a_shell_too_and_hub_setups_start_the_skill(self):
        self.run_trial("--budget", "50", "--setups", "plain,search")
        for c in self.calls():
            hub = "--plugin-dir" in c["argv"]
            self.assertIn("Loops, awk, scripts", c["stdin"])  # every setup is told the same shell rules
            self.assertEqual(c["argv"][c["argv"].index("--tools") + 1], "Read,Bash")
            self.assertEqual(c["stdin"].startswith("/knowledge-hub:query-the-hub"), hub)

    def test_answers_from_an_older_protocol_are_ignored_but_their_cost_counts(self):
        os.makedirs(self.work)
        with open(self.work + "/answers.jsonl", "w") as fh:
            fh.write(json.dumps({"setup": "plain", "id": "q1", "correct": True, "usd": 1, "seconds": 1, "refused": 3}) + "\n")
        with open(self.work + "/spending.jsonl", "w") as fh:
            fh.write(json.dumps({"what": "answer:plain", "usd": 1}) + "\n")
        self.run_trial("--budget", "50", "--setups", "plain")
        with open(self.work + "/report.json") as fh:
            rep = json.load(fh)
        self.assertEqual((rep["setups"]["plain"]["answered"], rep["spentUsd"]), (4, 3.0))

    def test_a_wiki_build_that_writes_nothing_stops_at_once(self):
        self.run_trial("--budget", "50", "--setups", "wiki", "--batch", "1", FAKE_NO_PAGES="1")
        self.assertEqual(len(self.calls()), 1)
        with open(self.work + "/report.json") as fh:
            self.assertIn("no page was written", json.load(fh)["notes"][0])

    def test_the_wiki_setup_runs_after_every_session_is_woven(self):
        self.run_trial("--budget", "50", "--setups", "wiki", "--batch", "1")
        self.assertEqual(sum("weave-into-hub" in c["stdin"] for c in self.calls()), 3)
        with open(self.work + "/report.json") as fh:
            self.assertEqual(json.load(fh)["setups"]["wiki"]["answered"], 4)

    def test_a_small_first_run_is_reused_by_the_full_one(self):
        self.run_trial("--budget", "5", "--setups", "plain", "--questions", "2")
        self.run_trial("--budget", "50", "--setups", "plain")
        self.assertEqual(len(self.calls()), 4)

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
