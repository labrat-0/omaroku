#!/usr/bin/env python3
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

KEYS = {"VolumeUp", "VolumeDown", "VolumeMute", "PowerOn", "PowerOff", "Home",
        "Play", "Select", "Back", "Up", "Down", "Left", "Right"}


def device_info(ip):
    with urllib.request.urlopen(f"http://{ip}:8060/query/device-info", timeout=2) as r:
        xml = r.read().decode("utf-8", "replace")
    def field(name):
        m = re.search(rf"<{name}>(.*?)</{name}>", xml)
        return m.group(1) if m else ""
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
