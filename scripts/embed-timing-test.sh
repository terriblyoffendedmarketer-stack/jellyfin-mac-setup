#!/bin/bash
# embed-timing-test.sh — Times "put a processed audio track INSIDE the film" end to end, on the USB drive and on the
# Mac's SSD, without touching the original film. Step 1: make the 5.1 track (reads audio only). Step 2: write a new
# copy of the film with that track added (-c copy, nothing re-encoded). Outputs go to temp folders and are deleted.
# Usage: bash scripts/embed-timing-test.sh "<film file on the drive>" <mac temp dir>
# Requires: ffmpeg, ffprobe. Drive should be idle (no normalize run or library scan), or the numbers come out slow.
#
# Gotchas:
#   - The mix here is a CANDIDATE (5.1 kept, centre +3 dB, light compression). Same CPU cost class as the final one;
#     it is for timing only, not for listening.
#   - Drive temp folder: "/Volumes/Backup Plus/.embed-test" (hidden, deleted at the end).
set -u
FILM="$1"; MACTMP="$2"
DRIVETMP="/Volumes/Backup Plus/.embed-test"
MIX="pan=5.1|FL=FL|FR=FR|FC=1.41*FC|LFE=LFE|BL=BL|BR=BR,acompressor=threshold=0.125:ratio=2:attack=20:release=250:makeup=2:knee=6"
size_gb=$(python3 -c "import os,sys;print('%.2f'%(os.path.getsize(sys.argv[1])/1e9))" "$FILM")
dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$FILM")
echo "Film: $(basename "$FILM")  ${size_gb} GB  $(python3 -c "print('%.0f min'%($dur/60))")"

run() {  # run <label> <film path> <work dir>
    local label="$1" src="$2" dir="$3" t0 t1 t2
    mkdir -p "$dir"
    t0=$(date +%s)
    ffmpeg -v error -y -i "$src" -map 0:a:0 -af "$MIX" -c:a aac -b:a 384k "$dir/track.m4a" || { echo "$label: track FAILED"; return; }
    t1=$(date +%s)
    ext="${src##*.}"
    ffmpeg -v error -y -i "$src" -i "$dir/track.m4a" -map 0 -map 1:a -c copy \
        -metadata:s:a:1 title="Cinema Dialogue 5.1" "$dir/out.$ext" || { echo "$label: remux FAILED"; return; }
    t2=$(date +%s)
    out_dur=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$dir/out.$ext")
    echo "$label: make track $((t1 - t0)) s + write new film copy $((t2 - t1)) s = $((t2 - t0)) s total  (output ${out_dur%.*} s long, original ${dur%.*} s)"
    rm -rf "$dir"
}

run "USB DRIVE" "$FILM" "$DRIVETMP"

mkdir -p "$MACTMP"
t0=$(date +%s); cp "$FILM" "$MACTMP/"; t1=$(date +%s)
echo "Copy drive -> Mac (only for this test): $((t1 - t0)) s"
run "MAC SSD  " "$MACTMP/$(basename "$FILM")" "$MACTMP/work"
rm -f "$MACTMP/$(basename "$FILM")"
