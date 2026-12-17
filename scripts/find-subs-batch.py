#!/usr/bin/env python3
# find-subs-batch.py — Runs find-subs.py --install on every film the subtitle check flagged (subtitle-check-v2.tsv)
#   that the word-level fixer (fix-subs-batch.py) did not already fix. Non-Hindi films first, Hindi (Indian Films) last.
#   Log: /Volumes/Backup Plus/.embed-holding/subtitle-find.log (one block per film; resumable via --skip-done).
# Usage: PY=~/Documents/"Claude Code"/Automatic-subtitle-sync/.venv/bin/python
#        JF_TOKEN=... JF_USER=... caffeinate -i $PY scripts/find-subs-batch.py
# Requires: find-subs.py and its venv; OpenSubtitles reachable.
# Gotchas:
# - The venv python reparents under caffeinate: killing the caffeinate PID leaves the batch running.
#   Stop it by the python PID (pgrep -f find-subs-batch.py, the one whose parent is caffeinate or 1).
# - Non-English films: only release-matched candidates can be judged (VAD timing); no word-level fix.
# - Films whose only subtitles are inside the file and measure IN SYNC are skipped (a new .srt would only duplicate).
# - Wait for fix-subs-batch.py to finish first: both write the same .srt files.
import collections, os, subprocess, sys

REPO = os.path.expanduser("~/jellyfin-mac-setup/scripts")
PY = sys.executable
CHECK = "/Volumes/Backup Plus/.embed-holding/subtitle-check-v2.tsv"
FIXED = "/Volumes/Backup Plus/.embed-holding/subtitle-fix.tsv"
LOG = "/Volumes/Backup Plus/.embed-holding/subtitle-find.log"

rows = collections.defaultdict(list)
for l in open(CHECK, encoding="utf-8"):
    p = l.rstrip("\n").split("\t")
    if len(p) >= 3:
        rows[p[1]].append((p[0], p[2]))
fixed = {l.split("\t")[1] for l in open(FIXED, encoding="utf-8") if l.startswith("FIXED")} if os.path.exists(FIXED) else set()
done = set()
if os.path.exists(LOG):
    done = {l[5:].strip() for l in open(LOG, encoding="utf-8") if l.startswith("FILM ")}
jobs = []
for film, v in rows.items():
    if film in fixed or film in done:
        continue
    if any(s.startswith("IN SYNC") and "low" not in s for s, _ in v):
        continue
    ext = [n for s, n in v if n and not n.startswith("[inside]")]
    if not ext and all(s.startswith("IN SYNC") for s, _ in v):
        continue
    srt = os.path.join(os.path.dirname(film), ext[0]) if ext else ""
    jobs.append(("/Indian Films/" in film, film, srt))
jobs.sort()
print("%d films" % len(jobs), flush=True)
for n, (_, film, srt) in enumerate(jobs, 1):
    if not os.path.isdir("/Volumes/Backup Plus/All Movies"):
        sys.exit("drive gone; rerun to resume")
    args = [PY, os.path.join(REPO, "find-subs.py"), "--install", film] + ([srt] if srt else [])
    r = subprocess.run(args, capture_output=True, text=True, timeout=3600)
    out = "\n".join(l for l in (r.stdout + r.stderr).splitlines() if "warn" not in l.lower())
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("FILM %s\n%s\n\n" % (film, out))
    res = [l.strip() for l in out.splitlines() if "RESULT" in l or "INSTALLED" in l]
    print("[%d/%d] %s | %s" % (n, len(jobs), os.path.relpath(film, "/Volumes/Backup Plus/All Movies"), " ; ".join(res) or out[-200:]), flush=True)
