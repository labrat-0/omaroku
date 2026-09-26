#!/usr/bin/env -S python3 -I -S
"""Fast state and preference access for the OmaRoku helper.

The panel polls `status`, so it has to be cheap: one process that reads the
state files directly instead of the shell helper spawning a tool per field.

  state.py status                 JSON for the panel
  state.py sync <tv> <ms|+ms|-ms> set the audio sync for one TV, print it

Audio sync is stored per TV (keyed by the name the TV advertises), because
every TV model adds its own picture delay.
"""

import json
import os
import sys

# Only json and os: this runs every few seconds, and importing subprocess,
# shutil and glob cost more than the rest of the work together.

STATE_DIR = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), "omaroku")
PREFS = os.path.join(os.environ.get("XDG_STATE_HOME", os.path.expanduser("~/.local/state")),
                     "omaroku", "prefs.json")
TOOLS = ("gpu-screen-recorder", "wf-recorder", "ffmpeg", "avahi-browse", "mpv", "pactl", "brightnessctl")


def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


def save_prefs(prefs):
    os.makedirs(os.path.dirname(PREFS), mode=0o700, exist_ok=True)
    tmp = PREFS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(prefs, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, PREFS)


def alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except (ValueError, TypeError, OSError):
        return False


def sync_of(prefs, tv):
    try:
        return int((prefs.get("sync") or {}).get(tv, 0))
    except (TypeError, ValueError):
        return 0


def which(tool):
    return any(os.access(os.path.join(d, tool), os.X_OK)
               for d in os.environ.get("PATH", "/usr/bin").split(os.pathsep) if d)


def extended():
    # The helper marks the virtual display when it creates it, and clears
    # the mark when it removes it, so no hyprctl round trip is needed here.
    return os.path.exists(os.path.join(STATE_DIR, "extended"))


def firewall_ok(target):
    if "ENABLED=yes" not in read("/etc/ufw/ufw.conf"):
        return True                     # no ufw: nothing needs opening
    if not target:
        return True
    return f"tcp 7236 0.0.0.0/0 any {target} in" in read("/etc/ufw/user.rules")


def screen_dark():
    if not read(os.path.join(STATE_DIR, "backlight")):
        return False
    base = "/sys/class/backlight"
    try:
        names = os.listdir(base)
    except OSError:
        return False
    return any(read(os.path.join(base, n, "brightness")) == "0" for n in names)


def status():
    prefs = load(PREFS, {})
    cast = load(os.path.join(STATE_DIR, "state.json"), {})
    is_alive = alive(cast.get("pid"))
    tv = read(os.path.join(STATE_DIR, "tvkey")) or cast.get("name") or ""
    camera_dev = prefs.get("camera_device", "/dev/video0")
    return {
        "installed": all(which(t) for t in TOOLS),
        "alive": is_alive,
        "extended": extended(),
        "firewall": firewall_ok(read(os.path.join(STATE_DIR, "target"))),
        "encoder": read(os.path.join(STATE_DIR, "encoder")),
        "remote": read(os.path.join(STATE_DIR, "remote")) if is_alive else "",
        "sound": prefs.get("sound", "tv"),
        "tv": tv,
        "sync": sync_of(prefs, tv),
        "screenOff": screen_dark(),
        "camera": prefs.get("camera", "off"),
        "corner": prefs.get("corner", "br"),
        "hasCamera": os.path.exists(camera_dev),
        "cast": cast,
    }


def main(argv):
    if argv[:1] == ["status"]:
        print(json.dumps(status()))
        return 0
    if len(argv) == 3 and argv[0] == "sync":
        tv, arg = argv[1], argv[2]
        prefs = load(PREFS, {})
        try:
            ms = sync_of(prefs, tv) + int(arg) if arg[:1] in "+-" else int(arg)
        except ValueError:
            print("usage: state.py sync <tv> <ms|+ms|-ms>", file=sys.stderr)
            return 2
        ms = max(-1000, min(1000, ms))
        prefs.setdefault("sync", {})[tv] = ms
        save_prefs(prefs)
        print(ms)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
