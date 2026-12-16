#!/usr/bin/env python3
# measure-sub-offset.py — Says whether a film's subtitle files are in sync, and by how much they are off.
#   Finds when people actually speak (Silero VAD on the film's original audio track), then slides each .srt from
#   -90 s to +90 s and keeps the shift where subtitle lines overlap speech the most. Done per 10-min chunk too,
#   so a steady drift (25 vs 24 fps) or a jump (different cut) shows up.
#
# Usage: PY=~/Documents/"Claude Code"/Automatic-subtitle-sync/.venv/bin/python
#        $PY scripts/measure-sub-offset.py <film> [<subs.srt> ...]   measure (default: every .srt next to it + tracks inside)
#        $PY scripts/measure-sub-offset.py --fix <film> <subs.srt>    write a corrected copy, re-measure, install only if
#            IN SYNC (same file name, so Jellyfin keeps using it; the old file goes to the Trash)
#        $PY scripts/measure-sub-offset.py --scan [--fix] [root]      every film under root (default All Movies), resumable;
#            results in /Volumes/Backup Plus/.embed-holding/subtitle-check.tsv
# Requires: ffmpeg, the Automatic-subtitle-sync uv venv (silero-vad, torch, soundfile, numpy).
#
# Verdict per subtitle: IN SYNC (|offset| <= 0.5 s everywhere), OFFSET (one steady shift), DRIFT (shift grows
# steadily), MIXED (jumps: different cut), EMPTY.
# Gotchas:
# - Run VAD on the ORIGINAL audio track (a:0), not Cinema Dialogue: same timing, but no extra processing in the way.
# - Fix = ONE smooth correction (offset + drift, fitted to 5-min windows): order and line lengths never change.
#   The first version picked a shift per line at "jumps" and scrambled 20 They Live lines (overlaps, lines
#   vanishing into the next one). Real jumps (different cut) are left to the heavy subsync tool.
# - Line-exact timing is a second pass: fine.py (Automatic-subtitle-sync) on a voice-track speech.json.
# - Per-10-min chunks: keep a chunk's own shift only if it is a clear peak (score >= 0.30, not at the search edge,
#   >= 0.05 better than the overall shift). The first scan read end credits as "-30 s drift" on 100+ films,
#   including subtitles inside the film file. SUBCHECK_TSV / SUBCHECK_LIST env: other results file / only these films.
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


def score_at(mask, lines, sh):
    sub = np.zeros(len(mask), dtype=np.float32)
    for a, b in lines:
        i, j = int((a + sh) / STEP), int((b + sh) / STEP) + 1
        sub[max(0, i):max(0, min(len(mask), j))] = 1
    tot = sum(int(b / STEP) + 1 - int(a / STEP) for a, b in lines)
    return float((mask * sub).sum()) / max(1, tot)


def measure(mask, lines):
    """-> (verdict, overall shift, match score, [(minute, shift, score)])"""
    if not lines:
        return "EMPTY", 0.0, 0.0, []
    off, score = best_shift(mask, lines)
    chunks = []
    for c0 in range(0, int(len(mask) * STEP), 600):
        part = [(a, b) for a, b in lines if c0 <= a < c0 + 600]
        if len(part) >= 15:
            rng = 30.0 + abs(off)
            o, s = best_shift(mask, part, rng)
            # a chunk only gets its own shift when that shift is a clear, real peak: weak matches (end credits,
            # music, few lines) and hits at the search edge just mean "no better answer" -> overall shift
            if s < 0.30 or abs(abs(o) - rng) < 1.0 or s - score_at(mask, part, off) < 0.05:
                o = off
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
        verdict += " [low match %.2f]" % score
    return verdict, off, score, chunks


def report(mask, name, lines):
    verdict, off, score, chunks = measure(mask, lines)
    if verdict == "EMPTY":
        print("  %-55s EMPTY (no subtitle lines)" % name[-55:])
        return verdict
    print("  %-55s %s   (best shift %+.1f s, match %.2f)" % (name[-55:], verdict, off, score))
    print("     per 10 min:", "  ".join("%dm:%+.1f" % (m, o) for m, o, _ in chunks))
    return verdict


# ---------- fixing ----------
def blocks(text):
    out = []
    for blk in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", blk)
        if not m:
            continue
        g = [int(x) for x in m.groups()]
        body = blk[m.end():].strip("\n")
        out.append([g[0]*3600+g[1]*60+g[2]+g[3]/1000, g[4]*3600+g[5]*60+g[6]+g[7]/1000, body])
    return out


def ts(t):
    t = max(0.0, t)
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def line_overlap(mask, a, b, sh):
    i, j = int((a + sh) / STEP), int((b + sh) / STEP) + 1
    i, j = max(0, i), min(len(mask), j)
    return float(mask[i:j].sum()) / max(1, j - i)


def corrected(mask, bl):
    """One smooth correction for the whole film: shift(t) = a + b*t, fitted to 5-min window offsets with outliers
    dropped. Keeps every line's order and length. A jump (different cut) leaves big residuals -> None (needs
    the heavy subsync tool instead)."""
    lines = [(a, b) for a, b, _ in bl]
    g, _ = best_shift(mask, lines)
    pts = []
    for c0 in range(0, int(len(mask) * STEP), 150):
        part = [(a, b) for a, b in lines if c0 <= a < c0 + 300]
        if len(part) >= 8:
            o, sc = best_shift(mask, part, 20.0 + abs(g))
            pts.append((c0 + 150.0, o))
    if len(pts) < 4:
        return None
    t, o = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    keep = np.ones(len(t), bool)
    for _ in range(3):                                   # fit, drop windows > 1 s off the line, refit
        b_, a_ = np.polyfit(t[keep], o[keep], 1)
        res = np.abs(o - (a_ + b_ * t))
        keep = res <= max(1.0, 2.5 * np.median(res[keep]))
    if keep.mean() < 0.8:
        return None                                      # more than a fifth of the film doesn't follow one line: a jump
    return [[a + a_ + b_ * a, b + a_ + b_ * b, body] for a, b, body in bl]


def write_srt(path, bl):
    with open(path, "w", encoding="utf-8") as f:
        for n, (a, b, body) in enumerate(bl, 1):
            f.write("%d\n%s --> %s\n%s\n\n" % (n, ts(a), ts(b), body))


def to_trash(path):
    r = subprocess.run(["osascript", "-e", 'tell application "Finder" to delete (POSIX file "%s")' % path.replace('"', '\\"')],
                       capture_output=True, text=True, timeout=180)
    return r.returncode == 0 and not os.path.exists(path)


def fix_one(mask, srt):
    """-> (status, detail). Installs the corrected file only if it measures IN SYNC."""
    bl = blocks(open(srt, encoding="utf-8", errors="replace").read())
    before = measure(mask, [(a, b) for a, b, _ in bl])
    if before[0] == "EMPTY":
        return "EMPTY", ""
    if before[0] == "IN SYNC":
        return "IN SYNC", before[0]
    if before[2] < 0.35:
        return "NEEDS NEW FILE", "too little matches speech (%.2f): wrong film/cut" % before[2]
    new = corrected(mask, bl)
    if not new:
        return "NEEDS NEW FILE", "too few lines to place"
    after = measure(mask, [(a, b) for a, b, _ in new])
    if after[0] != "IN SYNC":
        return "NEEDS NEW FILE", "was %s; after fix still %s" % (before[0], after[0])
    tmp = srt + ".fixed.tmp"
    write_srt(tmp, new)
    if not to_trash(srt):
        os.remove(tmp)
        return "FIX FAILED", "could not move the old file to the Trash"
    os.rename(tmp, srt)
    return "FIXED", "was %s -> IN SYNC (per 10 min: %s)" % (before[0], " ".join("%+.1f" % o for _, o, _ in after[3]))


# ---------- library scan ----------
VIDEO = (".mkv", ".mp4", ".m4v", ".avi")
TSV = os.environ.get("SUBCHECK_TSV", "/Volumes/Backup Plus/.embed-holding/subtitle-check.tsv")
ONLY = os.environ.get("SUBCHECK_LIST")          # optional file of film paths: scan only these


def films(root):
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if not d.startswith(".") and d.lower() not in ("extras", "featurettes"))
        for f in sorted(fn):
            low = f.lower()
            if not f.startswith(".") and low.endswith(VIDEO) and "sample" not in low and "trailer" not in low:
                yield os.path.join(dp, f)


def embedded_lines(film, tmp):
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "s", "-show_entries",
                                      "stream=index,codec_name", "-of", "json", film],
                                     capture_output=True, text=True).stdout or "{}")
    out = []
    for st in info.get("streams", []):
        if st.get("codec_name") in ("subrip", "ass", "ssa", "mov_text", "webvtt"):
            p = os.path.join(tmp, "s%d.srt" % st["index"])
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", film, "-map", "0:%d" % st["index"], p])
            if os.path.exists(p):
                out.append(("[inside] track %d" % st["index"], parse(open(p, encoding="utf-8", errors="replace").read())))
    return out


def scan(root, do_fix):
    done = set()
    if os.path.exists(TSV):
        done = {l.split("\t")[1] for l in open(TSV) if "\t" in l}
    todo = [f for f in films(root) if f not in done]
    if ONLY:
        keep = {l.rstrip("\n") for l in open(ONLY, encoding="utf-8")}
        todo = [f for f in todo if f in keep]
    print("%d films to check (%d already done)" % (len(todo), len(done)), flush=True)
    for n, film in enumerate(todo, 1):
        if not os.path.isdir(root):
            sys.exit("drive gone; rerun to resume")
        d = os.path.dirname(film)
        base = os.path.splitext(os.path.basename(film))[0]
        ext = [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.lower().endswith(".srt")
               and not f.startswith("._") and (f.startswith(base) or len([x for x in os.listdir(d) if x.lower().endswith(VIDEO) and not x.startswith(".")]) == 1)]
        rows = []
        try:
            with tempfile.TemporaryDirectory() as tmp:
                inside = embedded_lines(film, tmp)
                if not ext and not inside:
                    rows.append(("NO SUBTITLES", "", ""))
                else:
                    mask = speech_mask(film, tmp)
                    for name, lines in inside:
                        rows.append((measure(mask, lines)[0], name, "inside the film file"))
                    for s in ext:
                        if do_fix:
                            st, why = fix_one(mask, s)
                        else:
                            st = measure(mask, parse(open(s, encoding="utf-8", errors="replace").read()))[0]
                            why = ""
                        rows.append((st, os.path.basename(s), why))
        except Exception as e:
            rows.append(("ERROR", "", str(e)[:200]))
        with open(TSV, "a") as f:
            for st, name, why in rows:
                f.write("%s\t%s\t%s\t%s\n" % (st, film, name, why))
        print("[%d/%d] %s | %s" % (n, len(todo), os.path.relpath(film, root),
                                   "; ".join("%s %s" % (st, name) for st, name, _ in rows)), flush=True)


def main():
    args = [a for a in sys.argv[1:]]
    if "--scan" in args:
        args.remove("--scan")
        do_fix = "--fix" in args
        args = [a for a in args if a != "--fix"]
        return scan(args[0] if args else "/Volumes/Backup Plus/All Movies", do_fix)
    if "--fix" in args:
        args.remove("--fix")
        film, srt = args[0], args[1]
        with tempfile.TemporaryDirectory() as tmp:
            mask = speech_mask(film, tmp)
            st, why = fix_one(mask, srt)
            print(st, why)
            if st == "FIXED":
                report(mask, os.path.basename(srt), parse(open(srt, encoding="utf-8", errors="replace").read()))
        return
    film = args[0]
    subs = args[1:] or sorted(os.path.join(os.path.dirname(film), f) for f in os.listdir(os.path.dirname(film))
                              if f.lower().endswith(".srt") and not f.startswith("._"))
    with tempfile.TemporaryDirectory() as tmp:
        print(os.path.basename(film))
        mask = speech_mask(film, tmp)
        for s in subs:
            report(mask, os.path.basename(s), parse(open(s, encoding="utf-8", errors="replace").read()))
        for name, lines in embedded_lines(film, tmp):
            report(mask, name, lines)


if __name__ == "__main__":
    main()
