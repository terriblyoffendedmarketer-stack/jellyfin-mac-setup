#!/usr/bin/env python3
# fix-subs-batch.py — Overnight subtitle fixer: for each external .srt the library check flagged as OFFSET or DRIFT,
#   1. one smooth correction (offset + drift) from the speech detector (measure-sub-offset.py corrected()),
#   2. word-level placement on the Demucs voice track (align-subs-words.py, wav2vec2 forced alignment),
#   3. structural check (same line count, no overlaps, order kept) + independent Whisper check (check-sub-timing.py),
#   4. install ONLY if it passes; the old file goes to the drive Trash, a copy stays in the work folder.
# Results: /Volumes/Backup Plus/.embed-holding/subtitle-fix.tsv (resumable: films already listed are skipped).
#
# Usage: PY=~/Documents/"Claude Code"/Automatic-subtitle-sync/.venv/bin/python
#        caffeinate -i $PY scripts/fix-subs-batch.py [--only "<film path>"] [--dry]   (--dry = no install)
#        ... --list <tsv of verdict, film, srt>: those films whatever their verdict (no smooth fix? aligns as-is)
# Requires: the Automatic-subtitle-sync venv (silero, demucs, torchaudio + wav2vec2 model), ~/.dictation venv
#   (mlx-whisper) for the check, ffmpeg.
#
# Gotchas:
# - Pass bar: >= 25 lines matched by Whisper, median |gap| <= 0.15 s, >= 80% within 0.5 s (85% rejected Before
#   Sunrise's word-level file at 83%/0.09 s: fast overlapping dialogue). Fallback: the smooth-corrected file if it
#   measures IN SYNC with |gap| <= 0.25 s and >= 80% within 0.5 s ("coarse"); otherwise nothing changes.
# - Hindi films (Indian Films folder) go last: the user doesn't need subtitles for them.
# - Old files are moved with mv into .Trashes/501 (Finder's osascript delete can hang for minutes overnight).
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile, time

REPO = os.path.expanduser("~/jellyfin-mac-setup/scripts")
SYNC = os.path.expanduser("~/Documents/Claude Code/Automatic-subtitle-sync")
PY = os.path.join(SYNC, ".venv/bin/python")
WPY = os.path.expanduser("~/.dictation/.venv/bin/python")
ROOT = "/Volumes/Backup Plus/All Movies"
CHECK = "/Volumes/Backup Plus/.embed-holding/subtitle-check-v2.tsv"
OUT = "/Volumes/Backup Plus/.embed-holding/subtitle-fix.tsv"
TRASH = "/Volumes/Backup Plus/.Trashes/501"

spec = importlib.util.spec_from_file_location("mso", os.path.join(REPO, "measure-sub-offset.py"))
mso = importlib.util.module_from_spec(spec); spec.loader.exec_module(mso)


def todo():
    rows = []
    for l in open(CHECK, encoding="utf-8"):
        st, film, sub = (l.rstrip("\n").split("\t") + ["", "", ""])[:3]
        if (st.startswith("OFFSET") or st.startswith("DRIFT")) and "low match" not in st and sub and not sub.startswith("[inside]"):
            rows.append((film, os.path.join(os.path.dirname(film), sub), st))
    rows.sort(key=lambda r: ("/Indian Films/" in r[0], r[0]))
    return rows


def structure(path, n_expected):
    bl = mso.blocks(open(path, encoding="utf-8").read())
    ov = sum(bl[i][0] < bl[i-1][1] - 0.01 for i in range(1, len(bl)))
    order = sum(bl[i][0] < bl[i-1][0] for i in range(1, len(bl)))
    return len(bl) == n_expected and ov == 0 and order == 0, "%d lines, %d overlaps, %d out of order" % (len(bl), ov, order)


def whisper(audio, srt, dur):
    clips = ",".join(str(int(dur * f)) for f in (0.08, 0.24, 0.40, 0.56, 0.72, 0.86))
    r = subprocess.run([WPY, "-I", os.path.join(REPO, "check-sub-timing.py"), audio, srt], capture_output=True, text=True,
                       env=dict(os.environ, CLIPS=clips), timeout=3600)
    m = re.search(r"(\d+) lines \| median gap ([+-][\d.]+) s \| median \|gap\| ([\d.]+) s \| within 0.2 s: (\d+)% \| within 0.3 s: (\d+)% \| within 0.5 s: (\d+)%", r.stdout)
    if not m:
        return None
    n, med, amed, w2, w3, w5 = m.groups()
    return {"n": int(n), "median": float(med), "abs": float(amed), "w02": int(w2), "w03": int(w3), "w05": int(w5)}


def fmt(w):
    return "n=%d |gap| %.2f s, %d%% <0.2 s, %d%% <0.5 s" % (w["n"], w["abs"], w["w02"], w["w05"]) if w else "no Whisper result"


def install(srt, new, work):
    shutil.copy2(srt, os.path.join(work, "original-" + os.path.basename(srt)))
    tmp = srt + ".new.tmp"
    shutil.copy2(new, tmp)
    os.makedirs(TRASH, exist_ok=True)
    dst = os.path.join(TRASH, os.path.basename(srt)); n = 1
    while os.path.exists(dst):
        b, e = os.path.splitext(os.path.basename(srt)); dst = os.path.join(TRASH, "%s %d%s" % (b, n, e)); n += 1
    shutil.move(srt, dst)
    os.rename(tmp, srt)
    ad = os.path.join(os.path.dirname(srt), "._" + os.path.basename(srt) + ".new.tmp")
    if os.path.exists(ad):
        os.remove(ad)


def one(film, srt, verdict, dry):
    name = os.path.basename(os.path.dirname(film))
    work = os.path.join(SYNC, "work", re.sub(r"[^\w() .-]", "_", name))
    os.makedirs(work, exist_ok=True)
    bl = mso.blocks(open(srt, encoding="utf-8", errors="replace").read())
    if len(bl) < 50:
        return "SKIPPED", "only %d lines" % len(bl)
    with tempfile.TemporaryDirectory() as tmp:
        mask = mso.speech_mask(film, tmp)
    smooth = mso.corrected(mask, bl)
    if not smooth and LISTED:                            # --list: try word placement from the file as it is
        smooth = [(a, b, t) for a, b, t in bl]
    if not smooth:
        return "NEEDS NEW FILE", "doesn't follow one smooth correction (different cut)"
    s1 = os.path.join(work, "stage1-smooth.srt"); mso.write_srt(s1, smooth)
    after = mso.measure(mask, [(a, b) for a, b, _ in smooth])[0]
    vocals = os.path.join(work, "vocals16k.flac")
    if not os.path.exists(vocals):
        subprocess.run([PY, os.path.join(SYNC, "isolate.py"), film, work], check=True, capture_output=True, timeout=7200)
    s2 = os.path.join(work, "stage2-words.srt")
    subprocess.run([PY, os.path.join(REPO, "align-subs-words.py"), vocals, s1, s2], check=True, capture_output=True, timeout=7200)
    ok2, st2 = structure(s2, len(bl))
    dur = len(mask) * mso.STEP
    w2 = whisper(vocals, s2, dur) if ok2 else None
    pick, how = None, ""
    if ok2 and w2 and w2["n"] >= 25 and w2["abs"] <= 0.15 and w2["w05"] >= 80:
        pick, how = s2, "word-level"
    else:
        w1 = whisper(vocals, s1, dur)
        if after == "IN SYNC" and w1 and w1["n"] >= 25 and w1["abs"] <= 0.25 and w1["w05"] >= 80:
            pick, how, w2 = s1, "coarse (word-level missed the bar: %s; %s)" % (st2, fmt(w2)), w1
    if not pick:
        return "LEFT AS IS", "neither version passed: words %s / %s" % (st2, fmt(w2))
    if not dry:
        install(srt, pick, work)
    return ("FIXED" if not dry else "WOULD FIX"), "%s, was %s -> %s" % (how, verdict, fmt(w2))


LISTED = False


def main():
    dry = "--dry" in sys.argv
    only = sys.argv[sys.argv.index("--only") + 1] if "--only" in sys.argv else None
    done = set()
    if os.path.exists(OUT) and not only:
        done = {l.split("\t")[2] for l in open(OUT, encoding="utf-8") if l.count("\t") >= 2}
    global LISTED
    if "--list" in sys.argv:                              # tab file: verdict, film, srt name (any verdict)
        LISTED = True
        rows = []
        for l in open(sys.argv[sys.argv.index("--list") + 1], encoding="utf-8"):
            st, film, sub = l.rstrip("\n").split("\t")[:3]
            rows.append((film, os.path.join(os.path.dirname(film), sub), st))
        rows = [r for r in rows if r[1] not in done]
    else:
        rows = [r for r in todo() if r[1] not in done and (not only or r[0] == only)]
    print("%d subtitle files to fix" % len(rows), flush=True)
    prev = None
    for n, (film, srt, verdict) in enumerate(rows, 1):
        if prev and prev != film:                        # voice track is big (~150 MB): drop it once a film is done
            v = os.path.join(SYNC, "work", re.sub(r"[^\w() .-]", "_", os.path.basename(os.path.dirname(prev))), "vocals16k.flac")
            if os.path.exists(v):
                os.remove(v)
        prev = film
        if not os.path.isdir(ROOT):
            sys.exit("drive gone; rerun to resume")
        t0 = time.time()
        try:
            st, why = one(film, srt, verdict, dry)
        except Exception as e:
            st, why = "ERROR", str(e)[:200]
        if not only:
            with open(OUT, "a", encoding="utf-8") as f:
                f.write("%s\t%s\t%s\t%s\n" % (st, film, srt, why))
        print("[%d/%d] %s | %s | %s (%.0f min)" % (n, len(rows), os.path.relpath(film, ROOT), st, why, (time.time() - t0) / 60), flush=True)


if __name__ == "__main__":
    main()
