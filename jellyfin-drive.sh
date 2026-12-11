#!/bin/bash
# jellyfin-drive.sh — Switch Jellyfin to hard drive mode
# Called by Jellyfin Control.app
#
# Swaps data/config to drive symlinks, restores plugins, creates Movies library via API.
# Requires: hard drive mounted at /Volumes/Backup Plus
#
# Gotchas:
# - Must kill -9 the actual jellyfin binary, not the "Jellyfin Server" launcher
# - The launcher (open -a) sometimes fails silently; starting the binary directly is more reliable
# - plugins/ must have the DLL folders restored or HomeScreen Sections won't load
# - Movies library MUST be created via API, not by manually writing options.xml/mblink files.
#   Manual file creation causes Jellyfin to only find ~6 movies because the database
#   item associations don't match the library's internal ID.
# - Each genre subfolder must be added as a separate media path, not the parent "All Movies" dir.
#   Using the parent dir causes Jellyfin to treat genre folders as plain Folders instead of
#   scanning their contents as movies.

JF="$HOME/Library/Application Support/jellyfin"
DRIVE="/Volumes/Backup Plus"

# Check drive
if [ ! -d "$DRIVE/.jellyfin-data" ]; then
    echo "ERROR: Hard drive not mounted at $DRIVE"
    exit 1
fi

# Check if already in drive mode
if [ -L "$JF/data" ]; then
    TARGET=$(readlink "$JF/data")
    if [[ "$TARGET" == *"Backup Plus"* ]]; then
        echo "ALREADY: Already in drive mode"
        exit 0
    fi
fi

# Stop Jellyfin
pkill -9 -f "/Applications/Jellyfin.app/Contents/MacOS/jellyfin" 2>/dev/null
pkill -f "Jellyfin Server" 2>/dev/null
pkill -f "ffprobe.*Backup Plus" 2>/dev/null
pkill -f "ffmpeg.*Backup Plus" 2>/dev/null
sleep 2

# Save current local data/config as travel backups (only if real directories)
if [ -d "$JF/data" ] && [ ! -L "$JF/data" ]; then
    [ -d "$JF/data.travel" ] && rm -rf "$JF/data.travel"
    mv "$JF/data" "$JF/data.travel"
fi
if [ -d "$JF/config" ] && [ ! -L "$JF/config" ]; then
    [ -d "$JF/config.travel" ] && rm -rf "$JF/config.travel"
    mv "$JF/config" "$JF/config.travel"
fi

# Remove any stale symlinks
rm -f "$JF/data" "$JF/config" 2>/dev/null

# Create symlinks to drive
ln -s "$DRIVE/.jellyfin-data" "$JF/data"
ln -s "$DRIVE/.jellyfin-config" "$JF/config"

# Restore plugins from plugins-disabled
if [ -d "$JF/plugins-disabled" ]; then
    for p in "$JF/plugins-disabled"/*/; do
        [ -d "$p" ] && mv "$p" "$JF/plugins/"
    done
fi

# Clear cache to avoid stale plugin state
rm -rf "$JF/cache/"* 2>/dev/null

# Start Jellyfin
open -a "Jellyfin"

# Wait for Jellyfin to come up
for i in $(seq 1 30); do
    STATUS=$(curl -s -o /dev/null -w "%{http_code}" http://localhost:8096/health 2>/dev/null)
    [ "$STATUS" = "200" ] && break
    sleep 2
done

if [ "$STATUS" != "200" ]; then
    echo "ERROR: Jellyfin failed to start"
    exit 1
fi

# Authenticate
TOKEN=$(curl -s 'http://localhost:8096/Users/AuthenticateByName' \
    -H 'Content-Type: application/json' \
    -H 'X-Emby-Authorization: MediaBrowser Client="SwitchScript", Device="Mac", DeviceId="switch", Version="1.0"' \
    -d '{"Username":"pjdruck","Pw":"8544"}' 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin)['AccessToken'])" 2>/dev/null)

if [ -z "$TOKEN" ]; then
    echo "WARN: Could not authenticate — Movies library may need manual setup"
    echo "OK: Switched to drive mode"
    exit 0
fi

# Check if Movies library already exists
HAS_MOVIES=$(curl -s "http://localhost:8096/Library/VirtualFolders" \
    -H "X-Emby-Token: $TOKEN" 2>/dev/null | python3 -c "
import sys, json
libs = json.load(sys.stdin)
for lib in libs:
    if lib['Name'] == 'Movies' and lib.get('Locations'):
        print('yes')
        break
else:
    print('no')
" 2>/dev/null)

if [ "$HAS_MOVIES" = "yes" ]; then
    echo "OK: Switched to drive mode (Movies library already exists)"
    exit 0
fi

# Delete any existing empty Movies library
curl -s -X DELETE "http://localhost:8096/Library/VirtualFolders?name=Movies&refreshLibrary=false" \
    -H "X-Emby-Token: $TOKEN" 2>/dev/null

# Discover genre folders on the drive
GENRE_PATHS=""
while IFS= read -r dir; do
    [ -d "$dir" ] && GENRE_PATHS="$GENRE_PATHS,{\"Path\":\"$dir\"}"
done < <(find "$DRIVE/All Movies" -mindepth 1 -maxdepth 1 -type d | sort)

GENRE_PATHS="${GENRE_PATHS#,}"

# Create Movies library with all genre folders as separate media paths
curl -s -X POST "http://localhost:8096/Library/VirtualFolders?collectionType=movies&refreshLibrary=true&name=Movies" \
    -H "X-Emby-Token: $TOKEN" \
    -H "Content-Type: application/json" \
    -d "{\"LibraryOptions\":{\"EnableRealtimeMonitor\":false,\"SaveLocalMetadata\":true,\"EnableInternetProviders\":true,\"AutomaticRefreshIntervalDays\":0,\"EnableChapterImageExtraction\":false,\"ExtractChapterImagesDuringLibraryScan\":false,\"EnableTrickplayImageExtraction\":false,\"ExtractTrickplayImagesDuringLibraryScan\":false,\"PathInfos\":[$GENRE_PATHS],\"TypeOptions\":[{\"Type\":\"Movie\",\"MetadataFetchers\":[\"TheMovieDb\",\"The Open Movie Database\"],\"MetadataFetcherOrder\":[\"TheMovieDb\",\"The Open Movie Database\"],\"ImageFetchers\":[\"TheMovieDb\",\"The Open Movie Database\",\"Embedded Image Extractor\",\"Screen Grabber\"],\"ImageFetcherOrder\":[\"TheMovieDb\",\"The Open Movie Database\",\"Embedded Image Extractor\",\"Screen Grabber\"]}]}}" 2>/dev/null

echo "OK: Switched to drive mode"
