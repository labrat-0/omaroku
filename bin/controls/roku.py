#!/usr/bin/env -S python3 -I
"""Roku remote control over ECP (External Control Protocol, HTTP on 8060).

  roku.py probe <ip>       exit 0 and print device info JSON if the TV answers
  roku.py key <ip> <key>   press a remote key: VolumeUp, VolumeDown,
                           VolumeMute, PowerOn, PowerOff, Home, ...

ECP must be allowed on the TV (Settings > System > Advanced system settings >
Control by mobile apps). Volume keys drive the TV's own speakers on a Roku
TV; on a Roku stick they only work through HDMI-CEC.
"""

import json
import re
import sys
import urllib.request

MAX_REPLY = 64 * 1024   # a device-info reply is a few KB


def private_ipv4(ip):
    parts = str(ip).split(".")
    if len(parts) != 4 or not all(p.isdigit() and len(p) <= 3 and int(p) <= 255 for p in parts):
        return False
    a, b = int(parts[0]), int(parts[1])
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


KEYS = {"VolumeUp", "VolumeDown", "VolumeMute", "PowerOn", "PowerOff", "Home",
        "Play", "Select", "Back", "Up", "Down", "Left", "Right"}


def device_info(ip):
    if not private_ipv4(ip):
        raise ValueError("not a private IPv4 address")
    with urllib.request.urlopen(f"http://{ip}:8060/query/device-info", timeout=2) as r:
        xml = r.read(MAX_REPLY + 1)
    if len(xml) > MAX_REPLY:
        raise ValueError("device-info reply too large")
    xml = xml.decode("utf-8", "replace")
    def field(name):
        m = re.search(rf"<{name}>([^<]{{0,128}})</{name}>", xml)
        return m.group(1).strip() if m else ""
    return {"model": field("model-name"), "isTv": field("is-tv") == "true",
            "name": field("user-device-name") or field("friendly-device-name"),
            "power": field("power-mode")}


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "probe":
        try:
            print(json.dumps(device_info(sys.argv[2])))
            return 0
        except Exception:
            return 1
    if len(sys.argv) >= 4 and sys.argv[1] == "key":
        key = sys.argv[3]
        if not private_ipv4(sys.argv[2]):
            print("not a private IPv4 address", file=sys.stderr)
            return 2
        if key not in KEYS:
            print(f"unknown key {key}", file=sys.stderr)
            return 2
        req = urllib.request.Request(f"http://{sys.argv[2]}:8060/keypress/{key}", method="POST", data=b"")
        urllib.request.urlopen(req, timeout=2).read()
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
