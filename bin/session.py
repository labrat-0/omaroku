#!/usr/bin/env -S python3 -I
"""Audio session: sound to the TV under a still title card instead of the desktop.

Writes one MPEG-TS stream (H.264 + AAC) to stdout, for the Miracast backend to
send in place of a screen capture:

  picture   the card: OMAROKU_CARD if it names a readable PNG or JPEG, otherwise
            the built-in assets/session/session-card.png (the RatLabs lab with the
            dot-matrix rat, recorded once from stage.html by render.mjs), decoded
            once and repeated at 30 fps on the wall clock
  sound     the OmaRoku sink's monitor, same as a normal cast

Nothing is drawn on the laptop and nothing from the desktop is captured. A still
picture costs next to nothing to encode, so the sound always has room.

Env (set by bin/omaroku): OMAROKU_AUDIO (pulse source), OMAROKU_ENCODER (vaapi|nvenc|x264),
OMAROKU_RENDER_NODE, OMAROKU_CARD (optional image path).
"""

import os
import sys

HERE = os.path.dirname(os.path.realpath(__file__))
CARD = os.path.join(HERE, "..", "assets", "session", "session-card.png")
FPS = 30
CARD_MAX = 20 * 1024 * 1024


def card_path():
    """The user's card if it is a plain, readable PNG/JPEG file; else the built-in one."""
    custom = os.environ.get("OMAROKU_CARD", "")
    if custom.startswith("/") and custom.lower().endswith((".png", ".jpg", ".jpeg")) and "\n" not in custom:
        try:
            st = os.stat(custom)
            if os.path.isfile(custom) and 0 < st.st_size <= CARD_MAX and os.access(custom, os.R_OK):
                return custom
        except OSError:
            pass
    return CARD


def video_args(kind):
    """Encoder flags: 1080p30 H.264 High 4.1, no B-frames, a keyframe a second
    (what the TV was told it would get, and lets it lock on quickly)."""
    common = ["-g", str(FPS), "-bf", "0"]
    if kind == "vaapi":
        return (["-c:v", "h264_vaapi", "-profile:v", "high", "-level", "4.1", "-rc_mode", "VBR",
                 "-b:v", "3M", "-maxrate", "6M"] + common, ",format=nv12,hwupload")
    if kind == "nvenc":
        return (["-c:v", "h264_nvenc", "-preset", "p1", "-tune", "ull", "-zerolatency", "1",
                 "-profile:v", "high", "-b:v", "3M"] + common, ",format=yuv420p")
    return (["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency,stillimage", "-profile:v", "high",
             "-level", "4.1", "-b:v", "3M", "-maxrate", "6M", "-bufsize", "2M"] + common, ",format=yuv420p")


def main():
    source = os.environ.get("OMAROKU_AUDIO") or "omaroku.monitor"
    if not source.replace(".", "").replace("_", "").replace("-", "").isalnum():
        source = "omaroku.monitor"
    kind = os.environ.get("OMAROKU_ENCODER", "x264")
    if kind not in ("vaapi", "nvenc", "x264"):
        kind = "x264"
    venc, tail = video_args(kind)
    hw = []
    if kind == "vaapi":
        node = os.environ.get("OMAROKU_RENDER_NODE") or "/dev/dri/renderD128"
        hw = ["-init_hw_device", f"vaapi=va:{node}", "-filter_hw_device", "va"]
    # The card is one decoded frame, looped in the graph and paced to the wall
    # clock (realtime); the sound keeps its own sample clock. Neither can drift.
    graph = (f"[0:v]scale=1920:1080,loop=loop=-1:size=1:start=0,setpts=N/{FPS}/TB,realtime{tail}[v];"
             "[1:a]aresample=48000:async=1:first_pts=0,aformat=sample_rates=48000:channel_layouts=stereo,"
             "asetpts=N/SR/TB[a]")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin"] + hw + [
        "-i", card_path(),
        "-thread_queue_size", "1024", "-f", "pulse", "-i", source,
        "-filter_complex", graph, "-map", "[v]", "-map", "[a]",
        "-fps_mode", "cfr", "-r", str(FPS)] + venc + [
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
        "-f", "mpegts", "-muxdelay", "0", "-muxpreload", "0", "-flush_packets", "1", "pipe:1"]
    # exec: ffmpeg takes our PID, so the backend's stop signal reaches it directly.
    os.execvp(cmd[0], cmd)


if __name__ == "__main__":
    sys.exit(main())
