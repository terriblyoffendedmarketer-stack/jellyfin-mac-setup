#!/bin/bash
# jellyfin-watchdog.sh — The ONE watchdog: keeps Jellyfin in the right mode as the drive comes and goes.
#   - Drive gone while Jellyfin runs in drive mode (for ~40 s, so a wake-from-sleep blink doesn't count)
#       -> switch to travel mode (laptop films) and keep Jellyfin running.
#   - Drive back while in travel mode -> switch to drive mode.
#   - Jellyfin died shortly after the drive blinked (its database lives on the drive) -> start it again in the
#     right mode once the drive situation is clear. If Jellyfin was quit while the drive was fine (user quit, or
#     Eject in Jellyfin Control, which also kills this watchdog), it is left off and the watchdog exits.
# Started by ~/jellyfin-start (login launcher) and by ~/jellyfin-caffeinate.sh (LaunchAgent com.jellyfin.caffeinate,
# KeepAlive) whenever Jellyfin runs and no watchdog is running.
#
# Usage: bash ~/jellyfin-watchdog.sh   (installed copy; source of truth: ~/jellyfin-mac-setup/jellyfin-watchdog.sh)
# Test hooks (env): WD_DRIVE, WD_MODE (mode script), WD_PATTERN (process to watch), WD_TICK (s), WD_LOG.
#
# Gotchas:
#   - 2026-12-13: an OLD watchdog inside jellyfin-caffeinate.sh just shut Jellyfin down when the drive vanished.
#     After a dead-battery hibernate the drive blinked for a moment on wake, Jellyfin was killed and stayed off
#     for 5 h. Both watchdogs had the same process name, so whichever started first won.
#   - kern.waketime (last wake) also marks a blink: after hibernate the drive can vanish for less than one tick.
#   - Never decide on one missing-drive check: USB drives blink on wake. Require several in a row.
#   - 2026-12-13 16:54: the drive blinked for 20 s, the watchdog rightly stayed in drive mode, and 3 min later the
#     server crashed (SIGBUS in sqlite: its database's memory-mapped -shm file on the drive went stale). The tray
#     app stayed open, and this watchdog only looked for the tray app, so Jellyfin sat dead for 7.5 h. Now it
#     watches the server process itself and restarts Jellyfin right after any blink.
#   - jellyfin-mode stops Jellyfin, swaps data/config/root/cache together and starts it (--start). Never swap by hand.

DRIVE="${WD_DRIVE:-/Volumes/Backup Plus}"
MODE="${WD_MODE:-$HOME/jellyfin-mac-setup/jellyfin-mode}"
PATTERN="${WD_PATTERN:-Contents/MacOS/jellyfin --}"   # the server itself, not the tray app
TRAY="${WD_TRAY:-Jellyfin Server}"
TICK="${WD_TICK:-20}"
LOG="${WD_LOG:-$HOME/.jellyfin-launcher.log}"
CONFIRM=2                       # extra checks before acting (TICK apart): ~40 s with the defaults
BLINK_WINDOW=600                # a Jellyfin death within 10 min of a drive blink counts as "caused by the blink"
log() { echo "$(date "+%H:%M:%S") [watchdog] $1" >> "$LOG"; }
notify() { [ -z "${WD_TEST:-}" ] && osascript -e "display notification \"$1\" with title \"Jellyfin\"" 2>/dev/null; }
running() { pgrep -f "$PATTERN" > /dev/null 2>&1; }
tray_up() { pgrep -f "$TRAY" > /dev/null 2>&1; }
crashes=0
have_drive() { [ -d "$DRIVE/All Movies" ]; }
mode_now() { bash "$MODE" status | sed -n "s/^mode: \([a-z]*\).*/\1/p"; }
confirmed() {   # $1 = "gone" | "back": re-check CONFIRM more times
    local i
    for i in $(seq 1 $CONFIRM); do
        sleep "$TICK"
        if [ "$1" = gone ]; then have_drive && return 1; else have_drive || return 1; fi
    done
    return 0
}

# only one: the launcher and the keep-awake agent may both try to start it
[ -n "${WD_TEST:-}" ] || for p in $(pgrep -f "jellyfin-watchdog"); do
    [ "$p" != "$$" ] && [ "$p" != "$PPID" ] && kill -0 "$p" 2>/dev/null && exit 0
done
log "started (pid $$)"
last_blink=0
while true; do
    if running; then
        m=$(mode_now)
        if [ "$m" = drive ] && ! have_drive; then
            last_blink=$(date +%s)
            if confirmed gone; then
                log "Drive gone — switching to travel mode (laptop films)"
                notify "Drive unplugged — switched to travel mode (laptop films)"
                bash "$MODE" travel --start >> "$LOG" 2>&1
            else
                # its database lives on the drive and is memory-mapped: after a blink the server crashes on the next
                # database read, so restart it now, cleanly
                log "Drive blinked but came back — restarting Jellyfin (drive mode) so it reopens its database"
                bash "$MODE" drive --restart >> "$LOG" 2>&1
            fi
        elif [ "$m" = travel ] && have_drive; then
            if confirmed back; then
                log "Drive connected — switching to drive mode"
                notify "Drive plugged in — switched to drive mode"
                bash "$MODE" drive --start >> "$LOG" 2>&1
            fi
        fi
    else
        have_drive || last_blink=$(date +%s)
        # a wake from sleep/hibernate in the last 10 min counts too: the drive can blink faster than one check
        wake=$(sysctl -n kern.waketime 2>/dev/null | sed -n 's/.*sec = \([0-9]*\).*/\1/p')
        [ -n "$wake" ] && [ "$wake" -gt "$last_blink" ] && last_blink=$wake
        if tray_up && [ $crashes -lt 3 ]; then
            # tray app still open but the server is gone: it crashed (the user quitting closes both)
            crashes=$((crashes + 1))
            sleep "$TICK"; running && continue
            if have_drive; then want=drive; else want=travel; fi
            log "Jellyfin server crashed (tray app still open) — restarting in $want mode (attempt $crashes)"
            notify "Jellyfin crashed — restarted it ($want mode)"
            bash "$MODE" "$want" --restart >> "$LOG" 2>&1
        elif [ $(( $(date +%s) - last_blink )) -lt $BLINK_WINDOW ]; then
            # died around a drive blink: wait until the drive is clearly back (or clearly gone), then restart
            sleep "$TICK"
            if have_drive && confirmed back; then want=drive
            elif ! have_drive && confirmed gone; then want=travel
            else continue; fi
            log "Jellyfin stopped after the drive blinked — starting it again in $want mode"
            notify "Jellyfin restarted ($want mode) after the drive blinked"
            bash "$MODE" "$want" --start >> "$LOG" 2>&1
            last_blink=0
        else
            log "Jellyfin stopped (not drive-related) — watchdog exiting"
            exit 0
        fi
    fi
    sleep "$TICK"
done
