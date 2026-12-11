#!/bin/bash
# jellyfin-eject.sh — Safely eject the hard drive
# Called by Jellyfin Control.app
#
# Stops Jellyfin, kills all child processes using the drive,
# switches to travel mode if in drive mode, then ejects.
#
# Gotchas:
# - pkill alone doesn't always kill Jellyfin cleanly; must kill -9 the binary
# - ffprobe/ffmpeg child processes linger after Jellyfin exits — must kill those too
# - The caffeinate and watchdog processes also hold references
# - Must switch to travel mode (remove symlinks, restore local data) before ejecting,
#   otherwise Jellyfin can't start again without the drive
# - fuser -c is the reliable way to check if any process still holds the mount

JF="$HOME/Library/Application Support/jellyfin"
DRIVE="/Volumes/Backup Plus"

if [ ! -d "$DRIVE" ]; then
    echo "ERROR: Drive not mounted at $DRIVE"
    exit 1
fi

echo "Stopping Jellyfin..."

# Stop Jellyfin server via API (graceful)
TOKEN=$(curl -s --max-time 5 'http://localhost:8096/Users/AuthenticateByName' \
    -H 'Content-Type: application/json' \
    -H 'X-Emby-Authorization: MediaBrowser Client="Eject", Device="Mac", DeviceId="eject", Version="1.0"' \
    -d '{"Username":"pjdruck","Pw":"8544"}' 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin)['AccessToken'])" 2>/dev/null)
if [ -n "$TOKEN" ]; then
    curl -s --max-time 5 -X POST "http://localhost:8096/System/Shutdown" -H "X-Emby-Token: $TOKEN" 2>/dev/null
    sleep 2
fi

# Force kill everything Jellyfin-related
pkill -9 -f "/Applications/Jellyfin.app/Contents/MacOS/jellyfin" 2>/dev/null
pkill -f "Jellyfin Server" 2>/dev/null
pkill -f "ffprobe.*Backup Plus" 2>/dev/null
pkill -f "ffmpeg.*Backup Plus" 2>/dev/null
pkill -f "jellyfin-watchdog" 2>/dev/null
osascript -e 'tell application "Jellyfin Server" to quit' 2>/dev/null
sleep 2

# Switch to travel mode if in drive mode (symlinks point to drive)
if [ -L "$JF/data" ]; then
    echo "Switching to travel mode..."
    rm "$JF/data" 2>/dev/null
    rm "$JF/config" 2>/dev/null

    if [ -d "$JF/data.travel" ]; then
        mv "$JF/data.travel" "$JF/data"
    else
        echo "WARN: No travel data backup — Jellyfin may need reconfiguration"
    fi

    if [ -d "$JF/config.travel" ]; then
        mv "$JF/config.travel" "$JF/config"
    else
        echo "WARN: No travel config backup"
    fi

    # Disable plugins that need the drive
    mkdir -p "$JF/plugins-disabled"
    for plugin in "Collection Sections" "File Transformation" "Home Screen Sections" "Plugin Pages"; do
        for p in "$JF/plugins/${plugin}"_*/; do
            [ -d "$p" ] && mv "$p" "$JF/plugins-disabled/"
        done
    done

    # Remove Movies library (only used with drive)
    rm -rf "$JF/root/default/Movies"

    # Remove plugin configs
    rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.HomeScreenSections"* 2>/dev/null
    rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.PluginPages"* 2>/dev/null
    rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.CollectionSections"* 2>/dev/null
    rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.FileTransformation"* 2>/dev/null

    rm -rf "$JF/cache/"* 2>/dev/null
fi

# Check if anything still holds the drive
PIDS=$(fuser -c "$DRIVE" 2>/dev/null)
if [ -n "$PIDS" ]; then
    echo "WARN: These processes still use the drive: $PIDS"
    echo "Attempting to close them..."
    for pid in $PIDS; do
        PROC=$(ps -p "$pid" -o comm= 2>/dev/null)
        echo "  Killing $pid ($PROC)"
        kill "$pid" 2>/dev/null
    done
    sleep 3

    # Check again
    PIDS=$(fuser -c "$DRIVE" 2>/dev/null)
    if [ -n "$PIDS" ]; then
        echo "ERROR: Could not release all processes. Remaining: $PIDS"
        for pid in $PIDS; do
            PROC=$(ps -p "$pid" -o comm=,args= 2>/dev/null)
            echo "  PID $pid: $PROC"
        done
        echo ""
        echo "You can force-kill them with: kill -9 $PIDS"
        echo "Then eject with: diskutil eject \"$DRIVE\""
        exit 1
    fi
fi

# Eject the drive
echo "Ejecting drive..."
diskutil eject "$DRIVE" 2>&1
RESULT=$?

if [ $RESULT -eq 0 ]; then
    echo "OK: Drive safely ejected"
else
    echo "ERROR: Eject failed (code $RESULT). Try: diskutil eject \"$DRIVE\""
    exit 1
fi
