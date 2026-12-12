#!/usr/bin/python3
# jellyfin-network-check.py — "Check TV Connection" for Jellyfin Control.app. Works on ANY Wi-Fi (home, hotel, a
# friend's place): pings every address on the Mac's current network so each device learns where the Mac is (this is
# what fixes the TV/Fire Stick "Unable to connect to server"), then lists every device that answered with a readable
# name (e.g. "Sony KD-49X8200E", "My Fire Stick") plus details (IP, hardware address, where the name came from).
#
# Usage: /usr/bin/python3 -I jellyfin-network-check.py
#   Output: summary lines, a line "@@DETAILS@@", detail lines, then "@@VERDICT@@ GREEN|YELLOW|RED" (read by the app).
# Requires: macOS stock tools only (/usr/bin/python3 3.9, ping, arp, ipconfig, dig). Bundled in the app's Resources.
#
# Gotchas:
#   - Fire Stick "Unable to connect" (recurring, 2026-12-11): no request reached Jellyfin and the Mac had no record of
#     the Fire Stick ("No route to host"). After the Mac pinged it, it connected with nothing else changed. The ping sweep is the fix.
#   - Names come from 3 places: TVs announce themselves (SSDP, same as casting apps; gives "Sony KD-49X8200E"),
#     the router's device list (reverse DNS, e.g. "CMF-by-Nothing-Phone-1"), and Bonjour (".local" names). The Fire
#     Stick gives none of these, so it is recognised by its hardware address in KNOWN below.
#   - Phones and laptops often use a random ("private") hardware address. Those are flagged, not matched to a vendor.
#   - Sweeps the Mac's /24 (e.g. 192.168.1.1-254). Hotel Wi-Fi that isolates devices returns nothing; that shows YELLOW.
#   - Runs as the launchd job com.jellyfin.netcheck (the app kickstarts it, reads ~/.jellyfin-netcheck.out): macOS
#     Local Network privacy blocked pings started by the app itself (0 devices found), and AppleScript apps can't be
#     added to that list. launchd runs jobs throttled, so 500 ping processes took ~90 s; one UDP packet per address does the same job in ~20 s.
#   - Never print the address with "http://" in front. The user doesn't want it.
import re, socket, subprocess, threading, time, urllib.request

KNOWN = {"80:6d:71:ed:15:14": "My Fire Stick"}   # add your own devices here: hardware address -> name
TV_WORDS = ("tv", "bravia", "fire", "roku", "chromecast", "webos", "tizen", "android", "shield", "apple tv")


def run(cmd, timeout=5):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def norm_mac(m):
    return ":".join(p.zfill(2) for p in m.lower().split(":")) if ":" in m else m


def is_private_mac(m):
    try:
        return bool(int(m.split(":")[0], 16) & 0x02)
    except ValueError:
        return False


def ssdp_discover(found, seconds=3):
    """Ask TVs/streamers to announce themselves; fill found[ip] with their name."""
    msg = ('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: "ssdp:discover"\r\n'
           'MX: 2\r\nST: ssdp:all\r\n\r\n').encode()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(0.5)
    locs = {}
    try:
        for _ in range(2):
            s.sendto(msg, ("239.255.255.250", 1900))
        end = time.time() + seconds
        while time.time() < end:
            try:
                data, addr = s.recvfrom(4096)
            except socket.timeout:
                continue
            m = re.search(r"(?im)^location:\s*(\S+)", data.decode(errors="ignore"))
            if m:
                locs.setdefault(addr[0], set()).add(m.group(1))
    except OSError:
        return
    for ip, urls in locs.items():
        for url in urls:
            try:
                x = urllib.request.urlopen(url, timeout=2).read().decode(errors="ignore")
            except Exception:
                continue
            g = lambda t: ((re.search(r"<%s>(.*?)</%s>" % (t, t), x) or [None, ""])[1]).strip()
            name, maker, model = g("friendlyName"), g("manufacturer"), g("modelName")
            if not name:
                continue
            label = name
            brand = maker.split()[0] if maker else ""
            if brand and brand.lower() not in name.lower():
                label = "%s %s" % (brand, name)
            if model and model.lower() not in label.lower() and model != "MediaRenderer":
                label += " (%s)" % model
            found.setdefault(ip, label)
            break


def reverse_names(ip, out, gateway):
    # ask the router directly: socket.gethostbyaddr() returned nothing on macOS for these
    if gateway:
        r = run(["dig", "+short", "+time=1", "+tries=1", "-x", ip, "@" + gateway], timeout=3)
        if r and not r.startswith(";;"):
            out["router"] = r.splitlines()[0].rstrip(".").split(".")[0]
    r = run(["dig", "+short", "+time=1", "+tries=1", "-x", ip, "@224.0.0.251", "-p", "5353"], timeout=3)
    if r and not r.startswith(";;"):
        out["bonjour"] = r.splitlines()[0].rstrip(".")


def main():
    iface, ip = "en0", run(["ipconfig", "getifaddr", "en0"])
    if not ip:
        iface, ip = "en1", run(["ipconfig", "getifaddr", "en1"])
    if not ip:
        print("❌  The Mac is not connected to any network.\n@@DETAILS@@\n@@VERDICT@@ RED")
        return
    prefix = ip.rsplit(".", 1)[0]
    gateway = run(["ipconfig", "getoption", iface, "router"])

    try:
        urllib.request.urlopen("http://%s:8096/System/Info/Public" % ip, timeout=3)
        server_ok = True
    except Exception:
        server_ok = False

    # 1. reach every address twice: this is what makes each device learn where the Mac is. Sending one empty UDP
    #    packet to each address makes the Mac ask "who has this address?" for all of them, the same as a ping
    #    does. Done from Python, not 254 ping processes: under launchd (background, throttled) those took ~90 s.
    u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for _ in range(2):
        for i in range(1, 255):
            if "%s.%d" % (prefix, i) != ip:
                try:
                    u.sendto(b"", ("%s.%d" % (prefix, i), 9))
                except OSError:
                    pass
        time.sleep(1.5)
    u.close()

    # 2. who answered
    devices = {}
    for line in run(["arp", "-an", "-i", iface]).splitlines():
        m = re.search(r"\(([\d.]+)\) at ([0-9a-f:]+)", line)
        if m and m.group(1).startswith(prefix + ".") and m.group(1) not in (ip, prefix + ".255"):
            devices[m.group(1)] = {"mac": norm_mac(m.group(2))}

    # 3. names, all lookups at once
    ssdp = {}
    threads = [threading.Thread(target=ssdp_discover, args=(ssdp,))]
    threads += [threading.Thread(target=reverse_names, args=(d, devices[d], gateway)) for d in devices]
    for t in threads:
        t.start()
    for t in threads:
        t.join(8)

    rows = []
    for dip, d in devices.items():
        mac = d["mac"]
        if mac in KNOWN:
            name, source = KNOWN[mac], "your saved device"
        elif dip in ssdp:
            name, source = ssdp[dip], "TV/streamer announcement"
        elif d.get("router"):
            name, source = d["router"], "router's device list"
        elif d.get("bonjour"):
            name, source = d["bonjour"], "Bonjour (.local)"
        else:
            name, source = "Unknown device", "no name given"
        if dip == gateway:
            name = "Router" + ("" if name == "Unknown device" else " (%s)" % name)
        low = name.lower()
        if mac in KNOWN:
            icon, rank = "⭐", 0
        elif dip in ssdp or any(w in low for w in TV_WORDS):
            icon, rank = "📺", 1
        elif "phone" in low or "iphone" in low or "ipad" in low or "macbook" in low:
            icon, rank = "📱", 2
        elif dip == gateway:
            icon, rank = "📡", 4
        else:
            icon, rank = "•", 3
        if is_private_mac(mac) and mac not in KNOWN:
            source += ", private hardware address (phone/laptop)"
        rows.append((rank, int(dip.rsplit(".", 1)[1]), icon, name, dip, mac, source))
    rows.sort()

    seen = [r for r in rows if r[2] != "📡"]
    print("✅  Jellyfin answering at %s:8096" % ip if server_ok
          else "❌  Jellyfin is NOT answering at %s:8096. Start or restart it first" % ip)
    print("TV address:  %s:8096" % ip)
    print("")
    if seen:
        print("These %d device(s) can see the Mac now:" % len(seen))
        for r in rows:
            print("%s  %s   (%s)" % (r[2], r[3], r[4]))
    else:
        print("No devices answered. This Wi-Fi may block devices from")
        print("talking to each other (common in hotels).")
    print("@@DETAILS@@")
    print("Network: %s.x on %s   Mac: %s   Router: %s" % (prefix, iface, ip, gateway or "?"))
    print("")
    for r in rows:
        print("%s  %s\n     IP %s   hardware %s\n     name from: %s" % (r[2], r[3], r[4], r[5], r[6]))
    verdict = "RED" if not server_ok else ("GREEN" if seen else "YELLOW")
    print("@@VERDICT@@ " + verdict)


if __name__ == "__main__":
    main()
