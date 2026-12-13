#!/usr/bin/env python3
# find-dynamic-scene.py — Finds the 45 s stretch of a film with the biggest jump from talking-level to loud
# (for before/after listening clips of the Cinema Dialogue mix).
# Usage: python3 scripts/find-dynamic-scene.py <video> [audio index] [window s]  -> prints "<start seconds> <jump dB>"
# Requires: ffmpeg. Reads the whole audio track once (~1 min per film from the USB drive).
#
# Gotchas:
#   - Uses ebur128 short-term loudness (3 s) from ffmpeg's per-100 ms log lines; momentary is too jumpy.
#   - Skips the first/last 5 min (logos, credits) and windows without speech-level sound (median < -40 LUFS).
import re, subprocess, sys

f = sys.argv[1]; a = int(sys.argv[2]) if len(sys.argv) > 2 else 0; win = int(sys.argv[3]) if len(sys.argv) > 3 else 45
err = subprocess.run(["ffmpeg", "-nostats", "-i", f, "-map", "0:a:%d" % a, "-af", "ebur128", "-f", "null", "-"],
                     capture_output=True, text=True).stderr
pts = [(float(t), float(s)) for t, s in re.findall(r"t:\s*([\d.]+)\s+TARGET.*?S:\s*(-?[\d.]+)", err)]
sec = {}
for t, s in pts:
    sec.setdefault(int(t), s)
times = sorted(sec); end = times[-1]
best = (0, 0)
for st in range(300, int(end) - 300 - win, 5):
    vals = sorted(sec.get(x, -70) for x in range(st, st + win))
    med, top = vals[len(vals) // 2], vals[-2]
    if med < -40:
        continue
    # loud part must come after some talking: prefer windows whose loud peak is in the second half
    peak_t = max(range(st, st + win), key=lambda x: sec.get(x, -70))
    if peak_t - st < win * 0.4:
        continue
    if top - med > best[1]:
        best = (st, top - med)
print(best[0], "%.1f" % best[1])
