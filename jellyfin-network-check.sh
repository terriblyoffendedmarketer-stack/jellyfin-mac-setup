#!/bin/bash
# jellyfin-network-check.sh — "Check TV Connection" for Jellyfin Control.app. Pings every address on the home
# network so the Mac announces itself to all devices, then reports whether the Fire Stick answered.
# GREEN = the Fire Stick can see the Mac now; connect from the TV.
#
# Usage: bash jellyfin-network-check.sh          (prints a report; last line is GREEN, YELLOW or RED)
# Requires: macOS ping/arp/ipconfig, curl. No installs. Copied into Jellyfin Control.app/Contents/Resources/.
#
# Gotchas:
#   - The recurring Fire Stick "Unable to connect to server": no request reached Jellyfin, and the Mac had no
#     record of the Fire Stick (ping said "No route to host"). After the Mac pinged it, the Fire Stick connected
#     with nothing else changed (2026-12-11). Pinging from the Mac is the fix; this script just does it for every device.
#   - A sleeping Fire Stick doesn't answer. Wake it with the remote first, then run this.
#   - The Fire Stick is found by its hardware (MAC) address, not its IP, because the router can give it a new IP.
#   - Show the address as IP:8096, never with "http://" in front. The user doesn't want it.

FIRESTICK_MAC="80:6d:71:ed:15:14"   # Fire Stick, seen 2026-12-11 at 192.168.1.41

norm_mac() { # arp drops leading zeros ("8:0:..."); pad each part to two digits
    echo "$1" | awk -F: '{for(i=1;i<=NF;i++){printf "%s%02s", (i>1?":":""), $i}}' | tr ' ' 0 | tr 'A-F' 'a-f'
}

IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null)
if [ -z "$IP" ]; then
    echo "❌  Mac is not connected to a network"
    echo "RED"
    exit 0
fi
PREFIX=${IP%.*}

# 1. Is the server answering on the network address (not just localhost)?
if curl -s -o /dev/null --max-time 3 "http://$IP:8096/System/Info/Public"; then
    SERVER_OK=yes
    echo "✅  Jellyfin answering at $IP:8096"
else
    SERVER_OK=no
    echo "❌  Jellyfin NOT answering at $IP:8096. Start or restart it first"
fi

# 2. Ping every address on the network, twice: this is what makes devices learn where the Mac is.
for round in 1 2; do
    for i in $(seq 1 254); do
        [ "$PREFIX.$i" = "$IP" ] && continue
        ping -c 1 -t 1 "$PREFIX.$i" > /dev/null 2>&1 &
    done
    wait
done

# 3. Who answered?
FS_IP=""
OTHERS=0
while read -r line; do
    dev_ip=$(echo "$line" | sed -n 's/.*(\([0-9.]*\)).*/\1/p')
    dev_mac=$(norm_mac "$(echo "$line" | awk '{print $4}')")
    case "$dev_ip" in "$IP"|"$PREFIX.255"|"$PREFIX.1"|"") continue ;; esac
    if [ "$dev_mac" = "$FIRESTICK_MAC" ]; then FS_IP=$dev_ip; else OTHERS=$((OTHERS + 1)); fi
done < <(arp -an -i en0 2>/dev/null | grep -v incomplete | grep "$PREFIX\.")

if [ -n "$FS_IP" ]; then
    echo "✅  Fire Stick found at $FS_IP and can see the Mac"
else
    echo "❌  Fire Stick not found. Wake it with the remote, then check again"
fi
echo "ℹ️  $OTHERS other device(s) on the network"
echo ""
echo "TV address:  $IP:8096"

if [ "$SERVER_OK" = yes ] && [ -n "$FS_IP" ]; then echo "GREEN"
elif [ "$SERVER_OK" = yes ]; then echo "YELLOW"
else echo "RED"; fi
