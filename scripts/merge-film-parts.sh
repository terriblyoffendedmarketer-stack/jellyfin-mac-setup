#!/bin/bash
# merge-film-parts.sh — Joins a film split into parts (Part 1, Part 2...) into one file, losslessly.
# Usage: bash scripts/merge-film-parts.sh "<output.mp4>" "<part1>" "<part2>" [...]
# Requires: ffmpeg, ffprobe. Parts must have identical streams (same codecs/sizes/track layout).
# Checks: output duration = sum of parts (within 2 s), all tracks kept, last 20 s decodes. Only then are the
# parts moved to the drive Trash (never rm). Output is written to a hidden temp name first.
#
# Gotchas:
# - Concat demuxer + -c copy only works when every part has the same streams; compare with ffprobe first.
# - Keep track titles/dispositions: -map 0 keeps all tracks, incl. the Cinema Dialogue track (default).
set -euo pipefail
out="$1"; shift
dir=$(dirname "$out"); tmp="$dir/.$(basename "$out").merge-tmp.mp4"; list=$(mktemp -t merge-list)
trap 'rm -f "$list"' EXIT
total=0
for p in "$@"; do
  printf "file '%s'\n" "${p//\'/\'\\\'\'}" >> "$list"
  d=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$p"); total=$(python3 -c "print($total+$d)")
done
ffmpeg -v error -y -f concat -safe 0 -i "$list" -map 0 -c copy -map_metadata 0 -disposition:a:1 default -disposition:a:0 0 -movflags +faststart "$tmp"
got=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$tmp")
n_in=$(ffprobe -v error -show_entries stream=index -of csv=p=0 "$1" | wc -l); n_out=$(ffprobe -v error -show_entries stream=index -of csv=p=0 "$tmp" | wc -l)
python3 -c "import sys; sys.exit(0 if abs($got-$total)<2 else 1)" || { echo "FAIL: duration $got vs $total"; rm -f "$tmp"; exit 1; }
[ "$n_in" = "$n_out" ] || { echo "FAIL: tracks $n_out vs $n_in"; rm -f "$tmp"; exit 1; }
ffmpeg -v error -sseof -20 -i "$tmp" -f null - 2>&1 | grep -q . && { echo "FAIL: end does not decode"; rm -f "$tmp"; exit 1; }
mv "$tmp" "$out"
TR="/Volumes/Backup Plus/.Trashes/501"; mkdir -p "$TR"
for p in "$@"; do mv "$p" "$TR/"; rm -f "$(dirname "$p")/._$(basename "$p")"; done
echo "OK: $(basename "$out") $(python3 -c "print(round($got/60,1))") min, $n_out tracks; parts moved to Trash"
