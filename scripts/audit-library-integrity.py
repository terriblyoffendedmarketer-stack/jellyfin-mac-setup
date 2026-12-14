#!/usr/bin/env python3
# audit-library-integrity.py — Reads every film/episode on the drive end to end and reports damaged files.
# Usage: python3 scripts/audit-library-integrity.py [folder ...]     (default: All Movies + TV on Backup Plus)
#        Resumable: results append to .embed-holding/integrity-audit.tsv and files already listed are skipped.
#        Summary only: python3 scripts/audit-library-integrity.py --report
#        Second pass over flagged files, with the artifact filter: python3 scripts/audit-library-integrity.py --recheck
# Requires: ffmpeg/ffprobe. Speed is the drive's read speed (~1.1 TB takes several hours).
#
# Checks per file (status column: OK / DAMAGED / TRUNCATED / MINOR):
# - Decodes ALL audio and the video KEYFRAMES (-skip_frame:v nokey): fast, yet the h264 parser still reports broken
#   NAL units in skipped frames, so scrambled data shows up as thousands of errors.
# - The last 90 s must contain both video and audio packets (Tokyo.sora had full audio but only 112 s of video).
# Gotchas (from the 2026-12-14 cases):
# - The embed's tail-only verify and 10x15 s loudness samples miss mid-file damage (12 Angry Men: scrambled after 38 min).
# - Stream durations in mkv are often N/A; use the tail packet check, not stream durations.
# - A handful of decoder warnings is normal on many rips; only many errors (>= 50) mean real damage.
# - Skipping non-key frames itself causes 3 harmless messages ("non monotonically increasing dts",
#   "Duplicate POC", "illegal short term buffer state"): 23 healthy films (Citizen Kane...) were flagged
#   DAMAGED on the first run. They are now ignored, and --recheck re-audits the flagged ones.
#   A full decode (audit(p, full=True)) is exact but ~10x slower on HEVC; use it only to confirm a single file.
import json, os, re, subprocess, sys, time

ARTIFACT = re.compile(r"non monotonically increasing dts|Duplicate POC|illegal short term buffer state")
RECHECK = None  # set in main()

DRIVE = "/Volumes/Backup Plus"
OUT = os.path.join(DRIVE, ".embed-holding", "integrity-audit.tsv")
EXT = (".mp4", ".mkv", ".m4v", ".avi", ".mov", ".ts", ".webm", ".wmv", ".mpg", ".flv")


def files(roots):
    for r in roots:
        for d, dirs, fs in os.walk(r):
            dirs[:] = sorted(x for x in dirs if not x.startswith("."))
            for f in sorted(fs):
                if f.startswith(".") or not f.lower().endswith(EXT):
                    continue
                yield os.path.join(d, f)


def audit(p, full=False):
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type",
                         "-of", "json", p], capture_output=True, text=True, errors="replace")
    try:
        info = json.loads(pr.stdout or "{}")
        dur = float(info["format"]["duration"])
    except (KeyError, ValueError, json.JSONDecodeError):
        return "DAMAGED", "unreadable: " + pr.stderr.strip()[-150:]
    kinds = {s["codec_type"] for s in info.get("streams", [])}
    skip = [] if full else ["-skip_frame:v", "nokey"]
    r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error"] + skip + ["-i", p,
                        "-map", "0:v:0?", "-map", "0:a?", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    errs = [l for l in r.stderr.splitlines() if l.strip() and (full or not ARTIFACT.search(l))]
    tail = subprocess.run(["ffprobe", "-v", "error", "-read_intervals", "%.1f%%" % max(0, dur - 90),
                           "-show_entries", "packet=codec_type", "-of", "csv=p=0", p],
                          capture_output=True, text=True, errors="replace").stdout.split()
    missing = [k for k in ("video", "audio") if k in kinds and k not in tail]
    if missing:
        return "TRUNCATED", "no %s in last 90 s of %.0f s; %d decode errors" % ("/".join(missing), dur, len(errs))
    if len(errs) >= 50:
        return "DAMAGED", "%d decode errors, e.g. %s" % (len(errs), errs[0][-120:])
    if errs:
        return "MINOR", "%d decode errors, e.g. %s" % (len(errs), errs[0][-120:])
    return "OK", ""


def report():
    rows = [l.rstrip("\n").split("\t") for l in open(OUT) if l.strip()]
    c = {}
    for r in rows:
        c[r[0]] = c.get(r[0], 0) + 1
    print("checked %d: %s" % (len(rows), c))
    for r in rows:
        if r[0] in ("DAMAGED", "TRUNCATED"):
            print("%-9s %s | %s" % (r[0], os.path.relpath(r[1], DRIVE), r[2]))


def recheck():
    # Re-audits (with the artifact filter) each file the first pass did not mark OK. Results: integrity-recheck.tsv.
    out = OUT.replace("audit", "recheck")
    done = {l.split("\t")[1] for l in open(out) if "\t" in l} if os.path.exists(out) else set()
    todo = [l.split("\t")[1] for l in open(OUT) if "\t" in l and not l.startswith("OK\t")]
    todo = [p for p in todo if p not in done and os.path.exists(p)]
    print("%d flagged files to re-decode fully" % len(todo), flush=True)
    for i, p in enumerate(todo, 1):
        if not os.path.exists(DRIVE):
            sys.exit("drive gone; rerun to resume")
        st, why = audit(p)
        with open(out, "a") as f:
            f.write("%s\t%s\t%s\n" % (st, p, why.replace("\t", " ").replace("\n", " ")))
        print("[%d/%d] %s %s | %s" % (i, len(todo), st, os.path.relpath(p, DRIVE), why), flush=True)


def main():
    if "--report" in sys.argv:
        return report()
    if "--recheck" in sys.argv:
        return recheck()
    roots = [a for a in sys.argv[1:] if not a.startswith("--")] or [DRIVE + "/All Movies", DRIVE + "/TV"]
    done = set()
    if os.path.exists(OUT):
        done = {l.split("\t")[1] for l in open(OUT) if "\t" in l}
    todo = [p for p in files(roots) if p not in done]
    print("%d files to check (%d already done)" % (len(todo), len(done)), flush=True)
    t0 = time.time()
    for i, p in enumerate(todo, 1):
        if not os.path.exists(DRIVE):
            sys.exit("drive gone; rerun to resume")
        st, why = audit(p)
        with open(OUT, "a") as f:
            f.write("%s\t%s\t%s\n" % (st, p, why.replace("\t", " ").replace("\n", " ")))
        if st != "OK":
            print("[%d/%d] %s %s | %s" % (i, len(todo), st, os.path.relpath(p, DRIVE), why), flush=True)
        elif i % 50 == 0:
            print("[%d/%d] %.0f min" % (i, len(todo), (time.time() - t0) / 60), flush=True)
    report()


if __name__ == "__main__":
    main()
