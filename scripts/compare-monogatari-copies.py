#!/usr/bin/env python3
# compare-monogatari-copies.py — Byte-for-byte check that every episode in the old renamed copy (moved aside to
# "TV/.Monogatari old copy - remove after check") has an identical twin in the kept "TV/Monogatari Series".
# Pairs are matched by file size (all sizes are unique), then compared in full with cmp.
# Usage: python3 scripts/compare-monogatari-copies.py  -> prints a summary; exit 0 only if all identical.
#   --held : compare against the untouched originals in .embed-holding/originals/TV/Monogatari Series instead
#            (use this once the embed run has rewritten the kept copy -- see Gotchas).
# Requires: python3, cmp. Reads ~88 GB from the drive (about 20-40 min).
#
# Gotchas:
# - Run it BEFORE the Cinema Dialogue embed touches "Monogatari Series", or use --held. The embed rewrites every
#   file (new audio track), so sizes no longer match and the 2026-12-14 run reported "0 of 103 identical".
# - Run it before holding is purged: the embed keeps only ~50 GB of originals and drops the oldest first.
import os, subprocess, sys
TV = "/Volumes/Backup Plus/TV"
def vids(root):
    return {os.path.join(d, f): os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(root) for f in fs
            if not f.startswith("._") and f.lower().endswith((".mkv", ".mp4"))}
KEPT = "/Volumes/Backup Plus/.embed-holding/originals/TV/Monogatari Series" if "--held" in sys.argv else TV + "/Monogatari Series"
A, B = vids(TV + "/.Monogatari old copy - remove after check"), vids(KEPT)
bys = {}
for p, s in B.items():
    bys.setdefault(s, []).append(p)
bad = 0
for p, s in sorted(A.items()):
    twins = bys.get(s, [])
    same = len(twins) == 1 and subprocess.run(["cmp", "-s", p, twins[0]]).returncode == 0
    print(("SAME " if same else "DIFF ") + os.path.relpath(p, TV) + "  <->  " + (os.path.relpath(twins[0], os.path.dirname(KEPT)) if twins else "none"), flush=True)
    bad += not same
print("RESULT: %d of %d identical" % (len(A) - bad, len(A)))
sys.exit(1 if bad else 0)
