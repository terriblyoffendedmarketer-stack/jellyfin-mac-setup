#!/usr/bin/env python3
# find-missing-films.py — Lists video files on the drive (All Movies + TV) that Jellyfin doesn't know about,
# grouped by folder, and flags category folders that aren't a location of any library.
# Usage: python3 scripts/find-missing-films.py   (Jellyfin running in DRIVE mode)
# Requires: Jellyfin at localhost:8096, user pjdruck. Read-only: changes nothing.
#
# Gotchas:
#   - Skips sidecar/extra files: *.Normalized Stereo.*, *.ldnrm Stereo.*, AppleDouble "._*", samples/trailers.
#   - Compares by full path, so a film counts as known only if Jellyfin indexed that exact file.
import json, os, sys, urllib.request

DRIVE = "/Volumes/Backup Plus"
ROOTS = [os.path.join(DRIVE, "All Movies"), os.path.join(DRIVE, "TV")]
VIDEO = (".mkv", ".mp4", ".avi", ".m4v", ".mov", ".ts", ".wmv", ".webm", ".mpg", ".mpeg", ".m2ts")
H = {"Content-Type": "application/json",
     "X-Emby-Authorization": 'MediaBrowser Client="MissingCheck", Device="Mac", DeviceId="missing-check", Version="1.0"'}

def api(path, data=None, token=None):
    h = dict(H)
    if token: h["X-Emby-Token"] = token
    req = urllib.request.Request("http://localhost:8096" + path, data=json.dumps(data).encode() if data else None, headers=h)
    return json.load(urllib.request.urlopen(req, timeout=60))

tok = api("/Users/AuthenticateByName", {"Username": "pjdruck", "Pw": "8544"})["AccessToken"]
known = set()
start = 0
while True:
    r = api("/Items?Recursive=true&Fields=Path,MediaSources&IncludeItemTypes=Movie,Episode,Video&StartIndex=%d&Limit=1000" % start, token=tok)
    for it in r["Items"]:
        if it.get("Path"): known.add(it["Path"])
        for ms in it.get("MediaSources") or []:
            if ms.get("Path"): known.add(ms["Path"])
    start += 1000
    if start >= r["TotalRecordCount"]: break

locations = set()
for f in api("/Library/VirtualFolders", token=tok):
    locations.update(f["Locations"])

print("Jellyfin knows %d video paths" % len(known))
for root in ROOTS:
    for cat in sorted(os.listdir(root)):
        p = os.path.join(root, cat)
        if not os.path.isdir(p) or cat.startswith("."): continue
        in_lib = any(p == l or p.startswith(l + "/") or l.startswith(p) for l in locations) or root in locations
        missing = []
        total = 0
        for dp, dn, fn in os.walk(p):
            dn[:] = [d for d in dn if not d.startswith(".")]
            for f in fn:
                low = f.lower()
                if f.startswith("._") or not low.endswith(VIDEO): continue
                if "sample" in low or "trailer" in low: continue
                total += 1
                full = os.path.join(dp, f)
                if full not in known: missing.append(os.path.relpath(full, p))
        flag = "" if in_lib else "   <-- NOT A LIBRARY LOCATION"
        print("\n[%s/%s] %d videos, %d missing%s" % (os.path.basename(root), cat, total, len(missing), flag))
        for m in sorted(missing): print("   - " + m)
