#!/bin/bash
# Monitors for Jellyfin Server process and keeps caffeinate running while it's alive.
# Also makes sure the shared watchdog (~/jellyfin-watchdog.sh) is running.

DRIVE="/Volumes/Backup Plus"
LOG="$HOME/.jellyfin-launcher.log"
log() { echo "$(date '+%H:%M:%S') [agent] $1" >> "$LOG"; }

while true; do
    JF_PID=$(pgrep -f "Jellyfin Server" | head -1)

    if [ -n "$JF_PID" ]; then
        # Jellyfin is running — start caffeinate if not already going
        if ! pgrep -f "caffeinate.*-w.*$JF_PID" > /dev/null 2>&1; then
            pkill -f "caffeinate -s -m -i -w" 2>/dev/null
            caffeinate -s -m -i -w "$JF_PID" &
            log "caffeinate started for Jellyfin PID $JF_PID"
        fi

        # Start the shared watchdog if none is running (the old inline one here just SHUT Jellyfin down when the
        # drive vanished, and won the race against the launcher's: Jellyfin stayed off 5 h on 2026-12-13)
        if ! pgrep -f "jellyfin-watchdog" > /dev/null 2>&1; then
            nohup bash "$HOME/jellyfin-watchdog.sh" >/dev/null 2>&1 &
            log "watchdog started"
        fi
    fi

    sleep 30
done
