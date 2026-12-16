#!/usr/bin/env python3
# check-sub-timing.py — Line-by-line timing check of a subtitle file: for sample stretches of the film, Whisper hears
# the words with their exact start times; each subtitle line is matched to where its first words are heard, and the
# gap (subtitle start minus speech start) is reported. Independent of the speech detector the sync used.
#
# Usage: ~/.dictation/.venv/bin/python -I scripts/check-sub-timing.py <film-or-audio> <subs.srt> [<subs2.srt> ...]
#        Env CLIPS="600,1800,3000,4200,5400" (start seconds, 120 s each) to choose the stretches.
# Requires: ffmpeg; mlx_whisper + local mlx-community/whisper-medium-mlx (the ~/.dictation venv, read-only).
#
# Reading the result: "late +0.30" = the line appears 0.3 s after the speech starts. Whisper's own word timing is
# good to ~0.1-0.2 s, so medians under ~0.2 s and 90%+ within 0.3 s mean the file is as tight as can be measured.
# Gotchas:
# - Only lines whose first 2 words are clearly heard within +-4 s count; short "Yes."/"No." lines are skipped.
# - Use the voice-only track (work/<film>/voice.*) when there is one: music under speech smears Whisper's timing.
import os, re, statistics, subprocess, sys, tempfile

CLIPS = [int(x) for x in os.environ.get("CLIPS", "600,1800,3000,4200,5400").split(",")]
LEN = 120


def parse(p):
    out = []
    for blk in re.split(r"\n\s*\n", open(p, encoding="utf-8", errors="replace").read().replace("\r", "").strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->", blk)
        if m:
            g = [int(x) for x in m.groups()]
            text = " ".join(blk[m.end():].split("\n")[1:])
            out.append((g[0]*3600+g[1]*60+g[2]+g[3]/1000, text))
    return out


def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower().replace("’", "'"))


def heard_words(src, tmp):
    import mlx_whisper
    words = []
    for t in CLIPS:
        wav = os.path.join(tmp, "c%d.wav" % t)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-t", str(LEN), "-i", src, "-map", "0:a:0",
                        "-ac", "1", "-ar", "16000", wav], check=True)
        r = mlx_whisper.transcribe(wav, path_or_hf_repo="mlx-community/whisper-medium-mlx", language="en",
                                   word_timestamps=True, condition_on_previous_text=False)
        for seg in r["segments"]:
            for w in seg.get("words", []):
                n = norm(w["word"])
                if n:
                    words.append((t + w["start"], n))
    return words


def check(words, srt):
    deltas = []
    for start, text in parse(srt):
        if not any(t <= start < t + LEN - 5 for t in CLIPS):
            continue
        toks = [norm(x) for x in re.sub(r"<[^>]+>|^-\s*", "", text).split()]
        toks = [x for x in toks if x]
        if len(toks) < 2 or len(toks[0]) + len(toks[1]) < 5:
            continue
        cands = [k for k, (ts, w) in enumerate(words[:-1]) if abs(ts - start) <= 4 and w == toks[0] and words[k+1][1] == toks[1]]
        if len(cands) == 1:
            deltas.append(start - words[cands[0]][0])
            if os.environ.get("SHOW") and abs(deltas[-1]) > 0.3:
                print("   %+.2f s  at %d:%02d  %s" % (deltas[-1], start // 60, start % 60, text[:60]))
    if not deltas:
        return "no lines matched"
    a = [abs(d) for d in deltas]
    return ("%d lines | median gap %+.2f s | median |gap| %.2f s | within 0.2 s: %d%% | within 0.3 s: %d%% | within 0.5 s: %d%% | worst %+.2f s"
            % (len(deltas), statistics.median(deltas), statistics.median(a), 100 * sum(x <= 0.2 for x in a) / len(a),
               100 * sum(x <= 0.3 for x in a) / len(a), 100 * sum(x <= 0.5 for x in a) / len(a), max(deltas, key=abs)))


def main():
    src, subs = sys.argv[1], sys.argv[2:]
    with tempfile.TemporaryDirectory() as tmp:
        words = heard_words(src, tmp)
        for s in subs:
            print("%-50s %s" % (os.path.basename(s)[-50:], check(words, s)))


if __name__ == "__main__":
    main()
