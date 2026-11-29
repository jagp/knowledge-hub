"""Transcribe a recording with word timestamps (faster-whisper).

Usage: python -I transcribe.py <audio or video> <out.asr.jsonl> [--model large-v3] [--cpu] [--language en]
Writes one JSON object per segment: {start, end, text, words: [[start, end, word, prob], ...]}.
"""
import argparse, glob, json, os, site

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("out")
ap.add_argument("--model", default="large-v3")
ap.add_argument("--cpu", action="store_true", help="no CUDA: run int8 on CPU (slow)")
ap.add_argument("--language", default="en")
a = ap.parse_args()

if not a.cpu and hasattr(os, "add_dll_directory"):  # Windows: CUDA DLLs shipped in nvidia-* wheels
    for sp in site.getsitepackages():
        for d in glob.glob(os.path.join(sp, "nvidia", "*", "bin")):
            os.add_dll_directory(d); os.environ["PATH"] = d + os.pathsep + os.environ["PATH"]
from faster_whisper import WhisperModel

m = WhisperModel(a.model, device="cpu" if a.cpu else "cuda", compute_type="int8" if a.cpu else "float16")
segs, info = m.transcribe(a.src, language=a.language, word_timestamps=True, vad_filter=True, beam_size=5,
                          condition_on_previous_text=False)
print("duration", info.duration, flush=True)
with open(a.out, "w", encoding="utf-8") as f:
    for s in segs:
        f.write(json.dumps({"start": s.start, "end": s.end, "text": s.text,
                            "words": [[w.start, w.end, w.word, w.probability] for w in s.words]}) + "\n")
        f.flush()
print("done", flush=True)
