#!/usr/bin/env python3
# find-burned-subs.py — Finds films whose subtitles are burned into the picture (hard-coded), so they need no .srt.
#   Grabs 16 frames spread over the middle of each film, reads text in them with Apple Vision (ocr-text-boxes),
#   and counts frames with subtitle-like text: in the lower part of the picture, roughly centred, real words, and
#   CHANGING from frame to frame (a fixed logo or watermark repeats the same text, subtitles don't).
# Usage: python3 scripts/find-burned-subs.py [root ...]        (default: every Movies folder on the drive)
#        python3 scripts/find-burned-subs.py --one "<film>"     (prints what it read, for checking)
# Results: /Volumes/Backup Plus/.embed-holding/burned-subs.tsv (resumable). Verdict BURNED-IN if >= 5 of 16 frames
#   have subtitle-like text with >= 4 different texts; MAYBE at 3-4 frames.
# Requires: ffmpeg; ~/.local/bin/ocr-text-boxes (swiftc -O scripts/ocr-text-boxes.swift -o ~/.local/bin/ocr-text-boxes).
# Gotchas:
# - REPORT ONLY. Never delete a subtitle file because of it: films with a foreign-language scene often have only
#   THOSE lines burned in, and the full .srt is still needed. Run it on the films whose subtitles are unresolved,
#   not the whole library (the first run scanned 600+ films for no reason).
# - Frames land on dialogue only part of the time, so a burned-in film shows text in roughly a third to half of them.
# - Opening/closing credits are text too: sample 12%..88% of the runtime, never the ends.
import os, re, subprocess, sys, tempfile

OCR = os.path.expanduser("~/.local/bin/ocr-text-boxes")
OUT = "/Volumes/Backup Plus/.embed-holding/burned-subs.tsv"
ROOT = "/Volumes/Backup Plus/All Movies"
VIDEO = (".mkv", ".mp4", ".m4v", ".avi", ".mov")
N = 16


def films(roots):
    for root in roots:
        for dp, dn, fn in os.walk(root):
            dn[:] = sorted(d for d in dn if not d.startswith(".") and d.lower() not in ("extras", "featurettes", "sample"))
            for f in sorted(fn):
                if not f.startswith(".") and f.lower().endswith(VIDEO) and "sample" not in f.lower() and "trailer" not in f.lower():
                    yield os.path.join(dp, f)


def check(film):
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", film],
                               capture_output=True, text=True).stdout.strip() or 0)
    if dur < 600:
        return "SKIPPED", 0, 0, "shorter than 10 min"
    with tempfile.TemporaryDirectory() as tmp:
        imgs = []
        for k in range(N):
            t = dur * (0.12 + 0.76 * k / (N - 1))
            p = os.path.join(tmp, "f%02d.jpg" % k)
            subprocess.run(["ffmpeg", "-v", "error", "-ss", "%.1f" % t, "-i", film, "-frames:v", "1", "-vf", "scale=1280:-2", "-q:v", "3", p])
            if os.path.exists(p):
                imgs.append(p)
        lines = subprocess.run([OCR] + imgs, capture_output=True, text=True, timeout=600).stdout.splitlines()
    per = {}
    for l in lines:
        p, x, y, w, text = (l.split("\t") + [""] * 5)[:5]
        words = re.findall(r"[A-Za-z]{2,}", text)
        if float(y) >= 0.62 and 0.2 <= float(x) <= 0.8 and len(words) >= 2:
            per.setdefault(p, []).append(text.strip())
    texts = {" ".join(v).lower() for v in per.values()}
    n, distinct = len(per), len(texts)
    verdict = "BURNED-IN" if n >= 5 and distinct >= 4 else "MAYBE" if n >= 3 and distinct >= 3 else "NO"
    sample = " | ".join(list(dict.fromkeys(" ".join(v) for v in per.values()))[:3])
    return verdict, n, distinct, sample[:200]


def main():
    if "--one" in sys.argv:
        print(check(sys.argv[sys.argv.index("--one") + 1])); return
    roots = sys.argv[1:] or [ROOT]
    done = set()
    if os.path.exists(OUT):
        done = {l.split("\t")[1] for l in open(OUT, encoding="utf-8") if "\t" in l}
    todo = [f for f in films(roots) if f not in done]
    print("%d films to check" % len(todo), flush=True)
    for i, f in enumerate(todo, 1):
        if not os.path.isdir(ROOT):
            sys.exit("drive gone; rerun to resume")
        try:
            v, n, d, s = check(f)
        except Exception as e:
            v, n, d, s = "ERROR", 0, 0, str(e)[:150]
        with open(OUT, "a", encoding="utf-8") as fh:
            fh.write("%s\t%s\t%d\t%d\t%s\n" % (v, f, n, d, s))
        if v != "NO":
            print("[%d/%d] %s | %s (%d frames, %d texts) %s" % (i, len(todo), os.path.relpath(f, ROOT), v, n, d, s), flush=True)
    print("done", flush=True)


if __name__ == "__main__":
    main()
