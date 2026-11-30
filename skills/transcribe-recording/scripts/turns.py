"""Collapse a transcript into readable turns, with a provenance header.

Usage:
  python -I turns.py <words.jsonl | asr.jsonl> <out.md> --header "<first line>"

words.jsonl (from diarize.py) holds [start, end, word, speaker] rows and gives
speaker-labelled turns. asr.jsonl (from transcribe.py) holds segment objects
and gives unlabelled, timestamped paragraphs.
"""
import argparse, json

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("out")
ap.add_argument("--header", required=True, help="source recording, model, and how speakers were labelled")
a = ap.parse_args()


def hms(t):
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}"


rows = [json.loads(l) for l in open(a.src, encoding="utf-8") if l.strip()]
if rows and isinstance(rows[0], dict):  # unlabelled segments
    out = [f"[{hms(r['start'])}] {r['text'].strip()}" for r in rows]
else:
    turns = []
    for w0, w1, txt, spk in rows:
        if turns and turns[-1][0] == spk:
            turns[-1][2] = w1; turns[-1][3].append(txt)
        else:
            turns.append([spk, w0, w1, [txt]])
    out = [f"[{hms(s)}] **{spk}:** {''.join(ws).strip()}" for spk, s, e, ws in turns]
open(a.out, "w", encoding="utf-8").write(f"*{a.header}*\n\n" + "\n\n".join(out) + "\n")
print(len(out), "turns")
