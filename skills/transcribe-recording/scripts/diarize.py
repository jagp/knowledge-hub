"""Two-speaker diarization: ECAPA embeddings + loudness on 1.5 s windows; words assigned by time.

Usage: python -I diarize.py <audio> <asr.jsonl> <out.words.jsonl> --near "<name>" --far "<name>" [--work DIR]
--near is the speaker closest to the microphone (the louder cluster); --far is the other.
Prints a cue report: if the loudness cue and the first-speaker cue disagree, the
labels are a guess and must be checked by ear before anyone quotes them.
"""
import argparse, json, os
import numpy as np, torch
from faster_whisper import decode_audio
from speechbrain.inference.speaker import EncoderClassifier
from speechbrain.utils.fetching import LocalStrategy
from sklearn.cluster import AgglomerativeClustering
from sklearn.mixture import GaussianMixture

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("asr"); ap.add_argument("out")
ap.add_argument("--near", required=True); ap.add_argument("--far", required=True)
ap.add_argument("--work", default=".", help="cache folder for embeddings and the model")
a = ap.parse_args()

SR, WIN, HOP = 16000, 1.5, 0.5
audio = decode_audio(a.src, sampling_rate=SR)
segs = [json.loads(l) for l in open(a.asr, encoding="utf-8")]
words = [w for s in segs for w in s["words"]]
mask = np.zeros(int(len(audio) / SR / HOP) + 2, bool)  # speech mask from word spans
for w0, w1, *_ in words:
    mask[int(w0 / HOP):int(w1 / HOP) + 1] = True
starts = [i * HOP for i in range(len(mask)) if mask[i] and i * HOP + WIN <= len(audio) / SR]

cache = os.path.join(a.work, "emb.npz")
if os.path.exists(cache):
    z = np.load(cache); E, R = z["E"], z["R"]
else:
    enc = EncoderClassifier.from_hparams("speechbrain/spkrec-ecapa-voxceleb", savedir=os.path.join(a.work, "ecapa"),
                                         run_opts={"device": "cpu"}, local_strategy=LocalStrategy.COPY)
    embs, rms = [], []
    for b in range(0, len(starts), 64):
        chunk = [audio[int(t * SR):int((t + WIN) * SR)] for t in starts[b:b + 64]]
        with torch.no_grad():
            e = enc.encode_batch(torch.tensor(np.stack(chunk))).squeeze(1).numpy()
        embs.append(e); rms += [20 * np.log10(np.sqrt(np.mean(c ** 2)) + 1e-9) for c in chunk]
    E = np.concatenate(embs); E /= np.linalg.norm(E, axis=1, keepdims=True); R = np.array(rms)
    np.savez(cache, E=E, R=R)

lab = AgglomerativeClustering(2, metric="cosine", linkage="average").fit_predict(E)
if min(np.bincount(lab)) < 0.1 * len(lab):  # degenerate split -> GMM on embeddings
    lab = GaussianMixture(2, covariance_type="diag", random_state=0).fit_predict(E)
loud = [float(np.median(R[lab == k])) for k in (0, 1)]
near = int(np.argmax(loud))
print(json.dumps({"windows": len(lab), "share": np.bincount(lab).tolist(), "median_dB": loud,
                  "first_window_cluster": int(lab[0]), "near_cluster(louder)": near,
                  "cues_agree": int(lab[0]) == near}))
sm = lab.copy()  # smooth labels: majority over 5 windows
for i in range(len(lab)):
    sm[i] = np.bincount(lab[max(0, i - 2):i + 3], minlength=2).argmax()
centers = np.array(starts) + WIN / 2


def speaker(t):
    return a.near if sm[np.argmin(np.abs(centers - t))] == near else a.far


json.dump({"centers": centers.tolist(), "labels": sm.tolist(), "raw": lab.tolist(), "dB": R.tolist(), "near": near},
          open(a.out + ".windows.json", "w"))
with open(a.out, "w", encoding="utf-8") as f:
    for w0, w1, txt, p in words:
        f.write(json.dumps([w0, w1, txt, speaker((w0 + w1) / 2)]) + "\n")
