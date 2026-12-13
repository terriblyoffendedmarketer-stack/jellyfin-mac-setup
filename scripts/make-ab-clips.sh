#!/bin/bash
# make-ab-clips.sh — Makes listening clips of one scene: 1 Original, 3 Gentler (less squeeze),
# 4 Gentler + clearer voices (voice band lifted in the middle of the stereo image only, dialogue ~2 dB lower).
# (Round 1 also had "2 New mix", the first Cinema Dialogue mix; the user found its dialogue/background too high.) All three are matched to the same overall loudness so ONLY the quiet/loud gap differs.
# Usage: bash scripts/make-ab-clips.sh <video with Cinema Dialogue track> <start seconds> <name> [out dir]
# Requires: ffmpeg, python3, scripts/loudness_estimate.py. Find a scene with scripts/find-dynamic-scene.py.
#
# Gotchas:
#   - Always the SAME fixed level across rounds (-24.8 LUFS). Round 2 was matched to Gentler's own level: 8 dB
#     louder, the original's dialogue suddenly sounded fine and Gentler's peaks hit 0 dB and got squashed.
#   - Without loudness matching the louder clip always "wins" in a comparison; match first.
#   - The Cinema Dialogue track index is found by name (title or mp4 handler_name), not assumed to be a:1.
set -e
V="$1"; S="$2"; N="$3"; O="${4:-$HOME/Documents/Claude Code/Jellyfin Mac/listening-tests}"; D=45
here="$(cd "$(dirname "$0")" && pwd)"; mkdir -p "$O"
# the original track is a:0; CD (Cinema Dialogue index) is only checked to make sure this is a processed film
idx=$(ffprobe -v error -select_streams a -show_entries stream_tags=title,handler_name -of csv=p=0 "$V" | grep -n "Cinema Dialogue" | head -1 | cut -d: -f1)
[ -n "$idx" ] || { echo "no Cinema Dialogue track in $V"; exit 1; }; CD=$((idx-1))
G=$(python3 -c "import sys;sys.path.insert(0,'$here');from loudness_estimate import estimate;print('%.1f'%max(-12,min(12,-24-estimate(sys.argv[1]))))" "$V")
G4=$(python3 -c "print($G-2)")
CLEAR="volume=${G4}dB,aformat=channel_layouts=stereo,stereotools=mode=lr>ms,equalizer=f=3000:t=o:w=1.5:g=4:c=FL,stereotools=mode=ms>lr,acompressor=threshold=0.07:ratio=2:attack=80:release=2000:makeup=1:knee=8,volume=3dB,alimiter=limit=0.891:attack=5:release=50:level=disabled"
# 5 = 4 with a slower compressor attack (300 ms instead of 80): the first moment of a loud sound gets through at
#     full contrast, then it settles. Limiter stays as a safety net.
IMPACT="${CLEAR/attack=80:release=2000/attack=300:release=2000}"
GENTLE="volume=${G}dB,aformat=channel_layouts=stereo,acompressor=threshold=0.07:ratio=2:attack=80:release=2000:makeup=1:knee=8,volume=3dB,alimiter=limit=0.891:attack=5:release=50:level=disabled"
T=$(mktemp -d)
ffmpeg -v error -y -ss "$S" -i "$V" -t $D -map 0:a:0 -ac 2 -c:a pcm_s16le "$T/1.wav"
ffmpeg -v error -y -ss "$S" -i "$V" -t $D -map 0:a:0 -af "$GENTLE" -ac 2 -c:a pcm_s16le "$T/3.wav"
ffmpeg -v error -y -ss "$S" -i "$V" -t $D -map 0:a:0 -af "$CLEAR" -ac 2 -c:a pcm_s16le "$T/4.wav"
ffmpeg -v error -y -ss "$S" -i "$V" -t $D -map 0:a:0 -af "$IMPACT" -ac 2 -c:a pcm_s16le "$T/5.wav"
lufs(){ ffmpeg -nostats -i "$1" -af ebur128 -f null - 2>&1 | grep " I:" | tail -1 | awk '{print $2}'; }
lra(){ ffmpeg -nostats -i "$1" -af ebur128 -f null - 2>&1 | grep "LRA:" | tail -1 | awk '{print $2}'; }
REF=${CLIP_LUFS:--24.8}   # FIXED level for every round (round 2 matched to Gentler = 8 dB louder: unfair, peaks hit 0 dB)
ffmpeg -v error -y -ss "$S" -i "$V" -t $D -map 0:v:0 -vf scale=-2:720 -c:v h264_videotoolbox -b:v 3M -an "$T/v.mp4"
SET=("1 Original" "4 Gentler + clearer voices" "5 Gentler + clearer voices + impact")
for lab in "${SET[@]}"; do k=${lab%% *}
  g=$(python3 -c "print(round($REF - $(lufs "$T/$k.wav"), 1))")
  ffmpeg -v error -y -i "$T/v.mp4" -i "$T/$k.wav" -map 0:v -map 1:a -af "volume=${g}dB,alimiter=limit=0.95:level=disabled" -c:v copy -c:a aac_at -b:a 256k -shortest "$O/$N - $lab.mp4"
  echo "$N - $lab: gap (LRA) $(lra "$T/$k.wav") LU"
done
rm -rf "$T"
