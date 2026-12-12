#!/usr/bin/env python3
# test-sidecar-seek.py — Measures how far off an audio sidecar is after a seek (what Jellyfin does on rewind/resume/
# bitrate change). Decodes a few seconds at time T two ways: (a) fast seek "-ss T -i file" like Jellyfin, (b) exact,
# reading from the start. Cross-correlates them and prints the offset in ms. 0 ms = seeking is accurate.
# Usage: python3 scripts/test-sidecar-seek.py <audio file> [seconds ...]   (default: 600 1800 3600 5400)
# Requires: ffmpeg, numpy (uv pip, or any python with numpy).
#
# Gotchas:
#   - Raw ADTS .aac has no index/timestamps; ffmpeg's seek there is a bitrate estimate. MP4/M4A seeks exactly.
import subprocess, sys
import numpy as np

SR = 8000
def pcm(args):
    out = subprocess.run(["ffmpeg", "-v", "error"] + args + ["-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True).stdout
    return np.frombuffer(out, dtype=np.int16).astype(np.float32)

f = sys.argv[1]
times = [float(t) for t in sys.argv[2:]] or [600, 1800, 3600, 5400]
for t in times:
    seek = pcm(["-ss", str(t), "-i", f, "-t", "8"])                       # like Jellyfin: input seek
    exact = pcm(["-i", f, "-ss", str(t - 4), "-t", "16"])                 # decode from start, 4 s margin each side
    if len(seek) < SR * 4 or len(exact) < SR * 12:
        print("%6.0fs: past the end" % t); continue
    c = np.correlate(exact, seek[:SR * 6], mode="valid")
    lag = int(np.argmax(c)) - SR * 4                                       # 0 = seek landed exactly on t
    print("%6.0fs: seek lands %+5d ms off" % (t, round(lag * 1000 / SR)))
