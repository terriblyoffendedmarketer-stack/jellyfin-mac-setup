#!/usr/bin/env python3
# embed-cinema-track.py — Adds a dialogue-friendly audio track INSIDE each film/episode file (next to the original
# audio), so the Fire Stick direct-plays it. Replaces the separate ".Normalized Stereo" sidecars, which forced Jellyfin
# to rebuild the stream live and made subtitles drift after rewind/pause/bitrate changes (2026-12-12).
#   - 5.1 stays 5.1 (centre +3 dB, gentle compression); 7.1 -> 5.1; stereo/mono -> stereo with the same compression.
#   - Original video, audio, subtitles, chapters, fonts: copied untouched (-c copy). New track is set as the default.
# Usage:
#   python3 scripts/embed-cinema-track.py --dry-run               # list what it would do, change nothing
#   python3 scripts/embed-cinema-track.py --limit 3               # trial on 3 items
#   caffeinate -i python3 scripts/embed-cinema-track.py           # everything (resumable; skips done items)
#   Free held originals now: python3 scripts/embed-cinema-track.py --purge-only   (down to --hold-gb, default 0)
#   Options: --only movies|tv, --path <folder> (only under it), --hold-gb 0, --min-free-gb 40
# Requires: ffmpeg/ffprobe (Homebrew), the drive at /Volumes/Backup Plus. Python stdlib only.
#
# SAFETY (the user lost ReLIFE/Monogatari and ~40 GB to earlier deletions; nobody watches this run):
#   - A new copy is written next to the original as a hidden temp file, then VERIFIED (duration within 1 s, every
#     original stream present + the new track, size >= original, the last 90 s of video and new audio decode cleanly).
#   - Only then: original -> holding folder (rename, instant), temp -> original name. Same path, so Jellyfin keeps
#     the item and its watch history. Old sidecars of that film also go to holding.
#   - Holding: since 2026-12-14 the user's choice is --hold-gb 0: an original is held only while its film is being
#     swapped and freed right after the new copy passes verify (was a rolling 50 GB; the user found it wasteful).
#     A higher --hold-gb keeps the newest HOLD_GB of originals. Only the oldest, verified
#     entries are purged, by safe_delete(), which refuses anything that isn't a plain file inside the holding folder
#     and listed in the manifest. No rm -r, no wildcards. Every deletion is logged with size.
#   - Stops by itself if free space would drop below MIN_FREE_GB.
#   - Crash between the two renames: recover() at start puts the new copy (or the original) back at the film's path.
#   - The only other removals: its own hidden *.cinema-tmp.* files (remove_own_temp checks the name) and its own
#     staging copies in ~/.cinema-embed-stage (in.*/out.*, Mac SSD).
# Gotchas:
# - Some files hold data past their real end (Cowboy Bebop Dub 21/23: 4x video packets hidden by an mp4 edit
#   list; GiTS SAC 02: audio runs to 2x). -c copy keeps it, so the output is capped with -t <original duration>.
# - Files with the Finder "Locked" flag (uchg) can't be renamed (EPERM): ~120 TV episodes failed on 2026-12-14.
#   It is exFAT's read-only attribute (set by Windows/torrent clients). move_to_holding clears it; the new copy is unlocked.
#   - Staging names carry the PID (in.<pid>.mkv): a fake-drive test once shared in.mkv with the real run and the
#     two swapped files (verify rejected the mix-up). Data/chapter tracks and cover pictures come and go with the
#     muxer, so verify compares stream counts per kind without them. Bilibili mkv may have no duration: timed instead.
#   - Encoder speed was the bottleneck (2026-12-13 timing on Mother, 129 min): aac 384k 5.1 took ~25 min, the
#     copy itself 2.3 min. ac3 448k fixes it. Mixing filters (pan+acompressor) cost nothing (260x realtime).
#   - .avi is first repacked to .mkv (-c copy, no quality loss, ~6-25 s per film; convert_avi), then gets the track
#     like any mkv. AVI can't hold a second track properly, and sidecars make subtitles drift. The .avi goes to
#     holding. Xvid needs -fflags +genpts and mpeg4_unpack_bframes (that filter errors on h264, so mpeg4 only).
#     Files < 50 MB or < 10 min are left alone as broken (Godzilla vs Biollante: 1.5 MB). .ts/.wmv/.mpg still skipped.
#   - Staging: films <= 8 GB are copied to ~/.cinema-embed-stage (Mac SSD), processed there and copied back. Reading
#     and writing the same USB HDD at once thrashed (140 s for a 2.6 GB copy vs 23 s read + ~30 s write).
#   - Redo: a file whose Cinema Dialogue track is from an older MIX_VERSION (manifest "mix" field) is rebuilt from
#     its untouched original track; the old track is dropped. Bump MIX_VERSION to redo everything.
#   - Only one copy per location (lock file <holding>/run.lock; even --dry-run): recover() in a second copy could act
#     on the first copy's item. A ps-based check matched its own sh/caffeinate wrappers; the lock file doesn't.
#   - Subtitle fonts (mkv attachments) must be mapped AFTER the new track: "-map 0" with attachments + a filtered
#     stream fails with "Invalid argument" (all 12 Katanagatari episodes; originals untouched).
#   - mp4 stores the track name as handler_name, not title (first fake-drive test failed verify on it; original safe).
#   - mp4 "data" streams (timecode) can break -c copy; they are dropped (-map -0:d?). Chapters are kept.
#   - Temp names start with "." so Jellyfin ignores them; exFAT "._*" files are skipped everywhere.
import argparse, json, os, shutil, stat, subprocess, sys, time

LAPTOP = "--laptop" in sys.argv          # ~/Movies + ~/TV on the Mac SSD instead of the USB drive
if LAPTOP:
    # Base = home so both ~/Movies and ~/TV mirror cleanly into holding. Holding lives in ~/Movies (hidden).
    DRIVE = os.environ.get("EMBED_DRIVE", os.path.expanduser("~"))   # override ONLY for tests
    ROOTS = {"movies": os.path.join(DRIVE, "Movies"), "tv": os.path.join(DRIVE, "TV")}
    HOLD = os.path.join(DRIVE, "Movies", ".embed-holding")
else:
    DRIVE = os.environ.get("EMBED_DRIVE", "/Volumes/Backup Plus")   # override ONLY for the fake-drive test
    ROOTS = {"movies": os.path.join(DRIVE, "All Movies"), "tv": os.path.join(DRIVE, "TV")}
    HOLD = os.path.join(DRIVE, ".embed-holding")
# laptop folders that are never films (Final Cut / CapCut libraries contain .mp4 media)
EXCLUDE_DIRS = ("capcut", "final cut", "motion templates")
INDEX = os.path.join(HOLD, "done-index.json")   # rel path -> [size, mix]: skip done items without opening them
DEFAULT_RATE = 45.0 if LAPTOP else 115.0       # seconds per GB of film (measured: drive ~117 s/GB, 2026-12-13)
HOLD_ORIG = os.path.join(HOLD, "originals")
MANIFEST = os.path.join(HOLD, "manifest.jsonl")
LOG = os.path.join(HOLD, "embed-run.log")
TITLE = "Cinema Dialogue"
EXTS = (".mkv", ".mp4", ".m4v")
SKIP_EXTS = (".avi", ".ts", ".wmv", ".mpg", ".mpeg", ".m2ts", ".webm", ".mov")
# Tuned 2026-12-13 with mix-compare.py (4 films, 12 excerpts): slow, scene-level compression keeps the "bed" (music,
# effects, LFE, surrounds) at the original's levels (bed bass 35.6->35.8%, surround 15.9->16.8%), dialogue +2.2 dB vs
# the bed, loudness range 18.1->16.3 LU. Fast compressors (attack 5-25 ms) barely moved LRA. No make-up gain: with
# makeup=4.5 peaks hit +12 dBFS (clipping); the limiter keeps peaks <= -1 dBFS.
# MIX VERSION 2 ("version 4" in the listening tests, chosen by the user 2026-12-13 over Original / New mix (v1) /
# Gentler / +impact): gentle compression (ratio 2) + voice clarity (+4 dB around 3 kHz on the dialogue part only:
# the middle of a stereo mix, the centre channel of 5.1), dialogue 2 dB lower than plain Gentler.
# v1 (ratio 4, threshold 0.05) lifted background chatter too much ("stabby"); slower attack (300 ms) was inaudible.
MIX_VERSION = 2
COMP = ("acompressor=threshold=0.07:ratio=2:attack=80:release=2000:makeup=1:knee=8,volume=3dB,"
        "alimiter=limit=0.891:attack=5:release=50:level=disabled")
CLARITY = "equalizer=f=3000:t=o:w=1.5:g=4:c=%s"
TARGET_LUFS = -26.0   # pre-gain target (v1 used -24): films arrive between ~-29 (Pulp Fiction) and ~-14 (Dunkirk)
# Stereo gets NO middle boost: in stereo the music sits in the middle too, and +3 dB mid halved the width
# (side share 6.2 -> 3.2% on Pulp Fiction/Django/Inception/Pather Panchali). 5.1 keeps the +3 dB centre.
MIX = {
    "5.1": "pan=5.1|FL=FL|FR=FR|FC=1.41*FC|LFE=LFE|BL=BL|BR=BR," + CLARITY % "FC" + "," + COMP,
    "7.1": "pan=5.1|FL=FL|FR=FR|FC=1.41*FC|LFE=LFE|BL=0.707*BL+0.707*SL|BR=0.707*BR+0.707*SR," + CLARITY % "FC" + "," + COMP,
    "stereo": "aformat=channel_layouts=stereo,stereotools=mode=lr>ms," + CLARITY % "FL" +   # FL = mid after lr>ms
              ",stereotools=mode=ms>lr," + COMP,
}
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from loudness_estimate import estimate as estimate_lufs, duration as duration_of   # 10 x 15 s samples, ~5 s per film
# 5.1 -> Dolby Digital (ac3): 61x realtime even with the Mac loaded vs 4x for ffmpeg's aac; native soundbar format,
# Fire Stick passes it through. Stereo -> Apple's AAC encoder (aac_at): better than ffmpeg aac and ~4x faster.
# Stereo is Dolby Digital 2.0 too (224k, broadcast standard): aac_at spent 211 of 216 s on one 24-min episode
# with the Mac loaded; ac3 encodes ~4x faster.
CODEC = {"5.1": ("ac3", "448k"), "7.1": ("ac3", "448k"), "stereo": ("ac3", "224k")}
STAGE = os.path.expanduser("~/.cinema-embed-stage")   # Mac SSD staging; same-disk read+write on the USB HDD thrashes
STAGE_MAX_GB = 0.0 if LAPTOP else 8.0         # laptop files are already on the SSD


def remove_own_temp(tmp):
    base = os.path.basename(tmp)
    if not (base.startswith(".") and ".cinema-tmp." in base and os.path.isfile(tmp)):
        raise RuntimeError("REFUSED temp delete: %s" % tmp)
    os.remove(tmp)


def log(msg):
    line = "%s %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg)
    print(line, flush=True)
    with open(LOG, "a") as f:
        f.write(line + "\n")


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path],
                         capture_output=True, text=True, errors="replace", timeout=300).stdout
    info = json.loads(out or "{}")
    fmt = info.get("format")
    if fmt is not None:
        try:
            float(fmt.get("duration", "N/A"))
        except ValueError:                       # header has no duration (Bilibili XCoder mkv): time it instead
            fmt["duration"] = str(duration_of(path))
    return info


def free_gb():
    return shutil.disk_usage(DRIVE).free / 1e9


# ---------- holding folder + the ONLY delete in this script ----------
def manifest_entries():
    if not os.path.exists(MANIFEST):
        return []
    return [json.loads(l) for l in open(MANIFEST) if l.strip()]


def manifest_write(entries):
    tmp = MANIFEST + ".tmp"
    with open(tmp, "w") as f:
        for e in entries:
            f.write(json.dumps(e) + "\n")
    os.replace(tmp, MANIFEST)


def safe_delete(path, entry_files):
    real = os.path.realpath(path)
    hold_real = os.path.realpath(HOLD_ORIG) + os.sep
    if not real.startswith(hold_real):
        raise RuntimeError("REFUSED delete outside holding: %s" % path)
    if path not in entry_files or os.path.islink(path) or not os.path.isfile(path):
        raise RuntimeError("REFUSED delete (not a plain listed file): %s" % path)
    size = os.path.getsize(path)
    os.remove(path)
    log("Freed old backup copy (%.2f GB): %s" % (size / 1e9, os.path.relpath(path, HOLD_ORIG)))


def purge_holding(hold_gb, need_gb=0.0):
    """Delete oldest verified originals until holding <= hold_gb and free space >= need_gb."""
    entries = manifest_entries()
    held = sum(e["bytes"] for e in entries if not e.get("purged")) / 1e9
    for e in entries:
        if held <= hold_gb and free_gb() >= need_gb:
            break
        if e.get("purged") or not e.get("verified"):
            continue
        for p in e["files"]:
            if os.path.exists(p):
                safe_delete(p, e["files"])
        e["purged"] = True
        held -= e["bytes"] / 1e9
        manifest_write(entries)


def unlock(p):
    fl = os.stat(p).st_flags
    if fl & stat.UF_IMMUTABLE:
        os.chflags(p, fl & ~stat.UF_IMMUTABLE)


def move_to_holding(paths, item):
    moved = []
    for p in paths:
        dest = os.path.join(HOLD_ORIG, os.path.relpath(p, DRIVE))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.exists(dest):
            dest += ".%d" % int(time.time())
        unlock(p)                              # Finder "Locked" (uchg) blocks rename; holding copy stays unlocked so purge works
        os.rename(p, dest)
        moved.append(dest)
    entries = manifest_entries()
    entries.append({"item": item, "files": moved, "bytes": sum(os.path.getsize(m) for m in moved), "mix": MIX_VERSION,
                    "verified": True, "purged": False, "time": time.strftime("%Y-%m-%d %H:%M:%S")})
    manifest_write(entries)
    return moved


# ---------- fast skip index + time estimate ----------
def index_load():
    try:
        return json.load(open(INDEX))
    except Exception:
        return {"items": {}, "rate": DEFAULT_RATE}


def index_save(idx):
    tmp = INDEX + ".tmp"
    json.dump(idx, open(tmp, "w"))
    os.replace(tmp, INDEX)


def fmt_dur(sec):
    sec = int(sec)
    return "%dh %02dm" % (sec // 3600, sec % 3600 // 60) if sec >= 3600 else "%d min" % max(1, round(sec / 60))


def file_mix(info):
    t = {k.lower(): v for k, v in ((info.get("format") or {}).get("tags") or {}).items()}
    try:
        return int(t.get("cinema_dialogue_mix", 1))
    except ValueError:
        return 1


# ---------- work ----------
def is_ours(stream):
    t = stream.get("tags") or {}
    return TITLE in (t.get("title"), t.get("handler_name"), t.get("name"))   # mp4 keeps it as handler_name


def layout(stream):
    ch = stream.get("channels", 2)
    if ch == 6:
        return "5.1"
    if ch == 8:
        return "7.1"
    return "stereo"


def current_version_items():
    """Items whose newest manifest entry was made with the current mix."""
    return {e["item"] for e in manifest_entries() if e.get("mix", 1) >= MIX_VERSION}


def tracks_to_process(info, redo=False):
    audio = [s for s in info.get("streams", []) if s["codec_type"] == "audio"]
    if any(is_ours(s) for s in audio) and not redo:
        return None                                                       # already done
    pick, langs = [], set()
    for i, s in enumerate(audio):
        if is_ours(s):
            continue                                                      # redo: rebuild from the untouched original
        t = (s.get("tags") or {})
        if "comment" in (t.get("title") or "").lower():
            continue
        lang = t.get("language", "und")
        if lang in langs:
            continue
        langs.add(lang)
        pick.append((i, s, lang))
        if len(pick) == 2:
            break
    return pick


def sidecars_of(video):
    d, base = os.path.dirname(video), os.path.splitext(os.path.basename(video))[0]
    out = []
    for f in os.listdir(d):
        if f.startswith(base + ".") and f.endswith(".aac") and not f.startswith("._") and \
                (".Normalized Stereo." in f or ".ldnrm Stereo." in f):
            out.append(os.path.join(d, f))
    return out


def verify(orig_info, new_path, n_new, n_removed=0):
    new = probe(new_path)
    od, nd = float(orig_info["format"]["duration"]), float(new.get("format", {}).get("duration", 0))
    if abs(od - nd) > 1.0:
        return "duration %.1f vs %.1f" % (nd, od)
    def kinds(streams):                          # compare per kind: data tracks (chapters, mp4 text) and cover
        c = {}                                   # pictures come and go with the muxer, so they are not counted
        for s in streams:
            if s["codec_type"] == "data" or s.get("disposition", {}).get("attached_pic") or \
                    s.get("codec_name") in ("mjpeg", "png", "bmp", "gif"):   # mkv cover.jpg loses its cover flag
                continue
            c[s["codec_type"]] = c.get(s["codec_type"], 0) + 1
        return c
    want, got = kinds(orig_info["streams"]), kinds(new["streams"])
    want["audio"] = want.get("audio", 0) + n_new - n_removed
    if want != got:
        return "streams %s vs expected %s" % (got, want)
    added = [s for s in new["streams"] if s["codec_type"] == "audio" and is_ours(s)]
    if len(added) != n_new:
        return "new track missing"
    if not n_removed and os.path.getsize(new_path) < int(orig_info["format"]["size"]):
        return "smaller than original"
    tail = max(0, od - 20)        # last 20 s: proves the copy is complete to the end (90 s cost minutes of HEVC decode)
    for sel in ["0:v:0"] + ["0:%d" % s["index"] for s in added]:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(tail), "-i", new_path, "-map", sel, "-f", "null", "-"],
                           capture_output=True, text=True, errors="replace", timeout=600)
        if r.returncode != 0 or "rror" in r.stderr:
            return "tail decode failed on %s: %s" % (sel, r.stderr.strip()[:200])
    return None


def process(video, args, info=None):
    info = info or probe(video)
    if not info.get("streams"):
        return "skip", "unreadable"
    rel = os.path.relpath(video, DRIVE)
    audio_all = [s for s in info["streams"] if s["codec_type"] == "audio"]
    old_ours = [j for j, s in enumerate(audio_all) if is_ours(s)]
    redo = bool(old_ours) and file_mix(info) < MIX_VERSION and rel not in args.current_items
    picks = tracks_to_process(info, redo)
    if picks is None or (old_ours and not redo):
        return "skip", "already has %s" % TITLE
    if not picks:
        return "skip", "no audio"
    size_gb = int(info["format"]["size"]) / 1e9
    need = args.min_free_gb + size_gb * 1.2
    if free_gb() < need:
        purge_holding(args.hold_gb, need)
        if free_gb() < need:
            return "stop", "free %.0f GB < needed %.0f GB" % (free_gb(), need)
    if args.dry_run:
        return "dry", ("REDO " if redo else "") + ", ".join("%s %s->%s" % (l, s.get("channels"), layout(s)) for _, s, l in picks)

    d, name = os.path.dirname(video), os.path.basename(video)
    tmp = os.path.join(d, "." + name + ".cinema-tmp" + os.path.splitext(name)[1])
    n_audio = len(audio_all) - len(old_ours)          # audio kept from the input (old Cinema Dialogue dropped)
    fc, cmd_maps, cmd_codec = [], [], []
    t_l0 = time.time()
    for k, (i, s, lang) in enumerate(picks):
        lay = layout(s)
        gain = max(-12.0, min(12.0, TARGET_LUFS - estimate_lufs(video, i)))
        fc.append("[0:a:%d]volume=%.1fdB,%s[c%d]" % (i, gain, MIX[lay], k))
        cmd_maps += ["-map", "[c%d]" % k]
        o = n_audio + k
        cmd_codec += ["-c:a:%d" % o, CODEC[lay][0], "-b:a:%d" % o, CODEC[lay][1],
                      "-metadata:s:a:%d" % o, "title=" + TITLE, "-metadata:s:a:%d" % o, "handler_name=" + TITLE,
                      "-metadata:s:a:%d" % o, "language=" + lang,
                      "-disposition:a:%d" % o, "default" if k == 0 else "0"]
    for j in range(n_audio):
        cmd_codec += ["-disposition:a:%d" % j, "0"]
    t_lvl = time.time() - t_l0
    staged = size_gb <= STAGE_MAX_GB and shutil.disk_usage(os.path.expanduser("~")).free / 1e9 > size_gb * 2.5 + 5
    src, out = video, tmp
    if staged:
        os.makedirs(STAGE, exist_ok=True)
        src = os.path.join(STAGE, "in.%d%s" % (os.getpid(), os.path.splitext(name)[1]))     # per-run names: a test
        out = os.path.join(STAGE, "out.%d%s" % (os.getpid(), os.path.splitext(name)[1]))   # run once swapped files
        shutil.copyfile(video, src)
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-filter_complex", ";".join(fc),
           "-map", "0", "-map", "-0:d?", "-map", "-0:t?"] + sum([["-map", "-0:a:%d" % j] for j in old_ours], []) + cmd_maps + ["-map", "0:t?", "-c", "copy"] + cmd_codec + \
          ["-metadata", "cinema_dialogue_mix=%d" % MIX_VERSION] + \
          ["-t", "%.3f" % float(info["format"]["duration"])] + \
          (["-movflags", "+faststart+use_metadata_tags"] if name.lower().endswith((".mp4", ".m4v")) else []) + [out]
    t0 = time.time()
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace")
    if staged:
        if r.returncode == 0:
            shutil.copyfile(out, tmp)          # write back to the drive under the hidden temp name
        for f in (src, out):
            if os.path.exists(f) and os.path.dirname(f) == STAGE:
                os.remove(f)                   # staging copies on the Mac SSD only
    t_write = time.time() - t0
    if r.returncode != 0:
        if os.path.exists(tmp):
            remove_own_temp(tmp)
        return "fail", "ffmpeg: " + r.stderr.strip()[-300:]
    t1 = time.time()
    problem = verify(info, tmp, len(picks), len(old_ours))
    t_verify = time.time() - t1
    if problem:
        remove_own_temp(tmp)
        return "fail", "verify: " + problem
    move_to_holding([video] + sidecars_of(video), rel)
    os.rename(tmp, video)

    purge_holding(args.hold_gb)
    return "done", ("redo v%d " % MIX_VERSION if redo else "") + "%.1f GB in %ds (level+write %ds, verify %ds), %s" % (size_gb, time.time() - t0 + t_lvl, t_write + t_lvl, t_verify,
                                             ", ".join("%s %s" % (l, layout(s)) for _, s, l in picks))


def verify_remux(orig_info, new_path):
    new = probe(new_path)
    od, nd = float(orig_info["format"]["duration"]), float((new.get("format") or {}).get("duration", 0))
    if abs(od - nd) > 1.0:
        return "duration %.1f vs %.1f" % (nd, od)
    def kinds(streams):
        c = {}
        for s in streams:
            if s["codec_type"] != "data" and not s.get("disposition", {}).get("attached_pic"):
                c[s["codec_type"]] = c.get(s["codec_type"], 0) + 1
        return c
    if kinds(orig_info["streams"]) != kinds(new["streams"]):
        return "streams %s vs %s" % (kinds(new["streams"]), kinds(orig_info["streams"]))
    if os.path.getsize(new_path) < 0.9 * int(orig_info["format"]["size"]):   # mkv overhead is smaller than avi's
        return "much smaller than original"
    for sel in ["0:v:0"] + ["0:a:%d" % i for i, _ in enumerate(s for s in new["streams"] if s["codec_type"] == "audio")]:
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(max(0, od - 20)), "-i", new_path, "-map", sel,
                            "-f", "null", "-"], capture_output=True, text=True, errors="replace", timeout=600)
        if r.returncode != 0 or "rror" in r.stderr:
            return "tail decode failed on %s: %s" % (sel, r.stderr.strip()[:200])
    return None


def convert_avi(avi, args):
    """Repack an .avi into an .mkv next to it (streams copied untouched), verify, original .avi -> holding."""
    info = probe(avi)
    try:
        dur, size = float(info["format"]["duration"]), int(info["format"]["size"])
    except (KeyError, ValueError, TypeError):
        return "skip", "unreadable: re-download"
    if size < 50e6 or dur < 600:
        return "skip", "too small to be a whole film (%.0f MB, %.0f min): re-download" % (size / 1e6, dur / 60)
    d, name = os.path.dirname(avi), os.path.basename(avi)
    mkv_name = os.path.splitext(name)[0] + ".mkv"
    mkv = os.path.join(d, mkv_name)
    if os.path.exists(mkv):
        return "skip", "an .mkv with the same name already exists"
    if args.dry_run:
        return "dry", "would repack to .mkv (%.1f GB)" % (size / 1e9)
    need = args.min_free_gb + size / 1e9 * 1.2
    if free_gb() < need:
        purge_holding(args.hold_gb, need)
        if free_gb() < need:
            return "stop", "free %.0f GB < needed %.0f GB" % (free_gb(), need)
    vcodec = next((s.get("codec_name") for s in info["streams"] if s["codec_type"] == "video"), "")
    bsf = ["-bsf:v", "mpeg4_unpack_bframes"] if vcodec == "mpeg4" else []
    tmp = os.path.join(d, "." + mkv_name + ".cinema-tmp.mkv")
    staged = size / 1e9 <= STAGE_MAX_GB and shutil.disk_usage(os.path.expanduser("~")).free / 1e9 > size / 1e9 * 2 + 5
    out = os.path.join(STAGE, "remux.%d.mkv" % os.getpid()) if staged else tmp
    if staged:
        os.makedirs(STAGE, exist_ok=True)
    t0 = time.time()
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-fflags", "+genpts", "-i", avi, "-map", "0", "-c", "copy"]
                       + bsf + [out], capture_output=True, text=True, errors="replace")
    if staged:
        if r.returncode == 0:
            shutil.copyfile(out, tmp)
        if os.path.exists(out) and os.path.dirname(out) == STAGE:
            os.remove(out)                     # staging copy on the Mac SSD only
    if r.returncode != 0:
        if os.path.exists(tmp):
            remove_own_temp(tmp)
        return "fail", "repack: " + r.stderr.strip()[-300:]
    problem = verify_remux(info, tmp)
    if problem:
        remove_own_temp(tmp)
        return "fail", "repack verify: " + problem
    move_to_holding([avi] + sidecars_of(avi), os.path.relpath(mkv, DRIVE))
    os.rename(tmp, mkv)
    return "done", "%.1f GB repacked in %ds" % (size / 1e9, time.time() - t0)


def recover():
    """A crash between the two renames leaves the film's path empty. Put the new copy (or the original) back."""
    for e in manifest_entries():
        video = os.path.join(DRIVE, e["item"])
        if os.path.exists(video) or e.get("purged"):
            continue
        d, name = os.path.dirname(video), os.path.basename(video)
        tmp = os.path.join(d, "." + name + ".cinema-tmp" + os.path.splitext(name)[1])
        if os.path.exists(tmp):
            os.rename(tmp, video)
            log("RECOVERED (new copy put in place) %s" % e["item"])
        elif e["files"] and os.path.exists(e["files"][0]):
            if e["files"][0].lower().endswith(".avi") and not video.lower().endswith(".avi"):
                video = os.path.splitext(video)[0] + ".avi"     # crash mid-repack: put the .avi back as .avi
            os.rename(e["files"][0], video)
            log("RECOVERED (original put back) %s" % e["item"])


LOCK = os.path.join(HOLD, "run.lock")


def another_instance_running():
    """Two copies on the SAME location could 'recover' an item the other is between renames on. A laptop run and a
    drive run touch different files and may run together. The lock file holds the PID of the running copy."""
    try:
        pid = int(open(LOCK).read().strip())
        os.kill(pid, 0)                                  # raises if that process is gone
        cmd = subprocess.run(["ps", "-o", "args=", "-p", str(pid)], capture_output=True, text=True, errors="replace").stdout
        return "embed-cinema-track.py" in cmd and pid != os.getpid()
    except (OSError, ValueError):
        return False                                     # no lock, or a stale one from a crash


def take_lock():
    os.makedirs(HOLD, exist_ok=True)
    with open(LOCK, "w") as f:
        f.write(str(os.getpid()))
    import atexit
    atexit.register(lambda: os.path.exists(LOCK) and open(LOCK).read().strip() == str(os.getpid())
                    and os.remove(LOCK))                 # only our own lock file


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--only", choices=["movies", "tv"])
    ap.add_argument("--path")
    ap.add_argument("--hold-gb", type=float, default=0)
    ap.add_argument("--min-free-gb", type=float, default=5 if LAPTOP else 40)
    ap.add_argument("--laptop", action="store_true", help="~/Movies + ~/TV instead of the drive")
    ap.add_argument("--estimate", action="store_true", help="only list what needs doing and how long it would take")
    ap.add_argument("--purge-only", action="store_true", help="free held originals down to --hold-gb, then stop")
    args = ap.parse_args()
    if another_instance_running():
        sys.exit("ALREADY RUNNING on %s (another window or the overnight run). Progress: tail -3 \"%s\"" % (
            "the laptop" if LAPTOP else "the drive", LOG))
    if not os.path.isdir(ROOTS["movies"]):
        sys.exit("folder not found: %s%s" % (ROOTS["movies"], "" if LAPTOP else " (drive not plugged in?)"))
    args.current_items = current_version_items()   # anything with an older-mix track gets redone
    take_lock()
    os.makedirs(HOLD_ORIG, exist_ok=True)
    recover()
    if args.purge_only:
        before = free_gb()
        purge_holding(args.hold_gb)
        log("=== purge-only: freed %.1f GB of held originals, free now %.0f GB" % (free_gb() - before, free_gb()))
        return
    roots = [ROOTS[args.only]] if args.only else [ROOTS["movies"], ROOTS["tv"]]
    if args.path:
        roots = [args.path]
    todo, skipped_ext = [], []
    for root in roots:
        for dp, dn, fn in os.walk(root):
            dn[:] = sorted(d for d in dn if not d.startswith(".") and d.lower() not in ("extras", "featurettes")
                           and not d.lower().endswith((".localized", ".fcpbundle", ".app"))
                           and not any(x in d.lower() for x in EXCLUDE_DIRS))
            for f in sorted(fn):
                low = f.lower()
                if f.startswith(".") or "sample" in low or "trailer" in low or ".partial." in low:
                    continue
                if low.endswith(EXTS):
                    todo.append(os.path.join(dp, f))
                elif low.endswith(SKIP_EXTS):
                    skipped_ext.append(os.path.join(dp, f))
    # AVI: repack to mkv first (lossless), then the mkv joins the to-do list like any other film.
    avis = [p for p in skipped_ext if p.lower().endswith(".avi")]
    skipped_ext = [p for p in skipped_ext if not p.lower().endswith(".avi")]
    for k, a in enumerate(avis, 1):
        try:
            st, msg = convert_avi(a, args) if not args.estimate else ("dry", "would repack to .mkv")
        except Exception as e:
            st, msg = "fail", "exception: %s" % e
            if "REFUSED" in str(e):
                log("SAFETY STOP: " + str(e))
                return
        if st != "skip" or not os.path.exists(os.path.splitext(a)[0] + ".mkv"):
            log("%-4s AVI [%d/%d] %s | %s" % (st.upper(), k, len(avis), os.path.relpath(a, DRIVE), msg))
        if st == "done":
            todo.append(os.path.splitext(a)[0] + ".mkv")
        if st == "stop":
            break
    # Fast skip: items recorded as done (same size, current mix) are not opened at all. Others are probed once.
    idx = index_load()
    work, fast = [], 0
    for v in todo:
        rel = os.path.relpath(v, DRIVE)
        rec = idx["items"].get(rel)
        size = os.path.getsize(v)
        if rec and rec[0] == size and rec[1] >= MIX_VERSION:
            fast += 1
            continue
        info = probe(v)
        audio = [s for s in info.get("streams", []) if s["codec_type"] == "audio"]
        if any(is_ours(s) for s in audio) and (file_mix(info) >= MIX_VERSION or rel in args.current_items):
            idx["items"][rel] = [size, MIX_VERSION]          # already current: remember, never open again
            fast += 1
            continue
        work.append((v, info, size))
    if not args.dry_run:
        index_save(idx)
    total_gb = sum(w[2] for w in work) / 1e9
    est = total_gb * idx.get("rate", DEFAULT_RATE)
    log("=== run start (%s): %d to do (%.0f GB), %d already done, %d skipped by type, free %.0f GB%s" %
        ("laptop" if LAPTOP else "drive", len(work), total_gb, fast, len(skipped_ext), free_gb(),
         " (DRY RUN)" if args.dry_run else ""))
    if work:
        log("=== estimate: about %s (finish around %s). It refines as it goes." %
            (fmt_dur(est), time.strftime("%a %H:%M", time.localtime(time.time() + est))))
    if args.estimate:
        for v, _, size in work:
            print("   %5.1f GB  %s" % (size / 1e9, os.path.relpath(v, DRIVE)))
        return
    counts, n, left_gb, t_start = {}, 0, total_gb, time.time()
    for k, (v, info, size) in enumerate(work, 1):
        t_item = time.time()
        try:
            st, msg = process(v, args, info)
        except Exception as e:                       # never let one file stop the night
            st, msg = "fail", "exception: %s" % e
            if "REFUSED" in str(e):
                log("SAFETY STOP: " + str(e))
                break
        counts[st] = counts.get(st, 0) + 1
        left_gb -= size / 1e9
        if st == "done" and size > 2e8:              # learn the real speed (seconds per GB), smoothed
            idx["rate"] = 0.8 * idx.get("rate", DEFAULT_RATE) + 0.2 * (time.time() - t_item) / (size / 1e9)
        if st == "done":
            idx["items"][os.path.relpath(v, DRIVE)] = [os.path.getsize(v), MIX_VERSION]
        if not args.dry_run:
            index_save(idx)
        left = left_gb * idx.get("rate", DEFAULT_RATE)
        if st != "skip" or args.dry_run:
            log("%-4s [%d/%d] %s | %s | ~%s left" % (st.upper(), k, len(work), os.path.relpath(v, DRIVE), msg,
                                                      fmt_dur(left)))
        if st == "stop":
            break
        if st in ("done", "dry"):
            n += 1
            if args.limit and n >= args.limit:
                break
    log("=== run end: %s, free %.0f GB" % (counts, free_gb()))


if __name__ == "__main__":
    main()
