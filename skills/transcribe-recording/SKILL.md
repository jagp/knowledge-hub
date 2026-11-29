---
name: transcribe-recording
description: Use when a knowledge hub has an audio or video recording (meeting, call, voice memo) that needs a text transcript or speaker labels — "transcribe this recording", "who said what in this call", "label the speakers", "the transcript has no speaker labels". Produces a derived, speaker-labelled transcript beside the hub's extractions; the recording itself stays untouched in raw/.
argument-hint: "[--hub <path>] <raw/… recording> [--speakers \"Near Name\" \"Far Name\"]  (maps to diarize --near / --far)"
---

# Transcribe Recording

This skill makes a recording quotable. It transcribes the audio with word timestamps,
optionally labels two speakers, and collapses the result into readable turns.

**First:** read `../../references/hub-profile.md`, locate the hub, and read its profile
`## Recordings` section. That section has the default speaker names and says where
transcripts land. A transcript is derived, so it goes to
`<layers.extractions>/<topic>/` and not into raw/. The exception is when the profile says
a verbatim transcript is filed as raw through `add-new-resource`.

## Requirements (check before starting)

- Python with `faster-whisper`. Diarization also needs `speechbrain`, `torch`,
  `scikit-learn` and `numpy`.
- A CUDA GPU makes `large-v3` practical. `--cpu` works but is slow, so offer a smaller
  `--model` (for example `medium`) for long files.
- If a package is missing, say which one and ask before installing anything.

## The pass

`<this skill>` is this skill's base directory. Work in a scratch folder, never beside
the source.

1. **Transcribe:**
   `python -I "<this skill>/scripts/transcribe.py" "<recording>" <work>/asr.jsonl`
2. **Diarize** (two speakers only):
   `python -I "<this skill>/scripts/diarize.py" "<recording>" <work>/asr.jsonl <work>/words.jsonl --near "<speaker nearest the mic>" --far "<other speaker>" --work <work>`
   - It prints a cue report. If `cues_agree` is false, the loudness cue and the
     first-speaker cue disagree, so the labels are a guess. Say so, and have the owner
     confirm by ear before any quote is attributed.
   - For one speaker, or three or more, skip this step: step 3 then reads `asr.jsonl`
     and writes an unlabelled transcript.
3. **Turns:** `python -I "<this skill>/scripts/turns.py" <work>/words.jsonl "<extractions>/<topic>/<recording name> - transcript.md" --header "Machine transcript of raw/…/<recording>; model large-v3; speakers labelled by diarize.py (two-cue check: agree|disagree)"`.
   Pass `<work>/asr.jsonl` instead when you skipped step 2, and say "speakers not
   labelled" in the header.
4. **Label it honestly.** The `--header` line names the source recording, the model,
   and whether speakers were labelled by machine. A machine-labelled transcript is
   evidence *(inference)* for attribution, never confirmation. Only the owner confirms
   who said what.
5. **Hand off:** pass the transcript path to `weave-into-hub`, or to `build-contact-log`
   if the recording is a contact.

## Rules

- The recording in raw/ is read-only. Hash it before and after.
- Client recordings stay local. Never upload audio or transcripts to an external
  service unless the profile allows it.
- Quotes taken from a machine transcript are checked against the audio when the wording
  matters.
