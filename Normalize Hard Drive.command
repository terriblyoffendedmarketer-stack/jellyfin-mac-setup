#!/bin/bash
# Normalize Hard Drive.command — Double-click to give NEW films/episodes on the hard drive the "Cinema Dialogue" track
# (clearer dialogue, same immersion) INSIDE the file. Films already done are skipped without being opened.
# Shows how many items need doing and roughly how long it will take before it starts, then a running "~time left".
#
# Usage: double-click in Finder (copies in ~/Movies, on the drive root and in "All Movies"), or:
#        bash ~/Movies/"Normalize Hard Drive.command"
# Requires: the Seagate drive at /Volumes/Backup Plus, ffmpeg/ffprobe (Homebrew), python3.
#   Scripts: ~/jellyfin-mac-setup/scripts on the home Mac; on any other Mac, the copy on the drive in
#   "/Volumes/Backup Plus/.jellyfin-tools" (refreshed from the repo every time it runs on the home Mac).
#
# Gotchas:
# - Replaced the sidecar version (archive/2026-12-13 sidecar era/): sidecars made subtitles drift on the Fire Stick.
# - Safe to close the window anytime: it continues where it left off next time. Only one run per location: if the
#   overnight run is going, this window just shows its progress.
# - Each film takes ~2 min per GB on the USB drive (it learns the real speed; estimate gets better each run).
# - Edit ~/Movies/<this file> only by replacing it (cp to temp + mv): bash reads a running script as it goes.
# - Other computers: Mac only (.command). Needs ffmpeg + python3 there; the drive must mount as "Backup Plus".
#   Done-records live on the drive, so films done on any Mac are skipped on every Mac.
# - Keep the charger in for long runs: at 1% battery the Mac hibernates and the run stops (2026-12-13).

set -uo pipefail
DRIVE="/Volumes/Backup Plus"
REPO_SCRIPTS="$HOME/jellyfin-mac-setup/scripts"
DRIVE_TOOLS="$DRIVE/.jellyfin-tools"
TOOL_FILES=(embed-cinema-track.py loudness_estimate.py)
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"   # Finder-launched shells may lack Homebrew
LOG="$DRIVE/.embed-holding/embed-run.log"
pause_exit() { echo ""; read -p "Press Enter to close..."; exit "${1:-0}"; }

if [ ! -d "$DRIVE/All Movies" ]; then
    echo "The hard drive isn't connected (looking for $DRIVE)."
    echo "Plug it in, wait for it to appear in Finder, then double-click this again."; pause_exit 1
fi
# home Mac: use the repo and refresh the drive's copy; any other Mac: use the drive's copy
if [ -f "$REPO_SCRIPTS/embed-cinema-track.py" ]; then
    SCRIPTS="$REPO_SCRIPTS"
    mkdir -p "$DRIVE_TOOLS" && for f in "${TOOL_FILES[@]}"; do cp "$REPO_SCRIPTS/$f" "$DRIVE_TOOLS/$f"; done
else
    SCRIPTS="$DRIVE_TOOLS"
fi
if [ ! -f "$SCRIPTS/embed-cinema-track.py" ]; then echo "ERROR: scripts not found at $SCRIPTS"; pause_exit 1; fi
for t in ffmpeg ffprobe python3; do
    if ! command -v "$t" >/dev/null 2>&1; then
        echo "This Mac is missing $t. Install Homebrew (brew.sh), then run:  brew install ffmpeg python"
        pause_exit 1
    fi
done

echo "========================================"
echo "  Cinema Dialogue — HARD DRIVE"
echo "========================================"
# already running? then just show where it is
if [ -f "$DRIVE/.embed-holding/run.lock" ] && ps -p "$(cat "$DRIVE/.embed-holding/run.lock")" -o args= 2>/dev/null | grep -q embed-cinema-track; then
    echo ""
    echo "A run is already going on the drive. Latest:"
    grep -E "estimate|DONE|FAIL" "$LOG" | tail -4 | cut -c1-200
    pause_exit 0
fi
pmset -g batt | grep -q "discharging" && echo "" && echo "  ⚠️  On battery — plug the charger in, or a long run will stop when it runs out."

echo ""
echo "What to do?"
echo "  1) Movies"
echo "  2) TV"
echo "  3) Both"
echo "  4) Just tell me what's left and how long it would take"
echo ""
read -p "Choice [3]: " C || exit 0
case "${C:-3}" in
    1) ARGS=(--only movies) ;;
    2) ARGS=(--only tv) ;;
    3) ARGS=() ;;
    4) ARGS=(--estimate) ;;
    *) echo "Invalid choice."; pause_exit 1 ;;
esac
echo ""
echo "Checking what needs doing (done films are skipped by name; new ones are opened once)..."
echo "----------------------------------------"
cd "$SCRIPTS" && caffeinate -i python3 "$SCRIPTS/embed-cinema-track.py" ${ARGS[@]+"${ARGS[@]}"} | cut -c21-
[ "${C:-3}" = 4 ] && pause_exit 0

# let Jellyfin see the new tracks (only if it's running)
TOKEN=$(curl -s -m 5 -X POST 'http://localhost:8096/Users/AuthenticateByName' -H 'Content-Type: application/json' \
    -H 'X-Emby-Authorization: MediaBrowser Client="Normalizer", Device="Mac", DeviceId="normalize-drive", Version="1.0"' \
    -d '{"Username":"pjdruck","Pw":"8544"}' 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin).get("AccessToken",""))' 2>/dev/null)
echo ""
if [ -n "$TOKEN" ]; then
    curl -s -m 5 -X POST "http://localhost:8096/Library/Refresh" -H "X-Emby-Token: $TOKEN" >/dev/null && echo "Jellyfin library scan started."
else
    echo "Jellyfin isn't running — it picks up the new tracks on its next scan."
fi
echo ""
echo "========================================"
echo "  Done!"
echo "========================================"
pause_exit 0
