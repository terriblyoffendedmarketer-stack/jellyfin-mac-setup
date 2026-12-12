#!/usr/bin/env python3
# mix-compare.py — Scores a candidate "Cinema Dialogue" 5.1 mix against the original 5.1 track and today's stereo
# sidecar, on 4-minute excerpts. Higher-is-closer-to-the-film metrics: bass share, surround share, loudness range.
# Bed metrics (5.1 only): the mix WITHOUT the centre channel. Bed bass/surround shares should match the original
#   (immersion kept); Bed-vs-Dlg dB should drop ~3 dB (dialogue clearer). Shares of the whole mix shift whenever the
#   centre is boosted, so judge immersion on the bed metrics.
# Dialogue proxy: centre-channel share of energy (the candidate boosts it) and integrated loudness.
# Stereo originals: Surround% = side (width) share, Centre% = mid share; compare original vs candidate only on
#   films of the same kind (run stereo and 5.1 films separately).
# Usage: <python with numpy> scripts/mix-compare.py "<5.1 mix>||<stereo mix>" <video> <sidecar> [<video> <sidecar> ...]
# Requires: ffmpeg, numpy.
#
# Gotchas:
#   - The candidate is rendered from the same excerpt of the original, so all three are time-aligned.
#   - Surround share is only defined for 5.1; the stereo sidecar shows "-" there (see immersion-test.py for its proxy).
import re, subprocess, sys
import numpy as np

SR, LEN = 48000, 240


def dur(f):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                                capture_output=True, text=True).stdout)


def pcm(cmd, ch):
    out = subprocess.run(cmd + ["-ac", str(ch), "-ar", str(SR), "-f", "f32le", "-"], capture_output=True).stdout
    return np.frombuffer(out, dtype=np.float32).reshape(-1, ch)


def lra_i(inp, pre=""):
    """inp = ffmpeg input args (-ss .. -i .. -map .. -t ..); pre = filter to apply before measuring."""
    err = subprocess.run(["ffmpeg", "-v", "info", "-nostats"] + inp + ["-af", pre + "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    lra = re.findall(r"LRA:\s*(-?[\d.]+) LU", err)
    i = re.findall(r"I:\s*(-?[\d.]+) LUFS", err)
    return float(lra[-1]) if lra else np.nan, float(i[-1]) if i else np.nan


def channels(f):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=channels",
                        "-of", "csv=p=0", f], capture_output=True, text=True).stdout.strip()
    return 6 if r == "6" else 2


def metrics(a, lra, loud):
    mono = a.sum(1)
    seg = mono[: SR * 60]
    spec = np.abs(np.fft.rfft(seg)) ** 2
    fr = np.fft.rfftfreq(len(seg), 1 / SR)
    e = (a ** 2).sum(0)
    bed = {}
    if a.shape[1] == 6:                     # everything except the dialogue (centre) channel: music, effects, LFE, surrounds
        b = np.delete(a, 2, axis=1)[: SR * 60]
        bm = b.sum(1)
        bs = np.abs(np.fft.rfft(bm)) ** 2
        be = (b ** 2).sum(0)               # FL FR LFE BL BR
        bed = dict(bed_bass=bs[fr < 120].sum() / bs.sum() * 100, bed_sur=(be[3] + be[4]) / be.sum() * 100,
                   bed_lvl=10 * np.log10(be.sum() / max(e[2], 1e-12)))   # bed vs dialogue, dB
    if a.shape[1] == 2:                     # stereo: "surround" = side (width) share, "centre" = mid share
        mid, side = (a[:, 0] + a[:, 1]) / 2, (a[:, 0] - a[:, 1]) / 2
        ms, ss = (mid ** 2).sum(), (side ** 2).sum()
        return dict(bass=spec[fr < 120].sum() / spec.sum() * 100, lra=lra, loud=loud, surround=ss / (ms + ss) * 100,
                    centre=ms / (ms + ss) * 100, bed_bass=np.nan, bed_sur=np.nan, bed_lvl=np.nan)
    return dict(bass=spec[fr < 120].sum() / spec.sum() * 100, lra=lra, loud=loud,
                bed_bass=bed.get("bed_bass", np.nan), bed_sur=bed.get("bed_sur", np.nan), bed_lvl=bed.get("bed_lvl", np.nan),
                surround=(e[4] + e[5]) / e.sum() * 100 if a.shape[1] == 6 else np.nan,
                centre=e[2] / e.sum() * 100 if a.shape[1] == 6 else np.nan)


def main():
    mix, pairs = sys.argv[1], list(zip(sys.argv[2::2], sys.argv[3::2]))
    mix2 = sys.argv[1].split("||")[1] if "||" in sys.argv[1] else None     # "<5.1 mix>||<stereo mix>"
    mix = sys.argv[1].split("||")[0]
    res = {"original": [], "sidecar": [], "candidate": []}
    for v, sc in pairs:
        d = dur(v)
        ch = channels(v)
        m_use = mix if ch == 6 else (mix2 or mix)
        if "{G}" in m_use:                       # per-film pre-gain, same as embed-cinema-track.py
            sys.path.insert(0, __file__.rsplit("/", 1)[0])
            from loudness_estimate import estimate
            m_use = m_use.replace("{G}", "%.1f" % max(-12, min(12, -24.0 - estimate(v))))
        for frac in (0.25, 0.5, 0.75):
            s = str(int(d * frac))
            o_in = ["-ss", s, "-i", v, "-map", "0:a:0", "-t", str(LEN)]
            s_in = ["-ss", s, "-i", sc, "-map", "0:a:0", "-t", str(LEN)]
            for key, inp, pre, c in (("original", o_in, "", ch), ("sidecar", s_in, "", 2),
                                     ("candidate", o_in, m_use + ",", ch)):
                a = pcm(["ffmpeg", "-v", "error"] + inp + (["-af", m_use] if pre else []), c)
                lra, loud = lra_i(inp, pre)
                res[key].append(metrics(a, lra, loud))
            print("%s @%d%% done" % (v.rsplit("/", 1)[-1][:30], frac * 100), flush=True)
    print("\n%-10s %7s %9s %8s %7s %9s %9s %9s %12s" % ("", "Bass%", "Surround%", "Centre%", "LRA LU", "Loudness",
          "BedBass%", "BedSurr%", "Bed-vs-Dlg dB"))
    for k in ("original", "sidecar", "candidate"):
        m = {x: np.nanmean([r[x] for r in res[k]]) for x in ("bass", "surround", "centre", "lra", "loud", "bed_bass", "bed_sur", "bed_lvl")}
        f = lambda v: "-" if np.isnan(v) else "%.1f" % v
        print("%-10s %7s %9s %8s %7s %9s %9s %9s %12s" % (k, f(m["bass"]), f(m["surround"]), f(m["centre"]), f(m["lra"]),
              f(m["loud"]), f(m["bed_bass"]), f(m["bed_sur"]), f(m["bed_lvl"])))


if __name__ == "__main__":
    main()
