#!/usr/bin/env python3
# find-subs.py — Finds an English subtitle file that actually fits a film: searches OpenSubtitles (exact file hash
#   first, then the film's IMDb id from Jellyfin), downloads up to 10 single-file candidates, strips ad cues, and
#   measures each against the film's speech (measure-sub-offset.py). Picks the best candidate that is IN SYNC as is,
#   or after one smooth correction (offset/drift). Installs it under the existing subtitle's name (old file to the
#   drive Trash) only with --install; otherwise just reports.
# Usage: PY=~/Documents/"Claude Code"/Automatic-subtitle-sync/.venv/bin/python
#        $PY scripts/find-subs.py [--install] "<film>" ["<existing.srt>"]
# Requires: the Automatic-subtitle-sync venv (silero-vad), Jellyfin token in $JF_TOKEN / $JF_USER (for the IMDb id).
#
# Gotchas:
# - OpenSubtitles legacy REST (rest.opensubtitles.org) needs X-User-Agent: TemporaryUserAgent; no key.
# - Downloads are gzip; text is often cp1252 / euc-kr: try utf-8, then cp1252.
# - Multi-CD files (CD1/CD2) only cover half a film: skipped.
# - English Whisper/word alignment can't check English subs on non-English audio: speech timing (VAD) is the check.
import gzip, importlib.util, json, os, re, shutil, struct, sys, tempfile, urllib.parse, urllib.request

REPO = os.path.expanduser("~/jellyfin-mac-setup/scripts")
spec = importlib.util.spec_from_file_location("mso", os.path.join(REPO, "measure-sub-offset.py"))
mso = importlib.util.module_from_spec(spec); spec.loader.exec_module(mso)
UA = {"X-User-Agent": "TemporaryUserAgent", "User-Agent": "TemporaryUserAgent"}
TRASH = "/Volumes/Backup Plus/.Trashes/501"
AD = re.compile(r"opensubtitles|osdb\.link|advertise your product|subtitles by|www\.|\.com|\.org", re.I)


def ohash(p):
    sz = os.path.getsize(p); h = sz
    with open(p, "rb") as fh:
        for off in (0, max(0, sz - 65536)):
            fh.seek(off)
            for (x,) in struct.iter_unpack("<q", fh.read(65536)):
                h = (h + x) & 0xFFFFFFFFFFFFFFFF
    return "%016x" % h, sz


def get(url):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40))


def imdb_of(film):
    tok, uid = os.environ.get("JF_TOKEN"), os.environ.get("JF_USER")
    q = urllib.parse.quote(os.path.splitext(os.path.basename(film))[0][:40])
    r = urllib.request.Request("http://localhost:8096/Users/%s/Items?IncludeItemTypes=Movie&Recursive=true&Fields=Path,ProviderIds&Limit=5000" % uid,
                               headers={"X-Emby-Token": tok})
    for i in json.load(urllib.request.urlopen(r, timeout=60))["Items"]:
        if i.get("Path") == film:
            return (i.get("ProviderIds") or {}).get("Imdb", "").replace("tt", "")
    return ""


def candidates(film):
    h, sz = ohash(film)
    seen, out = set(), []
    urls = ["https://rest.opensubtitles.org/search/moviebytesize-%d/moviehash-%s/sublanguageid-eng" % (sz, h)]
    imdb = imdb_of(film)
    if imdb:
        urls.append("https://rest.opensubtitles.org/search/imdbid-%s/sublanguageid-eng" % imdb)
    for u in urls:
        try:
            for x in get(u):
                if x.get("IDSubtitleFile") in seen or x.get("SubSumCD", "1") != "1" or x.get("SubFormat") not in ("srt",):
                    continue
                seen.add(x.get("IDSubtitleFile")); out.append(x)
        except Exception as e:
            print("  search failed:", e)
    out.sort(key=lambda x: (x.get("MatchedBy") != "moviehash", -int(x.get("SubDownloadsCnt") or 0)))
    return out[:10], imdb


def fetch(x, d):
    raw = gzip.decompress(urllib.request.urlopen(urllib.request.Request(x["SubDownloadLink"], headers=UA), timeout=60).read())
    for enc in ("utf-8-sig", "cp1252"):
        try:
            txt = raw.decode(enc); break
        except UnicodeDecodeError:
            continue
    bl = [b for b in mso.blocks(txt) if not AD.search(b[2])]
    p = os.path.join(d, "cand-%s.srt" % x["IDSubtitleFile"])
    mso.write_srt(p, bl)
    return p, bl


def main():
    install = "--install" in sys.argv
    burned = "/Volumes/Backup Plus/.embed-holding/burned-in-english.txt"   # English burned into the picture: no .srt
    args = [a for a in sys.argv[1:] if a != "--install"]
    film = args[0]
    if os.path.exists(burned) and film in {l.strip() for l in open(burned, encoding="utf-8")}:
        print("  RESULT: English subtitles are burned into the picture; no file needed"); return
    existing = args[1] if len(args) > 1 else None
    work = os.path.join(os.path.expanduser("~/Documents/Claude Code/Automatic-subtitle-sync/work"),
                        re.sub(r"[^\w() .-]", "_", os.path.basename(os.path.dirname(film))), "candidates")
    os.makedirs(work, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        mask = mso.speech_mask(film, tmp)
    cands, imdb = candidates(film)
    print("%s | imdb %s | %d candidates" % (os.path.basename(film), imdb or "?", len(cands)))
    best = None
    pool = []
    if existing and os.path.exists(existing):              # the current file competes too (fixed if it can be)
        pool.append(({"SubFileName": "CURRENT " + os.path.basename(existing)},
                     mso.blocks(open(existing, encoding="utf-8", errors="replace").read())))
    for x in cands:
        try:
            pool.append((x, fetch(x, work)[1]))
        except Exception as e:
            print("  download failed:", e)
    for x, bl in pool:
        if len(bl) < 100:
            continue
        v, off, score, _ = mso.measure(mask, [(a, b) for a, b, _ in bl])
        fixed, how = bl, "as is"
        if not v.startswith("IN SYNC"):
            c = mso.corrected(mask, bl)
            if c and mso.measure(mask, [(a, b) for a, b, _ in c])[0] == "IN SYNC":
                fixed, how = c, "after smooth fix (was %s)" % v
            else:
                fixed = None
        print("  %-60.60s %s | match %.2f | %s" % (x.get("SubFileName"), v, score, how if fixed else "unusable"))
        cur = x.get("SubFileName", "").startswith("CURRENT ")
        if fixed and score >= 0.45:
            key = (how == "as is", score + (0.05 if cur else 0))   # the current file wins ties: no swap for a hair
            if not best or key > best[4]:
                best = (fixed, score, how, x.get("SubFileName"), key, cur)
    if not best:
        print("  RESULT: no candidate fits this film"); return
    print("  RESULT: best = %s (match %.2f, %s)" % (best[3], best[1], best[2]))
    if best[5] and best[2] == "as is":
        print("  RESULT: current file already fits; nothing to change"); return
    if install:
        target = existing or os.path.splitext(film)[0] + ".en.srt"
        tmpf = target + ".new.tmp"; mso.write_srt(tmpf, best[0])
        if os.path.exists(target):
            shutil.copy2(target, os.path.join(work, "replaced-" + os.path.basename(target)))
            os.makedirs(TRASH, exist_ok=True)
            dst = os.path.join(TRASH, os.path.basename(target)); n = 1
            while os.path.exists(dst):
                b, e = os.path.splitext(os.path.basename(target)); dst = os.path.join(TRASH, "%s %d%s" % (b, n, e)); n += 1
            shutil.move(target, dst)
        os.rename(tmpf, target)
        print("  INSTALLED as", os.path.basename(target))


if __name__ == "__main__":
    main()
