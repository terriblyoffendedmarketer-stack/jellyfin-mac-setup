#!/bin/bash
# Normalize Laptop Movies.command — Double-click to give NEW films/episodes on the LAPTOP (~/Movies and ~/TV) the
# (Renamed from "Normalize Audio.command" on 2026-12-14 so it is clearly the laptop one, not the hard drive one.)
# "Cinema Dialogue" track (clearer dialogue, same immersion) INSIDE the file. Use it for films you download to the
# laptop first; when you later move them to the hard drive, the drive run sees they're done and skips them.
# Films already done are skipped without being opened. Shows a time estimate before starting and "~time left".
#
# Usage: double-click in Finder (~/Movies), or: bash ~/Movies/"Normalize Laptop Movies.command"
# Requires: ffmpeg/ffprobe (Homebrew), ~/jellyfin-mac-setup/scripts.
#
# Gotchas:
# - Replaced the sidecar version (archive/2026-12-13 sidecar era/): that one re-checked every film each time; this
#   one remembers done films (done-index.json) like the drive version does.
# - The laptop is short on space (~14 GB free), so there is no holding folder here: each original is replaced only
#   after its new copy is checked (length, all streams, plays to the end). A film needs ~1.2x its size free.
# - CapCut, Final Cut and Motion folders are never touched (they contain .mp4 media that aren't films).
# - Edit ~/Movies/<this file> only by replacing it (cp to temp + mv): bash reads a running script as it goes.

set -uo pipefail
SCRIPTS="$HOME/jellyfin-mac-setup/scripts"
pause_exit() { echo ""; read -p "Press Enter to close..."; exit "${1:-0}"; }
[ -f "$SCRIPTS/embed-cinema-track.py" ] || { echo "ERROR: scripts not found at $SCRIPTS"; pause_exit 1; }

echo "========================================"
echo "  Cinema Dialogue — LAPTOP (~/Movies, ~/TV)"
echo "========================================"
echo ""
echo "What to do?"
echo "  1) Process everything new"
echo "  2) Pick one film or show folder"
echo "  3) Just tell me what's left and how long it would take"
echo ""
read -p "Choice [1]: " C || exit 0
case "${C:-1}" in
    1) ARGS=() ;;
    2) PICK=$(osascript -e "POSIX path of (choose folder with prompt \"Pick the film or show folder\" default location POSIX file \"$HOME/Movies\")" 2>/dev/null)
       [ -z "$PICK" ] && { echo "Cancelled."; pause_exit 0; }
       ARGS=(--path "${PICK%/}"); echo "Selected: ${PICK%/}" ;;
    3) ARGS=(--estimate) ;;
    *) echo "Invalid choice."; pause_exit 1 ;;
esac
echo ""
echo "----------------------------------------"
cd "$SCRIPTS/.." && caffeinate -i python3 scripts/embed-cinema-track.py --laptop ${ARGS[@]+"${ARGS[@]}"} | cut -c21-
[ "${C:-1}" = 3 ] && pause_exit 0

echo ""
echo "========================================"
echo "  Missing subtitles (flagged only)"
echo "========================================"
MISSING=0
while IFS= read -r video; do
    DIR=$(dirname "$video"); NAME=$(basename "${video%.*}")
    if ! ls "$DIR/$NAME".*.{srt,ass,sub,ssa,vtt} "$DIR/$NAME".{srt,ass,sub,ssa,vtt} "$DIR/"*.srt "$DIR/"*.ass 2>/dev/null | grep -q .; then
        MISSING=$((MISSING + 1)); echo "  ${video#$HOME/}"
    fi
done < <(find "$HOME/Movies" "$HOME/TV" -type f \( -name "*.mkv" -o -name "*.mp4" -o -name "*.m4v" \) ! -name "._*" ! -name ".*" \
         ! -path "*CapCut*" ! -path "*.fcpbundle*" ! -path "*.localized*" 2>/dev/null | sort)
if [ "$MISSING" -eq 0 ]; then echo "  All videos have subtitles!"; else echo ""; echo "  $MISSING video(s) missing subtitles"; fi
echo ""
echo "========================================"
echo "  Done!"
echo "========================================"
pause_exit 0
