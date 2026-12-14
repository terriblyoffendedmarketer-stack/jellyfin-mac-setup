#!/usr/bin/env python3
# name-monogatari-jellyfin.py — Gives the reorganised Monogatari Series (see organize-monogatari.py) its arc names in
# Jellyfin and locks them: seasons become "01 Bakemonogatari" ... "15 Zoku Owarimonogatari"; episodes in seasons 2-15
# become "<Arc> 1", "<Arc> 2" ... with the wrong online description cleared. Season 1 keeps the online titles
# (TVDB's season 1 IS Bakemonogatari, so they are right). Locked items are never overwritten by later refreshes.
# Only edits metadata (POST /Items/{id}) and removes wrong episode thumbnails (DELETE /Items/{id}/Images/Primary,
# the image only). It never calls DELETE /Items/{id}, which would delete the video file itself.
# Usage: python3 scripts/name-monogatari-jellyfin.py [--dry-run]
# Requires: Jellyfin running on localhost:8096 (login in the script, same as the other tools).
#
# Gotchas:
#   - TVDB numbers the series differently (its season 3 = Second Season), so S03E01 got "Tsubasa Tiger (1)".
#     Names must be set AND LockData=true, or the next metadata refresh brings the TVDB names back.
import json, os, sys, urllib.request

BASE = "http://localhost:8096"
SERIES = "Monogatari Series"
DRY = "--dry-run" in sys.argv


def call(method, path, body=None, tok=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Content-Type", "application/json")
    if tok:
        req.add_header("X-Emby-Token", tok)
    else:
        req.add_header("Authorization", 'MediaBrowser Client="cli", Device="mac", DeviceId="mono-names", Version="1"')
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
        return json.loads(data) if data else None


auth = call("POST", "/Users/authenticatebyname", {"Username": "pjdruck", "Pw": "8544"})
tok, uid = auth["AccessToken"], auth["User"]["Id"]
series = [s for s in call("GET", "/Users/%s/Items?Recursive=true&IncludeItemTypes=Series&Fields=Path" % uid, tok=tok)["Items"]
          if s.get("Path", "").endswith("/TV/" + SERIES)][0]


def save(item_id, change):
    item = call("GET", "/Users/%s/Items/%s" % (uid, item_id), tok=tok)
    item.update(change)
    item["LockData"] = True
    if not DRY:
        call("POST", "/Items/%s" % item_id, item, tok=tok)


arc = {}
for s in call("GET", "/Shows/%s/Seasons?UserId=%s&Fields=Path" % (series["Id"], uid), tok=tok)["Items"]:
    folder = os.path.basename(s["Path"])                      # "03 Nisemonogatari"
    arc[s["IndexNumber"]] = folder.split(" ", 1)[1]
    print("season", s["IndexNumber"], "->", folder)
    save(s["Id"], {"Name": folder, "Overview": ""})

for e in call("GET", "/Shows/%s/Episodes?UserId=%s&Fields=Path" % (series["Id"], uid), tok=tok)["Items"]:
    sn, en = e.get("ParentIndexNumber"), e.get("IndexNumber")
    if sn == 1:
        save(e["Id"], {})                                     # keep the (correct) TVDB title, just lock it
        continue
    name = ("Kizumonogatari Part %d" % en) if sn == 2 else "%s %d" % (arc[sn], en)
    print("  S%02dE%02d %-28s (was %s)" % (sn, en, name, e["Name"]))
    save(e["Id"], {"Name": name, "Overview": ""})
    if not DRY and e.get("ImageTags", {}).get("Primary"):
        call("DELETE", "/Items/%s/Images/Primary" % e["Id"], tok=tok)   # wrong-arc thumbnail (image only)
print("done" + (" (dry run)" if DRY else ""))
