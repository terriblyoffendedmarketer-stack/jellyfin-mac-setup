#!/bin/bash
# jellyfin-travel.sh — Jellyfin Control "Switch to Travel Mode". Thin wrapper around jellyfin-mode (the one switcher).
# Usage: bash jellyfin-travel.sh   Output contract for the app: "ALREADY: ...", "ERROR: ..." or anything else = switched.
# Requires: ~/jellyfin-mac-setup/jellyfin-mode.
#
# Gotchas:
#   - The old version deleted root/default/Movies and moved plugins aside. With today's layout (each mode keeps its own
#     library list) that is never needed and could delete the drive's library definition. Don't bring it back.
MODE="$HOME/jellyfin-mac-setup/jellyfin-mode"
JF="$HOME/Library/Application Support/jellyfin"
st=$(bash "$MODE" status)
if echo "$st" | grep -q "^mode: travel" && echo "$st" | grep -q "root -> $JF/root.travel" && echo "$st" | grep -q "running: yes"; then
    echo "ALREADY: Already in travel mode"; exit 0
fi
bash "$MODE" travel --start 2>&1 | tail -3
bash "$MODE" status | grep -q "root -> $JF/root.travel" || echo "ERROR: switch did not complete: $(bash "$MODE" status)"
