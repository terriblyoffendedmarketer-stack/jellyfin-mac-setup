#!/usr/bin/env python3
# loudness_estimate.py — Fast estimate of a film's dialogue-scale loudness (LUFS) from ~10 short samples, used to set
# a pre-gain so the "Cinema Dialogue" compressor treats every film the same (films arrive between ~-27 and -12 LUFS).
# A full-film loudnorm pass would read the whole file over USB again (~1 min/film); 10 x 15 s samples take ~10-20 s.
# Usage: python3 scripts/loudness_estimate.py <video> [audio stream index]   -> prints LUFS
# Requires: ffmpeg/ffprobe.
#
# Gotchas:
#   - Some mkv files carry no duration (ffprobe says N/A); duration() then times the audio track (stream copy).
#   - Samples skip the first/last 8% (logos, credits). Median of per-sample integrated loudness, gated at -50 LUFS,
#     so a silent sample can't drag it down.
import re, subprocess, sys


def duration(f):
    """Header duration; files without one (e.g. Bilibili 'XCoder' mkv: duration N/A) are timed by reading the first
    audio track's packets to the end (stream copy, a few seconds)."""
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                         capture_output=True, text=True, errors="replace").stdout.strip()
    try:
        return float(out)
    except ValueError:
        pass
    prog = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-map", "0:a:0", "-c", "copy", "-f", "null", "-",
                           "-progress", "pipe:1"], capture_output=True, text=True, errors="replace").stdout
    m = re.findall(r"out_time_us=(\d+)", prog)
    return int(m[-1]) / 1e6 if m else 0.0


def estimate(f, a=0, n=10, length=15):
    d = duration(f)
    vals = []
    for k in range(n):
        t = d * (0.08 + 0.84 * k / (n - 1))
        err = subprocess.run(["ffmpeg", "-nostats", "-v", "info", "-ss", "%.1f" % t, "-i", f, "-map", "0:a:%d" % a,
                              "-t", str(length), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, errors="replace").stderr
        m = re.findall(r"I:\s*(-?[\d.]+) LUFS", err)
        if m and float(m[-1]) > -50:
            vals.append(float(m[-1]))
    vals.sort()
    return vals[len(vals) // 2] if vals else -24.0


if __name__ == "__main__":
    print("%.1f" % estimate(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0))
