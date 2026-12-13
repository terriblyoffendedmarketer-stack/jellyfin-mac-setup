# Sidecar era (until 2026-12-13)

These made separate `.Normalized Stereo.<lang>.aac` audio files next to each film (compressor and loudnorm passes).
They were replaced by `scripts/embed-cinema-track.py`, which puts a "Cinema Dialogue" track inside the film. Sidecars
made Jellyfin rebuild the stream live, so subtitles drifted after a rewind, pause or quality change.

To go back to the old way, copy a `.command` file back to ~/Movies (remove the "(... copy)" part of the name).
They call scripts in the older clone at `~/Documents/Claude Code/Jellyfin Mac/jellyfin-mac-setup/scripts`
(normalize-sidecar.py, loudnorm-sidecar.py, find-unprocessed.py), which were left untouched.
