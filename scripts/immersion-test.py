#!/usr/bin/env python3
# immersion-test.py — Measures what the compressor sidecar ("Normalized Stereo") does to a film's sound compared with
# the original track, on the things that make a film feel big: dynamics, impact, bass, and space.
# Takes 3 excerpts (at 25/50/75% of the film, 4 min each) and reports, original vs sidecar:
#   LRA        loudness range (EBU R128, LU): how far quiet scenes are from loud ones
#   Peak-RMS   crest factor (dB, 50 ms windows, 99th pct): how hard sudden hits (gunshots, doors, music) punch
#   Bass       share of energy below 120 Hz, % (original includes the LFE/subwoofer channel)
#   Space      share of energy NOT in the dialogue/centre: surrounds + sides for 5.1; side/(mid+side) for stereo, %
# Result 2026-12-12 (The Wailing, New World, Mother, Sea Fog; 12 excerpts): bass -26%, space -25%, loudness range
#   -15%, punch unchanged. Not placebo: the 5.1->stereo pan (LFE x0.25, surrounds x0.5) costs most of it.
# Usage: <python with numpy> scripts/immersion-test.py <video file> <sidecar .aac> [more pairs...]
# Requires: ffmpeg, numpy (e.g. ~/Documents/Claude Code/Automatic-subtitle-sync/.venv/bin/python).
#
# Gotchas:
#   - Read excerpts with input -ss (fast) on both files; the sidecar seeks accurately (tested with test-sidecar-seek.py).
#   - The original is measured as its own channels (6), the sidecar as stereo. "Space" is therefore a proxy, not equal.
import re, subprocess, sys
import numpy as np

SR = 48000
LEN = 240


def duration(f):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                         capture_output=True, text=True).stdout.strip()
    return float(out)


def read(f, start, ch):
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-i", f, "-map", "0:a:0", "-t", str(LEN),
                          "-ac", str(ch), "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32).reshape(-1, ch)


def ebur(f, start):
    err = subprocess.run(["ffmpeg", "-nostats", "-ss", str(start), "-i", f, "-map", "0:a:0", "-t", str(LEN),
                          "-af", "ebur128=framelog=verbose", "-f", "null", "-"], capture_output=True, text=True).stderr
    lra = re.findall(r"LRA:\s*(-?[\d.]+) LU", err)
    return float(lra[-1]) if lra else float("nan")


def crest(mono):
    w = SR // 20
    n = len(mono) // w
    blocks = mono[: n * w].reshape(n, w)
    rms = np.sqrt((blocks ** 2).mean(1)) + 1e-9
    peak = np.abs(blocks).max(1)
    loud = rms > np.percentile(rms, 30)          # ignore near-silence
    return float(np.percentile(20 * np.log10(peak[loud] / rms[loud]), 99))


def bass_share(x):
    spec = np.abs(np.fft.rfft(x, axis=0)) ** 2
    freqs = np.fft.rfftfreq(len(x), 1 / SR)
    return float(spec[freqs < 120].sum() / spec.sum() * 100)


def analyse(f, start, original):
    if original:
        a = read(f, start, 6)                                          # FL FR FC LFE BL BR (ffmpeg 5.1 order)
        mono = a.sum(1)
        energy = (a ** 2).sum(0)
        space = (energy[4] + energy[5]) / energy.sum() * 100
    else:
        a = read(f, start, 2)
        mono = a.sum(1)
        mid, side = (a[:, 0] + a[:, 1]) / 2, (a[:, 0] - a[:, 1]) / 2
        space = (side ** 2).sum() / ((mid ** 2).sum() + (side ** 2).sum()) * 100
    lra = ebur(f, start)
    # bass on a 60 s slice (FFT of 4 min x 6 ch is heavy and not needed)
    return dict(lra=lra, crest=crest(mono), bass=bass_share(mono[: SR * 60]), space=space)


def main(pairs):
    rows = []
    for video, side in pairs:
        d = duration(video)
        name = video.rsplit("/", 1)[-1][:38]
        for frac in (0.25, 0.5, 0.75):
            s = int(d * frac)
            o, n = analyse(video, s, True), analyse(side, s, False)
            rows.append((name, frac, o, n))
            print("%-38s @%2d%%  LRA %4.1f→%4.1f  Peak-RMS %4.1f→%4.1f  Bass %4.1f→%4.1f%%  Space %4.1f→%4.1f%%" % (
                name, frac * 100, o["lra"], n["lra"], o["crest"], n["crest"], o["bass"], n["bass"],
                o["space"], n["space"]), flush=True)
    print("\nAVERAGE (original → sidecar):")
    for k, label in (("lra", "Loudness range LU"), ("crest", "Peak-RMS dB"),
                     ("bass", "Bass <120Hz %"), ("space", "Space %")):
        o = np.nanmean([r[2][k] for r in rows]); n = np.nanmean([r[3][k] for r in rows])
        print("  %-18s %5.1f → %5.1f   (%+.0f%%)" % (label, o, n, (n - o) / o * 100 if o else 0))


if __name__ == "__main__":
    args = sys.argv[1:]
    main(list(zip(args[0::2], args[1::2])))
