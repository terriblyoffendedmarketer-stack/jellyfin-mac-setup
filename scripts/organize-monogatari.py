#!/usr/bin/env python3
# organize-monogatari.py — Rearranges "TV/Monogatari Series [BD]" into one folder per arc, numbered in the user's
# viewing order: 01 Bakemonogatari, 02 Kizumonogatari, then the rest in release order. Episodes become
# "Monogatari Series SxxEyy.mkv" (season = arc number); creditless OP/ED go to each arc's "extras" folder.
# Only renames inside the [BD] folder (same disk, instant, nothing copied or deleted). Writes a mapping
# (old -> new) to <BD folder>/.rename-map.tsv so it can be undone: --undo moves every file back.
# Usage: python3 scripts/organize-monogatari.py [--dry-run | --undo]
# Requires: nothing beyond python3.
#
# Gotchas:
#   - The [BD] folder has a .ignore file so Jellyfin skips it; it stays until the switch-over, so Jellyfin never
#     sees a half-renamed folder.
#   - Done 2026-12-14; the [BD] folder was then renamed to "TV/Monogatari Series" (old renamed copy moved to
#     "TV/.Monogatari old copy - remove after check"), so --undo paths in .rename-map.tsv point at the old name.
#   - Episode numbers come from "_-_NN_" in the [DB] release names; NCOP/NCED files are extras, not episodes.
import os, re, sys

ROOT = "/Volumes/Backup Plus/TV/Monogatari Series [BD]"
MAP = os.path.join(ROOT, ".rename-map.tsv")
ORDER = [  # (season folder, source folder relative to ROOT)
    ("01 Bakemonogatari", "01 Monogatari First Season/01 Bakemonogatari"),
    ("02 Kizumonogatari", "Kizumonogatari"),
    ("03 Nisemonogatari", "01 Monogatari First Season/02 Nisemonogatari"),
    ("04 Nekomonogatari (Kuro)", "01 Monogatari First Season/03 Nekomonogatari (Kuro)"),
    ("05 Nekomonogatari (Shiro)", "02 Monogatari Second Season/Arc 01 Nekomonogatari Shiro"),
    ("06 Kabukimonogatari", "02 Monogatari Second Season/Arc 02 Kabukimonogatari"),
    ("07 Otorimonogatari", "02 Monogatari Second Season/Arc 03 Otorimonogatari"),
    ("08 Onimonogatari", "02 Monogatari Second Season/Arc 04 Onimonogatari"),
    ("09 Koimonogatari", "02 Monogatari Second Season/Arc 05 Koimonogatari"),
    ("10 Hanamonogatari", "02 Monogatari Second Season/Arc 06 Hanamonogatari"),
    ("11 Tsukimonogatari", "03 Monogatari Final Season/01 Tsukimonogatari"),
    ("12 Owarimonogatari", "03 Monogatari Final Season/02 Owarimonogatari"),
    ("13 Koyomimonogatari", "03 Monogatari Final Season/03 Koyomimonogatari"),
    ("14 Owarimonogatari Second Season", "03 Monogatari Final Season/04 Owarimonogatari Second Season"),
    ("15 Zoku Owarimonogatari", "03 Monogatari Final Season/05 Zoku Owarimonogatari"),
]
EP = re.compile(r"_-_(\d+)(v\d)?_\(")


def plan():
    moves = []
    for sn, (season, src) in enumerate(ORDER, 1):
        d = os.path.join(ROOT, src)
        for dirpath, _, files in os.walk(d):
            for f in sorted(files):
                if f.startswith(".") or not f.lower().endswith((".mkv", ".mp4", ".ass", ".srt")):
                    continue
                old = os.path.join(dirpath, f)
                m = EP.search(f)
                if m and os.path.basename(dirpath) != "Extras":
                    new = os.path.join(ROOT, season, "Monogatari Series S%02dE%02d%s" % (sn, int(m.group(1)), os.path.splitext(f)[1]))
                else:
                    new = os.path.join(ROOT, season, "extras", f)
                moves.append((old, new))
    news = [n for _, n in moves]
    if len(set(news)) != len(news):
        sys.exit("REFUSED: two files would get the same name")
    return moves


def main():
    if "--undo" in sys.argv:
        for line in reversed(open(MAP).read().splitlines()):
            old, new = line.split("\t")
            if os.path.exists(new) and not os.path.exists(old):
                os.makedirs(os.path.dirname(old), exist_ok=True)
                os.rename(new, old)
        print("undone")
        return
    moves = plan()
    for o, n in moves:
        if os.path.exists(n):
            sys.exit("REFUSED: target exists " + n)
    if "--dry-run" in sys.argv:
        for o, n in moves:
            print(os.path.relpath(o, ROOT), "->", os.path.relpath(n, ROOT))
        print(len(moves), "moves")
        return
    with open(MAP, "a") as m:
        for o, n in moves:
            os.makedirs(os.path.dirname(n), exist_ok=True)
            os.rename(o, n)
            m.write("%s\t%s\n" % (o, n))
    # remove the old arc folders only if nothing but macOS ._ / .DS_Store files is left in them
    for top in ["01 Monogatari First Season", "02 Monogatari Second Season", "03 Monogatari Final Season", "Kizumonogatari"]:
        p = os.path.join(ROOT, top)
        left = [os.path.join(dp, f) for dp, _, fs in os.walk(p) for f in fs if not (f.startswith("._") or f == ".DS_Store")]
        print(top, "left behind:", len(left), "files", "(kept)" if left else "")
    print(len(moves), "moved")


main()
