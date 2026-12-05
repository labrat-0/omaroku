#!/usr/bin/env -S python3 -I -S
"""State, preferences and input checks for the OmaRoku helper.

The panel polls `status`, so it has to be cheap: one process that reads the
state files directly instead of the shell helper spawning a tool per field.

  state.py status                    JSON for the panel
  state.py statedir                  create (if needed) and print the private runtime dir
  state.py pref <key> [default]      print one preference
  state.py setpref <key> <value>     store one preference (allowed keys only)
  state.py sync <tv> <ms|+ms|-ms>    set the audio sync for one TV, print it
  state.py tvip <ip>                 exit 0 if <ip> is a private IPv4 address

Two places hold data, and neither is ever opened through a path another
account could influence:

  runtime   $XDG_RUNTIME_DIR/omaroku (or /run/user/<uid>/omaroku): cast state,
            PIDs, the log. The base must be a directory this uid owns that
            nobody else can write; the omaroku folder inside is created 0700
            and checked the same way. There is no fallback to /tmp.
  prefs     ~/.local/state/omaroku/prefs.json. Every directory on the way is
            opened O_NOFOLLOW from its parent's descriptor and must be owned
            by this uid; the file must be a small regular file this uid owns;
            writes go to an O_EXCL temporary renamed through the verified
            directory descriptor. A symlink, FIFO or foreign file is refused.

Audio sync is stored per TV (keyed by the name the TV advertises), because
every TV model adds its own picture delay.
"""

import errno
import json
import os
import stat
import sys

# Only json, os and stat: this runs every few seconds, and importing
# subprocess, shutil or glob would cost more than the rest of the work.

UID = os.getuid()
PREFS_PARTS = (".local", "state", "omaroku")
PREFS_FILE = "prefs.json"
LIMIT = 64 * 1024
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
TOOLS = ("gpu-screen-recorder", "wf-recorder", "ffmpeg", "avahi-browse", "mpv", "pactl", "brightnessctl")

# Preference keys and the values each may take. Anything else is refused on
# write and ignored on read, so a hand-edited file cannot feed the helper.
PREF_CHOICES = {
    "sound": ("tv", "laptop", "both"),
    "camera": ("on", "off"),
    "corner": ("br", "bl"),
    "encoder": ("auto", "vaapi", "nvenc", "x264"),
}


class Refused(Exception):
    pass


# ------------------------------------------------------------------ checks

def valid_camera_device(value):
    return isinstance(value, str) and value.startswith("/dev/video") and value[10:].isdigit() and len(value) <= 13


def valid_tv_ip(value):
    """A private IPv4 address written plainly (no ipaddress import: kept cheap)."""
    parts = str(value).split(".")
    if len(parts) != 4 or not all(p.isdigit() and len(p) <= 3 and int(p) <= 255 for p in parts):
        return False
    a, b = int(parts[0]), int(parts[1])
    return a == 10 or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168)


def clean_name(value, limit=64):
    """Printable text only: no control, zero-width or bidi characters."""
    out = []
    for ch in str(value or ""):
        o = ord(ch)
        if o < 32 or o == 127 or 0x200B <= o <= 0x200F or 0x202A <= o <= 0x202E or 0x2066 <= o <= 0x2069 or o == 0xFEFF:
            continue
        out.append(ch)
    return "".join(out).strip()[:limit]


def clean_pref(key, value):
    if key in PREF_CHOICES:
        return value if value in PREF_CHOICES[key] else None
    if key == "camera_device":
        return value if valid_camera_device(value) else None
    return None


# ----------------------------------------------------------------- runtime

def owned_private_dir(fd, what):
    st = os.fstat(fd)
    if not stat.S_ISDIR(st.st_mode):
        raise Refused("%s is not a directory" % what)
    if st.st_uid != UID:
        raise Refused("%s is not owned by uid %d" % (what, UID))
    if st.st_mode & 0o022:
        raise Refused("%s is writable by others" % what)
    return fd


def runtime_base():
    base = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % UID
    if not base.startswith("/") or "\0" in base:
        raise Refused("runtime dir is not an absolute path")
    return base


def state_dir(create=True):
    """Path of the private runtime folder, created 0700 and verified."""
    base = runtime_base()
    bfd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        owned_private_dir(bfd, base)
        try:
            fd = os.open("omaroku", DIR_FLAGS, dir_fd=bfd)
        except FileNotFoundError:
            if not create:
                raise
            try:
                os.mkdir("omaroku", 0o700, dir_fd=bfd)
            except FileExistsError:
                pass
            fd = os.open("omaroku", DIR_FLAGS, dir_fd=bfd)
        except OSError as e:
            if e.errno in (errno.ELOOP, errno.ENOTDIR):
                raise Refused("omaroku runtime dir is a symlink or not a directory")
            raise
        try:
            owned_private_dir(fd, "omaroku runtime dir")
            if os.fstat(fd).st_mode & 0o077:
                os.fchmod(fd, 0o700)
        finally:
            os.close(fd)
    finally:
        os.close(bfd)
    return os.path.join(base, "omaroku")


def runtime_dir_quiet():
    try:
        return state_dir(create=False)
    except (OSError, Refused):
        return ""


# ------------------------------------------------------------------- prefs

def owned_dir(fd, what):
    st = os.fstat(fd)
    if not stat.S_ISDIR(st.st_mode):
        raise Refused("%s is not a directory" % what)
    if st.st_uid != UID:
        raise Refused("%s is not owned by uid %d" % (what, UID))
    return fd


def open_dir_nofollow(fd, name):
    try:
        return os.open(name, DIR_FLAGS, dir_fd=fd)
    except OSError as e:
        if e.errno in (errno.ELOOP, errno.ENOTDIR):
            raise Refused("%s is a symlink or not a directory" % name)
        raise


def open_prefs_dir(create):
    home = os.environ.get("HOME", "")
    if not home.startswith("/") or "\0" in home:
        raise Refused("HOME is not an absolute path")
    # HOME itself may resolve through a symlink (the account's business); it
    # still has to end at a directory this uid owns.
    fd = owned_dir(os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC), "HOME")
    try:
        for part in PREFS_PARTS:
            try:
                nfd = open_dir_nofollow(fd, part)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                nfd = open_dir_nofollow(fd, part)
            try:
                owned_dir(nfd, part)
            except Refused:
                os.close(nfd)
                raise
            os.close(fd)
            fd = nfd
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_bounded(fd):
    chunks, total = [], 0
    while total <= LIMIT:
        buf = os.read(fd, LIMIT + 1 - total)
        if not buf:
            break
        chunks.append(buf)
        total += len(buf)
    data = b"".join(chunks)
    if len(data) > LIMIT:
        raise Refused("prefs file is larger than %d bytes" % LIMIT)
    return data


def load_prefs():
    """Preferences as a dict; {} when absent. Raises Refused on a bad file."""
    try:
        dfd = open_prefs_dir(create=False)
    except FileNotFoundError:
        return {}
    try:
        try:
            fd = os.open(PREFS_FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=dfd)
        except FileNotFoundError:
            return {}
        except OSError as e:
            if e.errno == errno.ELOOP:
                raise Refused("prefs file is a symlink")
            raise
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != UID or st.st_size > LIMIT:
                raise Refused("prefs file is not a small regular file owned by this user")
            data = read_bounded(fd)
        finally:
            os.close(fd)
    finally:
        os.close(dfd)
    try:
        doc = json.loads(data.decode("utf-8")) if data else {}
    except (UnicodeDecodeError, ValueError):
        return {}
    if not isinstance(doc, dict):
        return {}
    out = {}
    for key, value in doc.items():
        if key == "sync" and isinstance(value, dict):
            sync = {}
            for tv, ms in list(value.items())[:64]:
                name = clean_name(tv)
                if name and isinstance(ms, int) and not isinstance(ms, bool):
                    sync[name] = max(-1000, min(1000, ms))
            out["sync"] = sync
        else:
            clean = clean_pref(key, value)
            if clean is not None:
                out[key] = clean
    return out


def prefs_or_empty():
    try:
        return load_prefs()
    except (OSError, Refused):
        return {}


def save_prefs(prefs):
    data = json.dumps(prefs).encode("utf-8")
    if len(data) > LIMIT:
        raise Refused("prefs would exceed %d bytes" % LIMIT)
    dfd = open_prefs_dir(create=True)
    try:
        tmp = ".%s.%s.tmp" % (PREFS_FILE, os.urandom(6).hex())
        tfd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600, dir_fd=dfd)
        try:
            view = memoryview(data)
            while view:
                view = view[os.write(tfd, view):]
            os.fsync(tfd)
            os.close(tfd)
            tfd = -1
            os.rename(tmp, PREFS_FILE, src_dir_fd=dfd, dst_dir_fd=dfd)
            os.fsync(dfd)
        except BaseException:
            if tfd >= 0:
                os.close(tfd)
            try:
                os.unlink(tmp, dir_fd=dfd)
            except OSError:
                pass
            raise
    finally:
        os.close(dfd)


# ------------------------------------------------------------------ status

def load(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read(4096).strip()
    except OSError:
        return default


def alive(pid):
    try:
        pid = int(pid)
        if pid <= 1:
            return False
        os.kill(pid, 0)
        return True
    except (ValueError, TypeError, OSError):
        return False


def sync_of(prefs, tv):
    value = (prefs.get("sync") or {}).get(tv, 0)
    return value if isinstance(value, int) else 0


def which(tool):
    return any(os.access(os.path.join(d, tool), os.X_OK)
               for d in os.environ.get("PATH", "/usr/bin").split(os.pathsep) if d)


def firewall_ok(target):
    if "ENABLED=yes" not in read("/etc/ufw/ufw.conf"):
        return True                     # no ufw: nothing needs opening
    if not valid_tv_ip(target):
        return True
    try:
        with open("/etc/ufw/user.rules") as f:
            rules = f.read(1 << 20)
    except OSError:
        return True                     # cannot tell; the helper asks when casting
    return f"tcp 7236 0.0.0.0/0 any {target} in" in rules


def screen_dark(sdir):
    if not sdir or not read(os.path.join(sdir, "backlight")):
        return False
    base = "/sys/class/backlight"
    try:
        names = os.listdir(base)
    except OSError:
        return False
    return any(read(os.path.join(base, n, "brightness")) == "0" for n in names)


def status():
    prefs = prefs_or_empty()
    sdir = runtime_dir_quiet()
    cast = load(os.path.join(sdir, "state.json"), {}) if sdir else {}
    if not isinstance(cast, dict):
        cast = {}
    cast = {k: clean_name(cast.get(k), 200) for k in ("state", "message", "name", "target", "output")
            if cast.get(k) is not None} | {"pid": cast.get("pid")}
    is_alive = alive(cast.get("pid"))
    tv = clean_name(read(os.path.join(sdir, "tvkey")) if sdir else "") or cast.get("name") or ""
    camera_dev = prefs.get("camera_device", "/dev/video0")
    remote = read(os.path.join(sdir, "remote")) if sdir and is_alive else ""
    encoder = read(os.path.join(sdir, "encoder")) if sdir else ""
    return {
        "installed": all(which(t) for t in TOOLS),
        "alive": is_alive,
        "extended": bool(sdir) and os.path.exists(os.path.join(sdir, "extended")),
        "firewall": firewall_ok(read(os.path.join(sdir, "target")) if sdir else ""),
        "encoder": encoder if encoder in ("vaapi", "nvenc", "x264") else "",
        "remote": remote if remote.isalnum() else "",
        "sound": prefs.get("sound", "tv"),
        "tv": tv,
        "sync": sync_of(prefs, tv),
        "screenOff": screen_dark(sdir),
        "camera": prefs.get("camera", "off"),
        "corner": prefs.get("corner", "br"),
        "hasCamera": os.path.exists(camera_dev),
        "cast": cast,
    }


# -------------------------------------------------------------------- main

def main(argv):
    try:
        if argv[:1] == ["status"]:
            print(json.dumps(status()))
            return 0
        if argv[:1] == ["statedir"]:
            print(state_dir(create=True))
            return 0
        if argv[:1] == ["tvip"] and len(argv) == 2:
            return 0 if valid_tv_ip(argv[1]) else 1
        if argv[:1] == ["pref"] and len(argv) in (2, 3):
            default = argv[2] if len(argv) == 3 else ""
            value = prefs_or_empty().get(argv[1], default)
            print(value if isinstance(value, str) else default)
            return 0
        if argv[:1] == ["setpref"] and len(argv) == 3:
            key, value = argv[1], argv[2]
            if clean_pref(key, value) is None:
                print("state.py: refused preference %s=%r" % (key, value), file=sys.stderr)
                return 3
            prefs = load_prefs()
            prefs[key] = value
            save_prefs(prefs)
            return 0
        if argv[:1] == ["sync"] and len(argv) == 3:
            tv, arg = clean_name(argv[1]), argv[2]
            if not tv:
                print("state.py: no TV name", file=sys.stderr)
                return 2
            prefs = load_prefs()
            try:
                ms = sync_of(prefs, tv) + int(arg) if arg[:1] in "+-" else int(arg)
            except ValueError:
                print("usage: state.py sync <tv> <ms|+ms|-ms>", file=sys.stderr)
                return 2
            ms = max(-1000, min(1000, ms))
            sync = prefs.setdefault("sync", {})
            if tv not in sync and len(sync) >= 64:
                sync.pop(next(iter(sync)))
            sync[tv] = ms
            save_prefs(prefs)
            print(ms)
            return 0
    except Refused as e:
        print("state.py: refused: %s" % e, file=sys.stderr)
        return 3
    except OSError as e:
        print("state.py: %s" % e, file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
