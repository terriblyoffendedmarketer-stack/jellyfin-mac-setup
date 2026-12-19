# Project Instructions

## Git Workflow

When making changes: commit, push, create PR (NOT draft), squash merge it immediately, done. Never leave changes sitting on a feature branch. Never ask the user to merge manually or pull from a feature branch. The full flow is always:

1. Commit
2. Push
3. Create PR as **ready** (not draft)
4. Squash merge it right away
5. Done

## Current State (August 2026)

### Mac Setup — DONE
- Jellyfin installed via Homebrew on Mac (hostname: `jf`, user: `apple`)
- Repo cloned at `~/jellyfin-mac-setup` on Mac
- Shared config migration complete: Jellyfin data/config moved to Seagate drive
- Symlinks confirmed working:
  - `~/Library/Application Support/jellyfin/data` → `/Volumes/Backup Plus/.jellyfin-data`
  - `~/Library/Application Support/jellyfin/config` → `/Volumes/Backup Plus/.jellyfin-config`
- Jellyfin tested and working on Mac with drive data
- Backups at `~/Library/Application Support/jellyfin/data.backup` and `config.backup`
- IMPORTANT: macOS Jellyfin stores data at `~/Library/Application Support/jellyfin/` (NOT `~/.local/share/jellyfin` which is the Linux path)

### Mobile (Termux) Setup — IN PROGRESS
- Phone: Nothing CMF 2 Pro, Android (likely 13 or 14)
- Termux installed from F-Droid, Termux:API installed
- Debian Bookworm (12.15) installed in proot-distro
- Jellyfin 10.11.11 installed inside Debian proot
- Scripts copied to ~/termux-jellyfin-start, ~/termux-jellyfin-control
- Boot auto-start configured

### BLOCKER: USB Drive Not Accessible from Termux
- Seagate Backup Plus connects via USB-C OTG adapter
- Drive is visible in Android file manager and CX Explorer
- Drive mounts at `/mnt/media_rw/6100-18DF/` (volume UUID: 6100-18DF)
- Termux CANNOT access `/mnt/media_rw/` (permission denied) or `/storage/6100-18DF/` (doesn't exist)
- `~/storage/` only shows internal storage (dcim, downloads, movies, music, pictures, shared)
- `termux-usb -l` hangs — no response
- Android's Storage Access Framework blocks direct USB access from Termux on newer Android versions

### Next Steps to Resolve USB Blocker
1. **Try MANAGE_EXTERNAL_STORAGE via ADB** (most likely to work):
   - Enable USB debugging on phone (developer options already enabled)
   - Connect phone to Mac via USB
   - Run: `adb shell appops set --uid com.termux MANAGE_EXTERNAL_STORAGE allow`
   - Then in Termux: `ls /storage/6100-18DF/`
   - If the drive shows up, run `~/termux-jellyfin-start`

2. **Try Settings path** (no ADB needed):
   - Settings > Apps > Special app access > All files access > enable for Termux
   - Or: Settings > Apps > Termux > Permissions > Files and media > Allow all files

3. **If neither works**, the drive detection in `termux-jellyfin-start` needs updating:
   - The `find_drive()` function only checks `~/storage/external-1`, `~/storage/usb`, and `/storage/*`
   - May need to add `/mnt/media_rw/*` if we can get Termux access to it
   - Or fall back to a different architecture (copy config to internal storage)

### ADB Setup on Mac
- User has enabled Developer Options on phone but hasn't set up ADB yet
- Need to: install ADB on Mac (`brew install android-platform-tools`), enable USB debugging on phone, authorize the Mac when prompted on phone

### Library Sync — DONE
- `film-library.html`: browsable/searchable HTML page with all films, works offline on any device
- `film_comments.json`: curated comments for each film (471 films, 10 categories)
- `sync-library.sh`: queries Jellyfin API, exports to `library.json`, regenerates HTML
  - Run manually: `./sync-library.sh --push`
  - 2026-12-16: stuck since 12-12 ("Argument list too long": item JSON passed as argv). Now via temp file; fails loudly.
  - Auto-runs after library scan in both `jellyfin-start` (Mac) and `termux-jellyfin-start` (phone)
  - Mac LaunchAgent (`com.jellyfin.librarysync.plist`) syncs every 5 min while Jellyfin is running
  - Script silently exits (exit 0) if Jellyfin is not running — safe for background/cron use
  - Script exports PATH at top to ensure git/python3 are found in LaunchAgent context
  - Does `git pull --rebase` before push to avoid conflicts from other devices
- View the film list anytime at `film-library.html` in the repo (GitHub), no drive/server needed
- When Jellyfin scans new content, the sync script updates the HTML and pushes to GitHub
- LaunchAgent plist includes WorkingDirectory, PATH, and HOME environment variables (required because LaunchAgents run with a bare environment that can't find git/python3 or access keychain)

### After Pulling Changes on Mac
After pulling this repo on the Mac, reload the LaunchAgent:
```bash
cd ~/jellyfin-mac-setup && git pull
launchctl unload ~/Library/LaunchAgents/com.jellyfin.librarysync.plist
cp com.jellyfin.librarysync.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.jellyfin.librarysync.plist
```
Verify it's loaded: `launchctl list | grep jellyfin` — exit code should be `0` (not `1`).
If git push from the LaunchAgent fails, the Mac keychain may need to have the git credential stored. Open Terminal and run `git push` manually once to trigger the keychain prompt — after that, background pushes will work.

### Travel Library — DONE (2026-08-17)
- **Mac:** "Travel" library (movies type) scans `~/Movies` for local content without the hard drive
  - Drop movies/shows into `~/Movies/` — Jellyfin auto-detects and scans
  - Works when hard drive is disconnected (hard-drive libraries show as unavailable, Travel works)
  - TV episodes get misidentified as movies but are still playable
  - For proper TV metadata: structure as `~/Movies/Show Name/Season 01/S01E01.mkv`
  - Duplicates: if same movie on drive + `~/Movies`, shows two entries — use "Merge Versions" or ignore
  - Setup script: `add-travel-library.sh` (already run, idempotent)
- **Phone (Nothing CMF 2 Pro):** separate travel script `mobile/termux-jellyfin-travel`
  - Uses local config at `~/.jellyfin-travel/` (NOT the hard drive config)
  - Scans `~/storage/shared/Movies` (= Android internal storage > Movies, sibling of Downloads)
  - Separate Jellyfin instance — watch history doesn't sync with drive mode
  - Auto-completes setup wizard on first run, same login: pjdruck / 8544
  - Run: `bash ~/termux-jellyfin-travel` (copy script to phone first)

### Calendar Auto-Swap — NEEDS SETUP
- When new films are added to Jellyfin, sync-library.sh detects them and calls a Google Apps Script webhook
- The Apps Script swaps new films into upcoming calendar slots (1-2 this week, rest peppered over next 2-3 weeks)
- Displaced films get moved to the end of the calendar
- Setup: paste `calendar-swap.gs` into script.google.com, deploy as web app, save URL to `.calendar-swap-url`
- `.library-prev.json` tracks the previous library state for diff detection (seeded, gitignored)

### Audio: "Cinema Dialogue" track inside each file (2026-12-13; replaced the sidecars)
- **Why:** sidecar `.Normalized Stereo.*.aac` files made Jellyfin rebuild the stream live, so subtitles drifted after
  rewind/pause/quality change; the old mix also lost ~25% bass/space. Now `scripts/embed-cinema-track.py` adds a
  Dolby Digital track INSIDE the file (original audio kept, new track default), so the Fire Stick direct-plays it.
- **Mix (MIX_VERSION 2, user's pick after 3 rounds of clips in `~/Documents/Claude Code/Jellyfin Mac/listening-tests`):**
  gentle compression (ratio 2) + voice clarity (+4 dB at 3 kHz on the stereo middle / 5.1 centre), per-film level.
  Bump MIX_VERSION to redo everything (older-mix files are rebuilt from their untouched original track).
- **Drive:** double-click `Normalize Hard Drive.command` (copies in `~/Movies`, drive root and `All Movies`;
  on another Mac it runs the drive's `.jellyfin-tools` copy, refreshed on each home-Mac run; needs ffmpeg + python3). Movies / TV /
  both / estimate-only. Shows items to do + time estimate, then "~time left" per item. If a run is going, shows progress.
- **Laptop:** double-click `Normalize Laptop Movies.command` in `~/Movies` (was "Normalize Audio") (`--laptop`: ~/Movies + ~/TV, skips CapCut/Final
  Cut). No holding folder (laptop space is tight): original replaced only after the new copy verifies. Films moved
  to the drive afterwards are recognised as done (file tag `cinema_dialogue_mix`).
- **Safety (drive):** originals + old sidecars go to `/Volumes/Backup Plus/.embed-holding/originals` and are freed
  right after the new copy verifies (--hold-gb 0, user's choice 2026-12-14; was rolling 50 GB), via safe_delete.
  `--purge-only` empties it. Log: `.embed-holding/embed-run.log`. Lock: `run.lock`.
  Fast skip: `done-index.json` (done items never reopened). Learned speed (s/GB) is stored there for estimates.
- **Subtitle check:** `scripts/measure-sub-offset.py <film>` (run with the Automatic-subtitle-sync venv): offset per
  10 min for every .srt next to a film and inside it. IN SYNC / OFFSET / DRIFT / MIXED / EMPTY.
- **Measure/tune tools:** `scripts/mix-compare.py`, `immersion-test.py`, `loudness_estimate.py`,
  `find-dynamic-scene.py`, `make-ab-clips.sh` (clips at ONE fixed level, -24.8 LUFS, every round).
- **Old sidecar tools:** archived in `archive/2026-12-13 sidecar era/` (+ the older clone's `scripts/`); old drive app
  + command in `archive/2026-12-13 drive tools/` (moved off the drive root 2026-12-19). `scripts/process-downloads.sh` and
  `scripts/auto-normalize.sh` (LaunchAgent com.jellyfin.normalize; finds nothing since the path has a space) are
  still sidecar-era.
- **Known:** .avi is repacked to .mkv first (lossless, 2026-12-14); .ts/.wmv/.mpg still skipped. Incomplete files
  moved to the drive Trash 2026-12-14, to re-download: LOST S04E05 "The Constant", Godzilla vs Biollante (1990). 12 Angry Men + Tokyo.sora were replaced 2026-12-14 (broken
  copies in `.embed-holding/originals/_damaged-replaced/`). Locked (uchg) files and overlong-data files are handled.
- **Open (user, 2026-12-16):** (1) original tracks show odd names in Jellyfin ("GPAC ISO Audio Handler" = mp4
  handler_name from the release tool; may have surfaced after our remux) -> could rename to "Original" (remux each mp4).
  (2) Cinema Dialogue sometimes feels like it loses background ambience -> check with mix-compare.py on such a scene.
  (3) Chrome/Jellyfin web plays the non-default mp4 audio track silent; VLC fine (browser can't switch mp4 tracks).
  Chrome can't decode AC3 (Cinema Dialogue) -> Jellyfin transcodes there: subs ~0.5-1 s off, subs drop on track switch.
  6 films still carry an embedded sidecar-era "Normalized Stereo" track (Summer Ghost, Josee, Canola, Boiling Point,
  Being John Malkovich, Big Trouble); 14 more have an untitled 2nd stereo track (likely the release's). Cinema
  Dialogue is always built from the FIRST track of each language = the original.
- **Integrity audit (2026-12-14, paused at 454/1491 at the user's request):** `scripts/audit-library-integrity.py`
  (resumable; `--recheck` re-audits flagged files; results `.embed-holding/integrity-audit.tsv`). First pass flags
  are mostly false alarms (fixed in the script); no film was truncated.
- **Parallel cinema:** `scripts/move-to-parallel-cinema.py` moved 70 art-house folders into `All Movies/Parallel
  cinema` (undo list `.embed-holding/parallel-moves.tsv`, `--undo`). Borderline titles (Moonlight, Before trilogy,
  Oldboy, Pyaasa...) were left where they were.
- **Duplicates noticed (not touched):** Late Spring has a 720p and a 1080p copy on the drive; The Invite, The Life of
  Chuck, Udaan, No One Killed Jessica exist in both ~/Movies and on the drive (both show in Jellyfin).

### Movies library went missing + film list stale — FIXED (2026-10-15)
- **Symptom:** new films (Dark City, the Satyajit Ray/Indian films) never appeared; film-library.html showed ~37 items.
- **Cause 1:** the "Movies" library (one library = `/Volumes/Backup Plus/All Movies`, all category folders inside) was gone.
  Library definitions live LOCALLY at `~/Library/Application Support/jellyfin/root/default/` (not on the drive), and it
  vanished around the Oct 6 travel-config work. The drive DB still had 537 old movie items + watch data.
  Fix: re-added via API: `POST /Library/VirtualFolders?name=Movies&collectionType=movies&paths=/Volumes/Backup%20Plus/All%20Movies`.
  Check with `GET /Library/VirtualFolders`: Movies, TV Shows, Travel, MasterClass, Collections should all be there.
- **Cause 2:** `~/jellyfin-mac-setup` push was rejected since Oct 7 (remote had newer commits; 1,416 auto-commits piled up
  locally). Fixed by resetting the clone to origin/master (old snapshots on branch `backup/pre-reset-2026-10-15`).
- **Cause 2b:** the Movies library must have ONE LOCATION PER CATEGORY FOLDER (11 today), not `All Movies` itself:
  items are linked to their category folder (TopParentId). Pointing it at `All Movies` hid ~460 films; re-adding the
  category folders + `scripts/fix-movie-parents.py` (63 items re-linked, DB backup `jellyfin.db.pre-fix-20261015-194419`).
- **Cause 3:** sync-library.sh rebuilt the list from whatever Jellyfin returned, so travel mode wiped the drive films.
  Now it keeps the last-known drive films when the drive is unplugged or Jellyfin returns none, and merges
  laptop+drive duplicates (`locations`, `paths`, `drive_online` in library.json).

### Drive / travel modes — AUTOMATIC (2026-10-15)
- `jellyfin-mode [auto|drive|travel|status]` swaps three matched sets together (Jellyfin stopped first):
  data (DB), config, root (= which libraries exist). Drive: `/Volumes/Backup Plus/.jellyfin-{data,config,root}`.
  Travel: `~/Library/Application Support/jellyfin/{data,config,root}.travel` (libraries: Travel = ~/Movies, TV (laptop), Classes (laptop) = ~/jellyfin-travel-classes, the Instagram course's Mac copy, added 2026-12-19).
- Why: libraries used to be ONE local folder shared by both modes; travel mode pointed at a missing drive and the drive
  libraries got removed/re-added → full re-import of ~520 films (the slow "recreating"). Now neither mode's libraries change.
- `~/jellyfin-start` (login launcher; source = repo `jellyfin-start`) runs `jellyfin-mode auto`, scans (incremental), syncs
  the film list. ONE watchdog, `jellyfin-watchdog.sh` (installed at ~/; started by the launcher and by the keep-awake
  agent `jellyfin-caffeinate.sh` if missing): drive gone ~40 s -> travel mode; back -> drive mode; Jellyfin died after a
  drive blink or a wake from sleep -> restarted in the right mode. Control app Stop/Eject kill it, so those stay stopped.
  (2026-12-13: the agent's old inline watchdog shut Jellyfin down on a wake-up blink; it stayed off 5 h.)
- **Won't open with drive unplugged? (fixed 2026-10-19)** run `bash ~/jellyfin-mac-setup/jellyfin-mode auto --start`. Cause: cache was
  never swapped (stayed -> drive) and opening Jellyfin.app directly skips the mode switch. cache is now part of the swap.
- Travel instance setup wizard was never completed (no account) → completed with pjdruck/8544 (2026-10-15).
- Timings measured: travel→drive ready ~30-40 s (541 films, no rebuild); drive scan with nothing new ~50 s; travel start ~5 s.
- Old shared library list kept at `~/Library/Application Support/jellyfin/root.local-backup-20261015`; old launcher at
  `~/jellyfin-start.backup-20261015`.

### Jellyfin Control.app + "Check TV Connection" (2026-12-11)
- Installed app: `~/Documents/Jellyfin Control.app` (menu: Check TV Connection, Show URL, Scan, Drive/Travel mode, Eject, Stop,
  Troubleshoot). Source: repo `jellyfin-control.applescript` + `jellyfin-{drive,travel,eject}.sh` + `jellyfin-network-check.py` (copied into
  the app's Contents/Resources). Rebuild: `osacompile` the .applescript over Contents/Resources/Scripts/main.scpt, then
  `codesign --force --deep --sign -` the app. The copy on the drive root is an older version.
- **Fire Stick "Unable to connect to server":** run Check TV Connection. It pings the whole network so the Fire Stick
  finds the Mac. Works on any Wi-Fi. Lists every device with a name (TV announcement, router list, Bonjour; your Fire Stick by MAC
  `80:6d:71:ed:15:14` in KNOWN), plus a Details view (IP, hardware address, name source). Never tell the user to add http://.
- The check runs as the on-demand LaunchAgent `com.jellyfin.netcheck` (repo plist, installed in ~/Library/LaunchAgents),
  because macOS Local Network privacy blocks the app's own pings. After rebuilding the app nothing else is needed.

### Architecture
- One Seagate drive = one Jellyfin setup
- Plug into Mac or phone, start Jellyfin, stream to TV or any WiFi device
- Same account (pjdruck), same collections, same watch history
- Drive has: `.jellyfin-data/`, `.jellyfin-config/`, `All Movies/`, `TV/`
- Only one device runs Jellyfin at a time (drive can only be plugged into one)
- Travel mode: `~/Movies` scans locally even without the drive connected

### Key Paths
- Mac Jellyfin data: `~/Library/Application Support/jellyfin/` (symlinked to drive)
- Drive data: `/Volumes/Backup Plus/.jellyfin-data` (Mac mount point)
- Drive data: `/mnt/media_rw/6100-18DF/.jellyfin-data` (Android raw mount)
- Proot mount target: `/Volumes/Backup Plus` (inside Debian, matches Mac path)
- Travel media: `~/Movies` (local Mac storage, no drive needed)
- Server URL: `http://localhost:8096` or `http://192.168.1.55:8096` (Mac LAN IP)
- Login: pjdruck / 8544
- Server ID: stored in `/Volumes/Backup Plus/.jellyfin-data/device.txt`
- Current server ID: `52780cf3771445f48fb55101114f3663`

### TV Shows on Drive (Oct 2026)
- **ReLIFE:** 17 episodes (S01E01-13, S02E01-04) with normalized audio sidecars. At `/Volumes/Backup Plus/TV/ReLIFE/`
- **Monogatari Series (re-done 2026-12-14):** one copy at `/Volumes/Backup Plus/TV/Monogatari Series/`, 15 season
  folders `01 Bakemonogatari`, `02 Kizumonogatari`, then release order; Jellyfin season names set to match.
  Scripts: `organize-monogatari.py` (layout), `compare-monogatari-copies.py` (`--held` compares against held
  originals; was used before removing the old duplicate copy: 103/103 identical), `name-monogatari-jellyfin.py`.
  If arcs vanish from Jellyfin: POST /Items/{seasonId}/Refresh?Recursive=true per season.

### TV Connection Troubleshooting
- **Home:** Sony Bravia (10+ years old), Jellyfin Android TV app from Play Store
- **Bangalore:** Fire Stick (not currently in use)
- **HTTPS Timeout Trap on Manual Entry:** Android TV probes HTTPS first if `http://` is omitted; Jellyfin has HTTPS disabled, causing a 20-30s timeout. Always type `http://` explicitly (`http://192.168.1.55:8096`) to bypass HTTPS probing, or wait 15-30s on the server screen for UDP Auto-Discovery.
- **Server ID Mismatch (Drive vs Travel mode):** Drive has Server ID `52780cf3...`, Travel had `9c2fa4a0...`. Switching modes triggers "Unable to connect" / "Server Mismatch" because the TV caches the ID. Fix: keep `device.txt` identical in both modes.
- **Recovery steps if stuck:**
  1. TV Settings → Apps → Jellyfin → **Clear Data**
  2. **Force-stop the app 4+ times** (Clear Data alone doesn't flush in-memory state on old Android TV)
  3. Reopen app, wait 15s for auto-discovery tile or enter `http://192.168.1.55:8096` directly.
- Mac browser "Server Mismatch": hard refresh (`Cmd+Shift+R`)
- NEVER suggest using the TV's web browser — too painful to type URLs on a remote

### CRITICAL SAFETY RULES
- **NEVER use DELETE /Items/{id}** — it deletes physical files from disk. Use POST /Items/{id}/Refresh instead.
- **NEVER delete files** without explicit user instruction
- Always launch Jellyfin via `open /Applications/Jellyfin.app`, not the binary directly
- Drive drop-outs (2026-12-13/14, both while the Mac was on battery) crash Jellyfin (SIGBUS); the watchdog restarts
  it in travel mode and back in drive mode within ~2 min. Check afterwards: `PRAGMA quick_check` on jellyfin.db.
