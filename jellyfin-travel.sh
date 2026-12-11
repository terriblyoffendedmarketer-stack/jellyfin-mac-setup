#!/bin/bash
# jellyfin-travel.sh — Switch Jellyfin to travel mode (no hard drive)
# Called by Jellyfin Control.app
#
# Swaps data/config back to local copies, disables third-party plugins,
# removes drive-only Movies library. TV Shows keeps both paths in config
# but only the local ~/TV path will be accessible.
#
# Gotchas:
# - HomeScreen Sections plugin hangs when drive paths are inaccessible — must disable it
# - Plugin configs in plugins/configurations/ must also be removed or plugin routes stay active
# - Must kill -9 the jellyfin binary; pkill alone sometimes doesn't work
# - Cache must be cleared or old plugin state persists

JF="$HOME/Library/Application Support/jellyfin"

# Check if already in travel mode
if [ -d "$JF/data" ] && [ ! -L "$JF/data" ]; then
    echo "ALREADY: Already in travel mode"
    exit 0
fi

# Stop Jellyfin and all child processes
pkill -9 -f "/Applications/Jellyfin.app/Contents/MacOS/jellyfin" 2>/dev/null
pkill -f "Jellyfin Server" 2>/dev/null
pkill -f "ffprobe.*Backup Plus" 2>/dev/null
pkill -f "ffmpeg.*Backup Plus" 2>/dev/null
pkill -f "jellyfin-watchdog" 2>/dev/null
sleep 2

# Remove drive symlinks
[ -L "$JF/data" ] && rm "$JF/data"
[ -L "$JF/config" ] && rm "$JF/config"

# Restore travel data/config
if [ -d "$JF/data.travel" ]; then
    mv "$JF/data.travel" "$JF/data"
else
    echo "ERROR: No travel data backup found at $JF/data.travel"
    exit 1
fi

if [ -d "$JF/config.travel" ]; then
    mv "$JF/config.travel" "$JF/config"
else
    echo "ERROR: No travel config backup found at $JF/config.travel"
    exit 1
fi

# Disable third-party plugins (move DLLs out)
mkdir -p "$JF/plugins-disabled"
for plugin in "Collection Sections" "File Transformation" "Home Screen Sections" "Plugin Pages"; do
    for p in "$JF/plugins/${plugin}"_*/; do
        [ -d "$p" ] && mv "$p" "$JF/plugins-disabled/"
    done
done

# Remove plugin configs that keep routes registered even without DLLs
rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.HomeScreenSections"* 2>/dev/null
rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.PluginPages"* 2>/dev/null
rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.CollectionSections"* 2>/dev/null
rm -rf "$JF/plugins/configurations/Jellyfin.Plugin.FileTransformation"* 2>/dev/null

# Remove Movies library (only used with drive)
rm -rf "$JF/root/default/Movies"

# Clear cache
rm -rf "$JF/cache/"* 2>/dev/null

# Start Jellyfin
open -a "Jellyfin"

echo "OK: Switched to travel mode"
