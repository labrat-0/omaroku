#!/usr/bin/env -S python3 -I
"""Miracast (Wi-Fi Display over MS-MICE) source for OmaRoku.

Speaks to TVs that advertise _display._tcp on the home network, which is how
Roku and most recent Miracast TVs accept a PC. The flow:

  1. TCP to the TV on 7250, send MICE SOURCE_READY naming our RTSP port.
  2. The TV connects back to us on 7236; we run the WFD RTSP exchange
     (M1-M7) as the source.
  3. On PLAY, wf-recorder captures the chosen Hyprland output straight from
     the compositor (no portal), ffmpeg remuxes it to the PIDs the WFD spec
     uses, and we wrap the MPEG-TS in RTP and send it to the TV's UDP port.

Usage:
  miracast.py discover
  miracast.py cast --ip 192.168.1.50 --output eDP-1 [--name "Roku"]
  miracast.py cast --ip 192.168.1.50 --output session   audio session, see bin/session.py
"""

import argparse
import importlib.util
import collections
import json
import os
import random
import select
import signal
import socket
import struct
import subprocess
import sys
import time

RTSP_PORT = 7236
MICE_PORT = 7250

# bin/state.py owns the private runtime folder and the preferences file; load
# it by path (this runs isolated, so the script's folder is not on sys.path).
_spec = importlib.util.spec_from_file_location(
    "omaroku_state", os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "state.py"))
STATEPY = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(STATEPY)

STATE_DIR = STATEPY.state_dir(create=True)
STATE_FILE = os.path.join(STATE_DIR, "state.json")
LOG = os.path.join(STATE_DIR, "omaroku.log")

# Limits on what the TV and the network may send us.
RTSP_MAX_BUFFER = 64 * 1024
RTSP_MAX_HEADERS = 64
MAX_SINKS = 32

# What we tell the TV we send: 1080p30 H.264 Constrained High, level 4.1,
# and AAC-LC 48 kHz stereo. The video field layout is copied from what
# gnome-network-displays sends, which Roku accepts.
VIDEO_FORMATS = "00 00 02 08 00000080 00000000 00000000 00 0000 0000 00 none none"
AUDIO_CODECS = "AAC 00000001 00"


def log(msg):
    line = time.strftime("%H:%M:%S ") + msg
    print(line, file=sys.stderr, flush=True)


def write_state(**state):
    state["pid"] = os.getpid()
    state["time"] = int(time.time())
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f)
    os.replace(tmp, STATE_FILE)


# ---------------------------------------------------------------- discovery

def discover(timeout=5):
    """TVs advertising MS-MICE (Miracast over infrastructure)."""
    try:
        out = subprocess.run(
            ["avahi-browse", "-tpr", "_display._tcp"],
            capture_output=True, text=True, timeout=timeout + 2,
        ).stdout
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    seen, sinks = set(), []
    for line in out.splitlines():
        f = line.split(";")
        if len(f) < 9 or f[0] != "=":
            continue
        # Everything here came from the network: keep a private IPv4 address,
        # a valid port and a short printable name, or skip the entry.
        name = STATEPY.clean_name(decode_avahi(f[3][:512])) or "TV"
        ip, port = f[7], f[8]
        if not STATEPY.valid_tv_ip(ip) or not port.isdigit() or not 0 < int(port) < 65536:
            continue
        if ip in seen:
            continue
        seen.add(ip)
        sinks.append({"id": "miracast:" + ip, "backend": "miracast",
                      "name": name, "ip": ip, "port": int(port)})
        if len(sinks) >= MAX_SINKS:
            break
    return sinks


def decode_avahi(s):
    # avahi escapes bytes as \DDD (decimal)
    out, i = bytearray(), 0
    raw = s.encode()
    while i < len(raw):
        if raw[i] == 0x5C and i + 3 < len(raw) + 0 and raw[i + 1:i + 4].isdigit():
            out.append(int(raw[i + 1:i + 4]))
            i += 4
        else:
            out.append(raw[i])
            i += 1
    return out.decode("utf-8", "replace")


# --------------------------------------------------------------------- MICE

def mice_source_ready(hostname):
    # UTF-8 BOM prefix mirrors gnome-network-displays; it encodes as U+FEFF.
    name = ("﻿" + hostname[:120]).encode("utf-16-le")
    body = bytes([0x00]) + struct.pack(">H", len(name)) + name
    body += bytes([0x02]) + struct.pack(">H", 2) + struct.pack(">H", RTSP_PORT)
    body += bytes([0x03]) + struct.pack(">H", 16) + b"GnomeMICEDisplay"
    msg = bytes([0x01, 0x01]) + body  # version 1, SOURCE_READY
    return struct.pack(">H", len(msg) + 2) + msg


# --------------------------------------------------------------------- RTSP

class Rtsp:
    def __init__(self, sock):
        self.sock = sock
        self.buf = b""
        self.cseq = 0

    def fileno(self):
        return self.sock.fileno()

    def send_request(self, method, uri, body=None, headers=None):
        self.cseq += 1
        lines = [f"{method} {uri} RTSP/1.0", f"CSeq: {self.cseq}"]
        for k, v in (headers or {}).items():
            lines.append(f"{k}: {v}")
        data = body.encode() if body else b""
        if data:
            lines.append("Content-Type: text/parameters")
            lines.append(f"Content-Length: {len(data)}")
        raw = ("\r\n".join(lines) + "\r\n\r\n").encode() + data
        log(f">> {method} {uri} (CSeq {self.cseq})" + (f"\n{body.strip()}" if body else ""))
        self.sock.sendall(raw)
        return self.cseq

    def send_response(self, cseq, headers=None, code=200, reason="OK"):
        lines = [f"RTSP/1.0 {code} {reason}", f"CSeq: {cseq}"]
        for k, v in (headers or {}).items():
            lines.append(f"{k}: {v}")
        log(f">> {code} {reason} (CSeq {cseq}) {headers or ''}")
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())

    def read_messages(self):
        """Read what is available and return complete messages."""
        chunk = self.sock.recv(65536)
        if not chunk:
            raise ConnectionError("TV closed the RTSP connection")
        self.buf += chunk
        # The TV is a peer on the network, not trusted input: a message that
        # never ends, a huge body or a malformed first line ends the session.
        if len(self.buf) > RTSP_MAX_BUFFER:
            raise ConnectionError("TV sent an oversized RTSP message")
        msgs = []
        while True:
            end = self.buf.find(b"\r\n\r\n")
            if end < 0:
                break
            head = self.buf[:end].decode("utf-8", "replace").split("\r\n")
            if len(head) > RTSP_MAX_HEADERS:
                raise ConnectionError("TV sent too many RTSP headers")
            headers = {}
            for h in head[1:]:
                if ":" in h:
                    k, v = h.split(":", 1)
                    headers[k.strip().lower()] = v.strip()[:1024]
            raw_length = headers.get("content-length", "0")
            if not raw_length.isdigit() or int(raw_length) > RTSP_MAX_BUFFER:
                raise ConnectionError("TV sent an invalid Content-Length")
            length = int(raw_length)
            if len(self.buf) < end + 4 + length:
                break
            body = self.buf[end + 4:end + 4 + length].decode("utf-8", "replace")
            self.buf = self.buf[end + 4 + length:]
            first = head[0]
            parts = first.split()
            msg = {"headers": headers, "body": body, "first": first[:200]}
            if first.startswith("RTSP/"):
                if len(parts) < 2 or not parts[1].isdigit():
                    raise ConnectionError("TV sent a malformed RTSP status line")
                msg["type"] = "response"
                msg["code"] = int(parts[1])
            else:
                if len(parts) < 2:
                    raise ConnectionError("TV sent a malformed RTSP request line")
                msg["type"] = "request"
                msg["method"], msg["uri"] = parts[0][:32], parts[1][:256]
            log("<< " + first + (f"\n{body.strip()}" if body.strip() else ""))
            msgs.append(msg)
        return msgs


def rtp_port_of(value, default=None):
    """A UDP port the TV asked us to send to; ignore anything unusable."""
    value = str(value).strip()
    return int(value) if value.isdigit() and 1024 <= int(value) <= 65534 else default


def parse_params(body):
    out = {}
    for line in body.splitlines()[:64]:
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


# ------------------------------------------------------------------ stream

def kms_outputs():
    """Outputs gpu-screen-recorder can capture directly (real screens)."""
    try:
        out = subprocess.run(["gpu-screen-recorder", "--list-capture-options"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {l.split("|")[0] for l in out.splitlines() if "|" in l and not l.startswith("/dev/")}


def output_size(name):
    """Physical pixel size of a Hyprland output."""
    try:
        mons = json.loads(subprocess.run(["hyprctl", "monitors", "-j"], capture_output=True,
                                         text=True).stdout)
        for m in mons:
            if m["name"] == name:
                return int(m["width"]), int(m["height"])
    except (ValueError, KeyError, OSError):
        pass
    return 1920, 1080


def fit_1080(w, h):
    """Largest even size inside 1920x1080 with the output's aspect ratio."""
    scale = min(1920 / w, 1080 / h)
    return int(w * scale) // 2 * 2, int(h * scale) // 2 * 2


def encoder_args(kind, size):
    """wf-recorder codec/filter arguments per encoder; all emit 1080p30
    H.264 High 4.1 without B-frames, letterboxed to 16:9."""
    fw, fh = fit_1080(*size)
    gop = ["-p", "bf=0", "-p", "g=30"]
    if kind == "vaapi":
        # Capture, scale, pad and encode all stay on the GPU.
        filt = f"scale_vaapi=w={fw}:h={fh}:format=nv12"
        if (fw, fh) != (1920, 1080):
            filt += ",pad_vaapi=w=1920:h=1080:x=(ow-iw)/2:y=(oh-ih)/2"
        return ["-c", "h264_vaapi", "-d", os.environ.get("OMAROKU_RENDER_NODE") or "/dev/dri/renderD128", "-F", filt,
                "-p", "profile=high", "-p", "level=4.1", "-p", "async_depth=1",
                "-p", "rc_mode=VBR", "-p", "b=8M", "-p", "maxrate=12M"] + gop
    cpu_filter = ["-x", "yuv420p", "-F",
                  f"scale={fw}:{fh},pad=1920:1080:(ow-iw)/2:(oh-ih)/2"]
    if kind == "nvenc":
        return ["-c", "h264_nvenc", "-p", "preset=p1", "-p", "tune=ull", "-p", "zerolatency=1",
                "-p", "profile=high", "-p", "b=8M"] + gop + cpu_filter
    return ["-c", "libx264", "-p", "preset=superfast", "-p", "tune=zerolatency",
            "-p", "profile=high", "-p", "level=4.1"] + gop + cpu_filter


VIDEO_PID, AUDIO_PID = 0x1011, 0x1100
SESSION = "session"   # --output for an audio session (bin/session.py) instead of a screen


def read_offset_ms():
    """Audio sync for the TV being cast to (saved per TV name)."""
    tv = STATEPY.clean_name(os.environ.get("OMAROKU_TV_KEY", ""))
    return STATEPY.sync_of(STATEPY.prefs_or_empty(), tv)


def shift_ts(ts, pts_shift):
    """PTS/DTS of every PES start in an MPEG-TS buffer, moved per PID.

    pts_shift maps PID -> ticks (90 kHz). Delaying one stream relative to
    the other is how audio/video sync is corrected on the fly."""
    out = bytearray(ts)
    for i in range(0, len(out) - 187, 188):
        if out[i] != 0x47 or not out[i + 1] & 0x40:          # sync, PUSI
            continue
        pid = ((out[i + 1] & 0x1F) << 8) | out[i + 2]
        shift = pts_shift.get(pid)
        if not shift:
            continue
        j = i + 4
        if out[i + 3] & 0x20:                                # adaptation field
            j += 1 + out[j]
        if j + 14 > i + 188 or out[j:j + 3] != b"\x00\x00\x01":
            continue
        flags = out[j + 7] >> 6
        for k, present in ((j + 9, flags & 2), (j + 14, flags == 3)):
            if not present or k + 5 > i + 188:
                continue
            b = out[k:k + 5]
            v = (((b[0] >> 1) & 7) << 30) | (b[1] << 22) | ((b[2] >> 1) << 15) | (b[3] << 7) | (b[4] >> 1)
            v = (v + shift) & ((1 << 33) - 1)
            out[k] = (b[0] & 0xF1) | (((v >> 30) & 7) << 1)
            out[k + 1] = (v >> 22) & 0xFF
            out[k + 2] = (((v >> 15) & 0x7F) << 1) | 1
            out[k + 3] = (v >> 7) & 0xFF
            out[k + 4] = ((v & 0x7F) << 1) | 1
    return bytes(out)


class Streamer:
    """wf-recorder -> ffmpeg (PID remux) -> RTP/UDP to the TV."""

    def __init__(self, output, dest, rtp_sock):
        self.output = output
        self.dest = dest
        self.sock = rtp_sock
        self.procs = []
        self.seq = random.randint(0, 0xFFFF)
        self.ssrc = random.randint(0, 0xFFFFFFFF)
        self.t0 = time.monotonic()
        self.buf = b""
        self.queue = collections.deque()
        self.offset_ms = read_offset_ms()
        self.delayq = collections.deque()
        self.last_release = 0.0
        self.out = bytearray()
        self.offset_checked = time.monotonic()
        self.tokens = 0.0
        self.last = time.monotonic()

    def start(self):
        kind = os.environ.get("OMAROKU_ENCODER", "x264")
        audio = os.environ.get("OMAROKU_AUDIO", "")
        if self.output == SESSION:
            # Audio session: no screen; the still RATLABS SESSIONS card and the sound.
            rec = [sys.executable, "-I", os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "session.py")]
        elif self.output in kms_outputs():
            # Real screens: gpu-screen-recorder reads the display directly and
            # holds a steady 30 fps. wlr-screencopy (wf-recorder) manages only
            # ~6-10 fps on Hyprland 0.56, which is what made video choppy.
            rec = ["gpu-screen-recorder", "-w", self.output, "-s", "1920x1080",
                   "-f", "30", "-fm", "cfr", "-k", "h264",
                   "-encoder", "cpu" if kind == "x264" else "gpu",
                   "-bm", "cbr", "-q", "6000", "-keyint", "2", "-tune", "performance",
                   "-c", "mpegts", "-o", "/dev/stdout"]
            if audio:
                rec[1:1] = ["-a", audio, "-ac", "aac"]
        else:
            # Virtual outputs (extend) are invisible to KMS capture.
            rec = ["wf-recorder", "-y", "-o", self.output, "-D", "-r", "30"]
            if audio:
                rec += ["--audio-backend=pulse", f"-a{audio}", "-C", "aac"]
            rec += encoder_args(kind, output_size(self.output))
            rec += ["-m", "mpegts", "-f", "/dev/stdout"]
        # Remux only: WFD stream PIDs, no mux delay, no interleave wait, so a
        # frame leaves as soon as it is encoded.
        mux = [
            "ffmpeg", "-hide_banner", "-loglevel", "warning",
            "-fflags", "nobuffer", "-probesize", "65536", "-analyzeduration", "300000",
            "-i", "pipe:0", "-map", "0", "-c", "copy",
            "-streamid", "0:0x1011", "-streamid", "1:0x1100",
            "-mpegts_pmt_start_pid", "0x100", "-muxdelay", "0", "-muxpreload", "0",
            "-max_interleave_delta", "0", "-flush_packets", "1",
            "-f", "mpegts", "pipe:1",
        ]
        log(f"audio sync {self.offset_ms:+d} ms for {os.environ.get('OMAROKU_TV_KEY') or 'this TV'}")
        logf = open(LOG, "ab")
        log("capture: " + " ".join(rec))
        r = subprocess.Popen(rec, stdout=subprocess.PIPE, stderr=logf)
        m = subprocess.Popen(mux, stdin=r.stdout, stdout=subprocess.PIPE, stderr=logf)
        r.stdout.close()
        self.procs = [r, m]
        os.set_blocking(m.stdout.fileno(), False)
        return m.stdout

    # Keyframes arrive as a single 100-250 KB burst; sent at once they swamp
    # the Wi-Fi link and the TV drops packets. Send through a token bucket
    # instead, a few times the average bitrate, so bursts spread over ~100 ms.
    PACE_BPS = 24_000_000

    def pump(self, pipe):
        try:
            data = pipe.read(188 * 7 * 64)
        except BlockingIOError:
            return True
        if data is None:
            return True
        if not data:
            return False
        self.buf += data
        now = time.monotonic()
        if now - self.offset_checked > 1:                    # pick up panel changes
            self.offset_checked = now
            new = read_offset_ms()
            if new != self.offset_ms:
                log(f"audio sync offset {new:+d} ms")
                self.offset_ms = new
        n = len(self.buf) // 188 * 188
        ts, self.buf = self.buf[:n], self.buf[n:]
        # Sync: the Roku plays sound as it arrives and slaves the picture to
        # it, so moving timestamps alone does nothing useful. The lagging
        # side is really held back: its packets wait in a delay line (and
        # their PTS move by the same amount so the clocks agree).
        delayed = AUDIO_PID if self.offset_ms > 0 else VIDEO_PID if self.offset_ms < 0 else None
        if delayed is not None:
            ticks = abs(self.offset_ms) * 90
            ts = shift_ts(ts, {delayed: ticks})
            release = max(now + abs(self.offset_ms) / 1000, self.last_release)
            self.last_release = release
        if delayed is None:
            self.out += ts                                   # common case: no per-packet work
        else:
            passthru = bytearray()
            for i in range(0, len(ts), 188):
                pkt = ts[i:i + 188]
                if (((pkt[1] & 0x1F) << 8) | pkt[2]) == delayed:
                    self.delayq.append((release, pkt))
                else:
                    passthru += pkt
            self.out += passthru
        self.release_due(now)
        return True

    def release_due(self, now):
        while self.delayq and self.delayq[0][0] <= now:
            self.out += self.delayq.popleft()[1]
        while len(self.out) >= 1316:
            chunk = bytes(self.out[:1316])
            del self.out[:1316]
            ts = int((now - self.t0) * 90000) & 0xFFFFFFFF
            hdr = struct.pack(">BBHII", 0x80, 33, self.seq, ts, self.ssrc)
            self.seq = (self.seq + 1) & 0xFFFF
            self.queue.append(hdr + chunk)

    def backlog(self):
        return bool(self.queue or self.delayq)

    def flush(self):
        now = time.monotonic()
        self.release_due(now)
        self.tokens = min(self.PACE_BPS / 8 * 0.02,  # at most 20 ms of burst
                          self.tokens + (now - self.last) * self.PACE_BPS / 8)
        self.last = now
        while self.queue and self.tokens >= len(self.queue[0]):
            pkt = self.queue.popleft()
            self.tokens -= len(pkt)
            try:
                self.sock.sendto(pkt, self.dest)
            except OSError as e:
                log(f"rtp send failed: {e}")

    def stop(self):
        for p in reversed(self.procs):
            if p.poll() is None:
                p.send_signal(signal.SIGINT)
        for p in self.procs:
            try:
                p.wait(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill()
        self.procs = []


# ------------------------------------------------------------------- cast

def cast(ip, output, name):
    stopping = {"flag": False}

    def on_signal(*_):
        stopping["flag"] = True
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)

    write_state(state="connecting", target=ip, name=name, output=output,
                message="Asking the TV to connect")

    if not STATEPY.valid_tv_ip(ip):
        raise RuntimeError(f"Refusing to cast to {ip}: not a private IPv4 address")
    # Listen only on the address that reaches the TV, never on every
    # interface (VPN, docker, a second network).
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    probe.connect((ip, MICE_PORT))
    local_ip = probe.getsockname()[0]
    probe.close()

    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((local_ip, RTSP_PORT))
    server.listen(1)

    mice = socket.create_connection((ip, MICE_PORT), timeout=5)
    mice.sendall(mice_source_ready(socket.gethostname()))
    log(f"MICE SOURCE_READY sent to {ip}:{MICE_PORT}")

    # Only the TV we asked may take the session; anyone else on the network
    # who races to port 7236 is dropped.
    deadline = time.monotonic() + 30
    conn = None
    try:
        while conn is None:
            left = deadline - time.monotonic()
            if left <= 0:
                raise RuntimeError("The TV never connected back. Is screen mirroring allowed on it?")
            server.settimeout(left)
            try:
                c, peer = server.accept()
            except socket.timeout:
                continue
            if peer[0] != ip:
                log(f"refused connection from {peer[0]} (casting to {ip})")
                c.close()
                continue
            conn = c
    finally:
        server.close()
    log(f"TV connected from {peer[0]}:{peer[1]}")
    conn.settimeout(None)
    rtsp = Rtsp(conn)

    session = "%08X" % random.randint(0, 0xFFFFFFFF)
    rtp_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rtp_sock.bind((local_ip, 0))
    server_port = rtp_sock.getsockname()[1]
    rtp_port = None
    streamer = None
    ts_pipe = None
    pending = {}
    next_keepalive = None

    write_state(state="connecting", target=ip, name=name, output=output,
                message="Negotiating the stream")
    pending[rtsp.send_request("OPTIONS", "*", headers={"Require": "org.wfa.wfd1.0"})] = "M1"

    try:
        while not stopping["flag"]:
            fds = [rtsp] + ([ts_pipe] if ts_pipe else [])
            wait = 0.002 if streamer and streamer.backlog() else 0.5
            ready, _, _ = select.select(fds, [], [], wait)
            if streamer:
                streamer.flush()
            # The TV drops the session when its 30 s timeout passes without
            # hearing from us (seen on Roku), so keep it alive well inside it.
            if next_keepalive and time.monotonic() >= next_keepalive:
                pending[rtsp.send_request("GET_PARAMETER", "rtsp://localhost/wfd1.0",
                                          headers={"Session": session})] = "keepalive"
                next_keepalive = time.monotonic() + 20
            if ts_pipe and ts_pipe in ready:
                if not streamer.pump(ts_pipe):
                    raise RuntimeError("Screen capture stopped")
            if rtsp not in ready:
                continue
            for msg in rtsp.read_messages():
                if msg["type"] == "response":
                    cseq_raw = msg["headers"].get("cseq", "")
                    step = pending.pop(int(cseq_raw), None) if cseq_raw.isdigit() else None
                    if msg["code"] != 200:
                        raise RuntimeError(f"TV refused {step}: {msg['first']}")
                    if step == "M3":
                        p = parse_params(msg["body"])
                        ports = p.get("wfd_client_rtp_ports", "").split()
                        rtp_port = rtp_port_of(ports[1], 1028) if len(ports) > 1 else 1028
                        body = (f"wfd_video_formats: {VIDEO_FORMATS}\r\n"
                                f"wfd_audio_codecs: {AUDIO_CODECS}\r\n"
                                f"wfd_presentation_URL: rtsp://{local_ip}:{RTSP_PORT}/wfd1.0/streamid=0 none\r\n"
                                f"wfd_client_rtp_ports: RTP/AVP/UDP;unicast {rtp_port} {rtp_port + 1} mode=play\r\n")
                        pending[rtsp.send_request("SET_PARAMETER", "rtsp://localhost/wfd1.0", body)] = "M4"
                    elif step == "M4":
                        pending[rtsp.send_request("SET_PARAMETER", "rtsp://localhost/wfd1.0",
                                                  "wfd_trigger_method: SETUP\r\n")] = "M5"
                    continue

                method = msg["method"]
                cseq = msg["headers"].get("cseq", "0")
                cseq = cseq if cseq.isdigit() else "0"
                if method == "OPTIONS":
                    rtsp.send_response(cseq, {"Public": "org.wfa.wfd1.0, SETUP, TEARDOWN, PLAY, PAUSE, GET_PARAMETER, SET_PARAMETER"})
                    pending[rtsp.send_request(
                        "GET_PARAMETER", "rtsp://localhost/wfd1.0",
                        "wfd_video_formats\r\nwfd_audio_codecs\r\nwfd_client_rtp_ports\r\n")] = "M3"
                elif method == "SETUP":
                    transport = msg["headers"].get("transport", "")
                    for part in transport.split(";"):
                        if part.startswith("client_port="):
                            rtp_port = rtp_port_of(part.split("=", 1)[1].split("-")[0], rtp_port)
                    rtsp.send_response(cseq, {
                        "Session": f"{session};timeout=30",
                        "Transport": f"RTP/AVP/UDP;unicast;client_port={rtp_port}-{rtp_port + 1};server_port={server_port}-{server_port + 1}",
                    })
                elif method == "PLAY":
                    rtsp.send_response(cseq, {"Session": session, "Range": "npt=now-"})
                    if streamer is None:
                        streamer = Streamer(output, (ip, rtp_port), rtp_sock)
                        ts_pipe = streamer.start()
                        next_keepalive = time.monotonic() + 20
                        write_state(state="streaming", target=ip, name=name, output=output,
                                    message="Casting")
                elif method == "PAUSE":
                    rtsp.send_response(cseq, {"Session": session})
                elif method == "TEARDOWN":
                    rtsp.send_response(cseq, {"Session": session})
                    log("TV ended the session")
                    return
                else:  # GET_PARAMETER keep-alive, SET_PARAMETER idr request, ...
                    rtsp.send_response(cseq, {"Session": session} if streamer else None)
        # We are stopping: ask the TV to tear down politely.
        try:
            rtsp.send_request("SET_PARAMETER", "rtsp://localhost/wfd1.0",
                              "wfd_trigger_method: TEARDOWN\r\n", {"Session": session})
            time.sleep(0.3)
        except OSError:
            pass
    finally:
        if streamer:
            streamer.stop()
        for s in (conn, mice, rtp_sock):
            try:
                s.close()
            except OSError:
                pass


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("discover")
    c = sub.add_parser("cast")
    c.add_argument("--ip", required=True)
    c.add_argument("--output", default="eDP-1")
    c.add_argument("--name", default="")
    a = ap.parse_args()

    if a.cmd == "discover":
        print(json.dumps(discover()))
        return 0

    a.name = STATEPY.clean_name(a.name)
    if not (a.output == SESSION or (a.output.replace("-", "").replace("_", "").isalnum() and len(a.output) <= 32)):
        print("invalid output name", file=sys.stderr)
        return 2
    try:
        cast(a.ip, a.output, a.name or a.ip)
        write_state(state="idle", message="Stopped")
        return 0
    except Exception as e:  # report every failure to the bar
        log(f"error: {e}")
        write_state(state="error", target=a.ip, name=a.name, output=a.output, message=str(e))
        return 1


if __name__ == "__main__":
    sys.exit(main())
