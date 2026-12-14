#!/usr/bin/env python3
# move-to-parallel-cinema.py — Moves arthouse / parallel / world-classic film folders on the drive into
# "All Movies/Parallel cinema" (2026-12-14 sweep, user request). Folders are renamed in place: nothing is copied or deleted.
# Usage: python3 scripts/move-to-parallel-cinema.py [--dry-run]     undo: python3 scripts/move-to-parallel-cinema.py --undo
# Requires: python3, the Backup Plus drive mounted, no embed-cinema-track.py run going (it refuses otherwise).
#
# Also updates, so nothing points at the old paths:
# - .embed-holding/manifest.jsonl "item" paths and done-index.json keys. Gotcha: the embed's recover() treats a
#   manifest item missing from its path as a crash and moves the held original BACK to the old path -> a stray copy.
# - film_comments.json (repo): the film's notes move to the "Parallel cinema" category, or the web library page keeps
#   the old category (sync-library.sh prefers the comments category over the folder).
# Writes .embed-holding/parallel-moves.tsv (old<TAB>new) for --undo.
import json, os, subprocess, sys

AM = "/Volumes/Backup Plus/All Movies"
DEST = "Parallel cinema"
HOLD = "/Volumes/Backup Plus/.embed-holding"
UNDO = os.path.join(HOLD, "parallel-moves.tsv")
COMMENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "film_comments.json")

MOVE = {
    "Asian Movies": [
        "2046 (2004)", "3-Iron (2004)", "Air Doll (2009)", "Ashes Of Time (1994)", "Bokura wa aruku, tada soredake (2009)",
        "Broker (2022)", "Burning (2018)", "Chungking Express (1994)", "Cure (1997)", "Days Of Being Wild (1990)",
        "Demons ⧸ Shura (1971)", "Drive My Car(2021)", "Fallen Angels (1995)", "Farewell My Concubine (1993)",
        "Fukuoka (2020)", "Gui lai. Coming Home (2014)", "Han Gong ju (2014)", "Happy Together (1997)", "Harakiri (1962)",
        "Himizu (2011) - Sion sono", "House of Hummingbird (2018)", "In The Mood For Love (2000)", "Journals of Musan (2010)",
        "Kwaidan (1964)", "Last Life In the Universe (2003)", "Late Spring (1949)", "Like Father Like Son (2013)",
        "Love Exposure (2008)", "Microhabitat", "Moon-young (2015)", "Nobody Knows (2004) Japanese",
        "Noriko’s Dinner Table (2005) - Sion Sono", "Oasis (2002)", "Peppermint Candy (1999)", "Poetry (2010)",
        "A Quiet Dream (2016)", "Raise The Red Lantern (1991)", "Rashomon (1950)", "Seven Samurai (1954)",
        "Shoplifters (2018)", "Spring Summer Fall Winter And Spring (2003)", "The Road Home (1999)", "To Live (1994)",
        "Tokyo Story (1953)", "Tokyo.sora (2002)", "Yi Yi (2000)",
    ],
    "Movies in General": [
        "Blue Is the Warmest Colour (2013)", "Cache Hidden (2005)", "Force Majeure (2014)", "Frances Ha (2012)",
        "Funny Games (1997)", "Incendies 2010 1080p BluRay x264 AAC - Ozlem", "Pi (1998)", "Primer (2004)", "Roma (2018)",
        "The Dreamers (2003)", "The Lighthouse (2019)", "The Square (2017)",
        "Topsy-Turvy (1999) [1080p] [BluRay] [5.1] [YTS.MX]", "Uncle Vanya (2020)", "Waking Life (2001)",
    ],
    "Indian Films": [
        "Aamis (2019)", "Albert Pinto Ko Gussa Kyun Aata Hai (1980)", "Court (2014)", "Ek Doctor Ki Maut (1990)",
        "Jaane Bhi Do Yaaro (1983)", "Masaan (2015)", "Om-Dar-B-Dar (1988)", "Salaam Bombay! (1988) - Mira Nair",
        "Ship Of Theseus (2012)",
    ],
}


def embed_running():
    return subprocess.run(["pgrep", "-f", "embed-cinema-track.py"], capture_output=True).returncode == 0


def rewrite_records(pairs):
    """pairs: [(old_rel_prefix, new_rel_prefix)] relative to the drive, ending in '/'."""
    def fix(p):
        for o, n in pairs:
            if p.startswith(o):
                return n + p[len(o):]
        return p
    man = os.path.join(HOLD, "manifest.jsonl")
    if os.path.exists(man):
        lines = [json.loads(l) for l in open(man) if l.strip()]
        for e in lines:
            e["item"] = fix(e["item"])
        with open(man + ".tmp", "w") as f:
            f.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in lines)
        os.replace(man + ".tmp", man)
    idx = os.path.join(HOLD, "done-index.json")
    if os.path.exists(idx):
        d = json.load(open(idx))
        d["items"] = {fix(k): v for k, v in d.get("items", {}).items()}   # {"items": {rel: [size, mix]}, "rate": ...}
        with open(idx + ".tmp", "w") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(idx + ".tmp", idx)


def move_comments(names, to_cat):
    c = json.load(open(COMMENTS))
    c.setdefault(to_cat, {})
    for cat in list(c):
        if cat == to_cat:
            continue
        for t in list(c[cat]):
            if t in names:
                c[to_cat][t] = c[cat].pop(t)
    json.dump(c, open(COMMENTS, "w"), ensure_ascii=False, indent=2)


def main():
    dry, undo = "--dry-run" in sys.argv, "--undo" in sys.argv
    if embed_running() and not dry:
        sys.exit("embed-cinema-track.py is running; try again when it has finished")
    if undo:
        rows = [l.rstrip("\n").split("\t") for l in open(UNDO) if l.strip()]
        pairs = []
        for old, new in reversed(rows):
            if os.path.exists(new) and not os.path.exists(old):
                print("back:", os.path.relpath(old, AM))
                if not dry:
                    os.rename(new, old)
                pairs.append(("All Movies/" + os.path.relpath(new, AM) + "/", "All Movies/" + os.path.relpath(old, AM) + "/"))
        if not dry:
            rewrite_records(pairs)
            os.rename(UNDO, UNDO + ".undone")
        return
    pairs, moved, missing = [], [], []
    for cat, names in MOVE.items():
        for n in names:
            old, new = os.path.join(AM, cat, n), os.path.join(AM, DEST, n)
            if not os.path.isdir(old):
                missing.append(cat + "/" + n)
                continue
            if os.path.exists(new):
                missing.append(cat + "/" + n + "  (already in Parallel cinema - left alone)")
                continue
            print("move:", cat + "/" + n)
            if not dry:
                os.rename(old, new)
                with open(UNDO, "a") as f:
                    f.write(old + "\t" + new + "\n")
            pairs.append(("All Movies/%s/%s/" % (cat, n), "All Movies/%s/%s/" % (DEST, n)))
            moved.append(n)
    if not dry:
        rewrite_records(pairs)
        move_comments(set(moved), DEST)
    print("%s %d folders; not found: %s" % ("would move" if dry else "moved", len(moved), missing or "none"))


if __name__ == "__main__":
    main()
