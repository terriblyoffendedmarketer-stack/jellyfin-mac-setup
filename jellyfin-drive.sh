#!/bin/bash
# jellyfin-drive.sh — Jellyfin Control "Switch to Drive Mode". Thin wrapper around jellyfin-mode (the one switcher).
# Usage: bash jellyfin-drive.sh   Output contract for the app: "ALREADY: ...", "ERROR: ..." or anything else = switched.
# Requires: ~/jellyfin-mac-setup/jellyfin-mode, drive mounted at /Volumes/Backup Plus.
#
# Gotchas:
#   - The old version (Sep 2026) only swapped data+config and left root (library list) + cache on the travel set.
#     Jellyfin then ran with the drive database but travel libraries and dropped the Movies/TV Shows/MasterClass/
#     Collections library records (2026-12-12). Always let jellyfin-mode swap all four links together.
MODE="$HOME/jellyfin-mac-setup/jellyfin-mode"
[ -d "/Volumes/Backup Plus/.jellyfin-data" ] || { echo "ERROR: Hard drive not mounted at /Volumes/Backup Plus"; exit 0; }
st=$(bash "$MODE" status)
case "$st" in
    "mode: drive | data -> /Volumes/Backup Plus/.jellyfin-data | root -> /Volumes/Backup Plus/.jellyfin-root | cache -> /Volumes/Backup Plus/.jellyfin-cache | running: yes")
        echo "ALREADY: Already in drive mode"; exit 0 ;;
esac
bash "$MODE" drive --start 2>&1 | tail -3
bash "$MODE" status | grep -q "root -> /Volumes/Backup Plus/.jellyfin-root" || echo "ERROR: switch did not complete: $(bash "$MODE" status)"
