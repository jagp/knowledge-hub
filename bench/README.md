# Benchmark: LongMemEval-V2

`lme.py` answers questions about long histories several ways with the same Claude model:
no files at all (a control), plain Claude over the originals, the hub over the originals,
the hub with a wiki, and the originals with search. The wiki is off unless `--setups`
names it. It is a development tool; no skill uses it.

Start small. This spends at most $8, and the full run reuses what it answers:

```bash
python -I bench/lme.py trial --budget 8 --questions 2 --setups plain,originals,search
```

Then the full trial. The limit is for everything spent so far, the small run included:

```bash
python -I bench/lme.py trial --budget 80
```

Ctrl+C stops it: nothing queued starts, and the same command carries on later.

It needs Claude Code, Python 3.10 or later, about 3 GB of disk, and a Claude Console key in
`ANTHROPIC_API_KEY`. The limit covers everything, including grading, building the wiki,
and restarts. Results go to `lme-work/report.json`.

## Results so far

First run, 29 December 2026, 50 web questions, small size. **Not confirmed:** in that
version a run could have opened the answer file, and tool calls weren't logged. Nothing
suggests one did.

| Setup | Right | Cost per answer |
|---|---|---|
| Plain Claude | 47 of 50 | $0.08 |
| Hub over the originals | 48 of 50 | $0.09 |
| Originals plus search | 46 of 50 | $0.10 |
| Hub with a wiki | not run: the build wrote no page | |

The three are tied. Plain Claude left 3 questions to win, and a real difference needs at
least 6 to 0, so this set can't show that any setup is better.

## Reading it

- **What it reads:** 50 open questions about the web sites, on the small size. Page text
  only, no page screenshots.
- **What the scores mean:** they compare the four setups. They can't be set against
  published scores, which use Qwen3.5-9B to answer and gpt-5.2 to grade.
- **Sealed questions:** half of each question type is sealed and never run.
  `lme-work/split.json` lists the ids. Both halves share histories, because in this
  benchmark every question in a domain does.

The benchmark's data and code are Apache-2.0 and are downloaded, not copied here.
