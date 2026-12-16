#!/usr/bin/env python3
# measure-sub-offset.py — Says whether a film's subtitle files are in sync, and by how much they are off.
#   Finds when people actually speak (Silero VAD on the film's original audio track), then slides each .srt from
#   -90 s to +90 s and keeps the shift where subtitle lines overlap speech the most. Done per 10-min chunk too,
#   so a steady drift (25 vs 24 fps) or a jump (different cut) shows up.
#
# Usage: ~/Documents/"Claude Code"/Automatic-subtitle-sync/.venv/bin/python scripts/measure-sub-offset.py <film> [<subs.srt> ...]
#        (no .srt given: every .srt next to the film, plus subtitle tracks inside the file)
# Requires: ffmpeg, the Automatic-subtitle-sync uv venv (silero-vad, torch, soundfile, numpy).
#
# Verdict per subtitle: IN SYNC (|offset| <= 0.5 s everywhere), OFFSET (one steady shift), DRIFT (shift grows
# steadily), MIXED (jumps: different cut), EMPTY.
# Gotchas:
# - Run VAD on the ORIGINAL audio track (a:0), not Cinema Dialogue: same timing, but no extra processing in the way.
# - Score = share of subtitle time over speech. A wrong file (other film/cut) peaks low everywhere: score < 0.45 = suspect.
import json, os, re, subprocess, sys, tempfile
import numpy as np

STEP = 0.1


def parse(text):
    out = []
    for blk in re.split(r"\n\s*\n", text.strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", blk)
        if m:
            g = [int(x) for x in m.groups()]
            out.append((g[0]*3600+g[1]*60+g[2]+g[3]/1000, g[4]*3600+g[5]*60+g[6]+g[7]/1000))
    return sorted(out)


def speech_mask(film, tmp):
    wav = os.path.join(tmp, "a.wav")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", film, "-map", "0:a:0", "-ac", "1", "-ar", "16000", wav], check=True)
    import soundfile as sf, torch
    from silero_vad import load_silero_vad, get_speech_timestamps
    w, sr = sf.read(wav, dtype="float32")
    ts = get_speech_timestamps(torch.from_numpy(w), load_silero_vad(), sampling_rate=sr, threshold=0.5,
                               min_speech_duration_ms=200, min_silence_duration_ms=250, speech_pad_ms=60)
    n = int(len(w) / sr / STEP) + 1
    m = np.zeros(n, dtype=np.float32)
    for t in ts:
        m[int(t["start"] / sr / STEP):int(t["end"] / sr / STEP) + 1] = 1
    return m


def best_shift(mask, lines, rng=90.0):
    sub = np.zeros(len(mask) + int(2 * rng / STEP) + 10, dtype=np.float32)
    for a, b in lines:
        sub[int(a / STEP):int(b / STEP) + 1] = 1
    tot = sub.sum()
    if tot == 0:
        return None, 0.0
    best = (0.0, -1.0)
    for k in range(-int(rng / STEP), int(rng / STEP) + 1):     # shift subs by k steps
        if k >= 0:
            ov = float((mask[k:] * sub[:len(mask) - k]).sum())
        else:
            ov = float((mask[:len(mask) + k] * sub[-k:len(mask)]).sum())
        if ov > best[1]:
            best = (k * STEP, ov)
    return best[0], best[1] / tot


def report(mask, name, lines):
    if not lines:
        print("  %-55s EMPTY (no subtitle lines)" % name[-55:])
        return
    off, score = best_shift(mask, lines)
    chunks = []
    for c0 in range(0, int(len(mask) * STEP), 600):
        part = [(a, b) for a, b in lines if c0 <= a < c0 + 600]
        if len(part) >= 15:
            o, s = best_shift(mask, part, 30.0 + abs(off))
            chunks.append((c0 // 60, o, s))
    offs = [o for _, o, _ in chunks]
    if all(abs(o) <= 0.5 for o in offs) and abs(off) <= 0.5:
        verdict = "IN SYNC"
    elif offs and max(offs) - min(offs) <= 1.0:
        verdict = "OFFSET %+.1f s" % off
    elif len(offs) >= 3 and (all(b >= a - 0.3 for a, b in zip(offs, offs[1:])) or all(b <= a + 0.3 for a, b in zip(offs, offs[1:]))):
        verdict = "DRIFT %+.1f -> %+.1f s" % (offs[0], offs[-1])
    else:
        verdict = "MIXED (jumps)"
    if score < 0.45:
        verdict += "  [low match %.2f: maybe a different cut/film]" % score
    print("  %-55s %s   (best shift %+.1f s, match %.2f)" % (name[-55:], verdict, off, score))
    print("     per 10 min:", "  ".join("%dm:%+.1f" % (m, o) for m, o, _ in chunks))


def main():
    film = sys.argv[1]
    subs = sys.argv[2:] or sorted(os.path.join(os.path.dirname(film), f) for f in os.listdir(os.path.dirname(film))
                                  if f.lower().endswith(".srt") and not f.startswith("._"))
    with tempfile.TemporaryDirectory() as tmp:
        print(os.path.basename(film))
        mask = speech_mask(film, tmp)
        for s in subs:
            report(mask, os.path.basename(s), parse(open(s, encoding="utf-8", errors="replace").read()))
        info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "s", "-show_entries",
                                          "stream=index,codec_name:stream_tags=language,title", "-of", "json", film],
                                         capture_output=True, text=True).stdout or "{}")
        for st in info.get("streams", []):
            if st.get("codec_name") not in ("subrip", "ass", "ssa", "mov_text", "webvtt"):
                continue
            p = os.path.join(tmp, "s%d.srt" % st["index"])
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", film, "-map", "0:%d" % st["index"], p])
            report(mask, "[inside file] track %d %s" % (st["index"], (st.get("tags") or {}).get("language", "")),
                   parse(open(p, encoding="utf-8", errors="replace").read()) if os.path.exists(p) else [])


if __name__ == "__main__":
    main()
