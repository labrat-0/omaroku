<div align="center">

<a href="https://ratlabs.tech"><img src="https://raw.githubusercontent.com/labrat-0/omaroku/main/.github/ratlabs-banner.svg?v=202611290858" alt="RatLabs · OmaRoku" width="100%"></a>

![python](https://img.shields.io/badge/python-own_sender-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b&logo=python&logoColor=7aa2f7)
![cast](https://img.shields.io/badge/cast-roku_%C2%B7_miracast-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b)
![license](https://img.shields.io/badge/license-MIT-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b)
[![ratlabs](https://img.shields.io/badge/ratlabs-lab-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b)](https://ratlabs.tech)

</div>

# OmaRoku

Your Roku TV's volume from the bar, an audio-only session that keeps your screen private, a
flash-and-beep test to line up sound and picture, and a borderless webcam corner, built on
casting your Omarchy desktop to a Roku or any TV that accepts Miracast from a PC. No extra app
window and no screen picker.

<p align="center"><img src="preview.png" alt="The OmaRoku panel: cast mode, the TVs found on the network, sound and camera options" width="600"></p>

- **Mirror** the laptop screen, or **extend** onto the TV as a second display
  (workspace 9 by default)
- **Sound** on the TV only, the laptop only, or both
- **TV volume and mute** from the panel (Roku, over the local network)
- **Audio sync** control with a built-in flash-and-beep test
- **Camera overlay**: your webcam pinned in a bottom corner, for casts or
  screen recordings, with or without a TV
- **Audio session**: send just your sound to the TV, under a full-screen
  title card (the built-in RatLabs card, or any image you choose). Your
  desktop never leaves the laptop
- **Laptop screen off**: go TV-only while casting; the laptop panel goes dark
  and comes back on its own when you stop, or if the cast drops
- Notifications are silenced while casting and restored afterwards

> Plugins run as unsandboxed code on your machine; read the source before
> installing. What OmaRoku runs and writes is listed under
> [What it runs and writes](#what-it-runs-and-writes).

## How it works

The plugin speaks Miracast over the home network (MS-MICE) directly:

1. It finds TVs advertising `_display._tcp` with Avahi.
2. It asks the TV to connect back (TCP 7250 out, then the TV connects to us on
   TCP 7236) and runs the Wi-Fi Display RTSP handshake as the source.
3. On play it captures the screen, encodes H.264 1080p30 with AAC audio,
   remuxes to the Wi-Fi Display stream layout and sends paced RTP over UDP.

Capture uses `gpu-screen-recorder` for real displays (smooth 30 fps) and
`wf-recorder` for the virtual extend display. The encoder is picked
automatically: VA-API (Intel, AMD), then NVENC (NVIDIA), then software x264.

## Requirements

```
omarchy pkg add gpu-screen-recorder wf-recorder ffmpeg avahi mpv python brightnessctl
```

Optional, for GPU encoding on Intel: `intel-media-driver`.

On the TV (Roku): **Settings → System → Screen mirroring** set to *Prompt*,
and **Settings → System → Advanced system settings → Control by mobile apps**
enabled for the volume buttons.

## Install

```
omarchy plugin add https://github.com/labrat-0/omaroku.git --enable
```

Nothing in your Hyprland config needs editing: the camera window's placement
rules are added to the running Hyprland when the camera opens, and a config
reload simply drops them until next time.

If you use ufw, the first cast to each TV asks for your password once to
allow that TV's address (and only that address) to reach TCP 7236.

## Remove

```
~/.config/omarchy/plugins/io.github.labrat-0.omaroku/bin/omaroku stop
omarchy plugin remove io.github.labrat-0.omaroku
rm -rf ~/.local/state/omaroku
```

The runtime folder (`$XDG_RUNTIME_DIR/omaroku`, cast state and the log) is
cleared by the system when you log out.

Firewall rules the plugin added carry the comment `omaroku miracast`
(`sudo ufw status numbered` to find and delete them).

## Use

Open **OmaRoku** in the bar, pick mirror, extend or audio session, then pick a TV.

| Key | Action |
|---|---|
| `m` / `e` / `v` | Mirror / extend / audio session mode |
| `a` | Cycle sound: TV only, laptop only, both |
| `c` | Camera on or off |
| `l` | Laptop screen off / on (while casting) |
| `+` / `-` | TV volume |
| `[` / `]` | Sound earlier / later (50 ms) |
| `s` | Stop casting |
| ↑ ↓ ← → Enter | Move between rows and inline buttons |

Everything is also available from the command line:

```
bin/omaroku status | discover | mirror <id> | extend <id> | session <id> | stop
bin/omaroku sound tv|laptop|both
bin/omaroku camera on|off|toggle      bin/omaroku corner br|bl
bin/omaroku sync <ms>|+<ms>|-<ms>     bin/omaroku synctest
bin/omaroku screen off|on|toggle      bin/omaroku remote VolumeUp|VolumeDown|VolumeMute
```

### Settings

Plugin settings, in the bar's settings or `shell.json`:

| Setting | Default | Meaning |
|---|---|---|
| `extendMode` | `1920x1080@60` | Mode of the virtual display in extend (`WIDTHxHEIGHT@HZ`) |
| `extendWorkspace` | `9` | Workspace the TV shows when extending |
| `sessionCard` | blank | Absolute path to a PNG or JPEG shown during an audio session |
| `refreshIntervalSec` | `5` | How often the panel refreshes while open or casting |

Panel choices are remembered in `~/.local/state/omaroku/prefs.json`: `sound`,
`camera`, `corner`, per-TV `sync`, and optionally `encoder` (`auto`, `vaapi`,
`nvenc`, `x264`) and `camera_device` (`/dev/videoN`, default `/dev/video0`).
Values outside those are ignored.

### Laptop screen off

This darkens the laptop panel through its backlight (`brightnessctl`) instead
of powering it off. Hyprland keeps drawing it, so mirror capture keeps getting
frames, and extend keeps working. Omarchy's own `omarchy brightness display
off` powers off every display, which would freeze the TV. The previous
brightness is restored when you toggle back, when casting stops, or by a small
watchdog if the cast process dies; the brightness keys work at any time.

### Audio session

A session casts sound, not the screen. The TV shows a still 1080p card: your
own image if `sessionCard` points at one, otherwise the built-in
`assets/session/session-card.png` (the RatLabs lab with the dot-matrix pixel
rat and wordmark). `bin/session.py` streams that card with your sound. A still costs almost nothing
to encode (about a third of one core with VA-API), so the sound always keeps
up.

Sound follows the **Sound** option as usual; *laptop only* is switched to *TV
only* for a session, since the point is the TV. Notifications are left alone,
because nothing from the desktop reaches the TV.

To redraw the built-in card, edit `assets/session/stage.html` and capture it again
(needs Chromium; a few seconds). It renders with a copy of the site's
`rat-dots.js` and the bundled Press Start 2P font:

```
node assets/session/render.mjs
```

### Audio sync

TVs add their own delay to the picture, and every model is different. Press
the sync test button (flash and beep once a second on the TV) and nudge
**Sound later** or **Sound earlier** until the beep lands on the flash. The
value is saved **per TV** (by the name it advertises) and applied whenever you
cast to that TV again. The sound path never carries pure digital silence, so the TV's amplifier
does not power down between sounds.

## What it runs and writes

- **Runs:** `avahi-browse` (discovery), `gpu-screen-recorder` or `wf-recorder`
  and `ffmpeg` (capture and remux), `mpv` (camera and sync test), `pactl`
  (the OmaRoku audio sink), `brightnessctl` (laptop screen off), `hyprctl`
  (the extend display, workspace move, camera window rules) and
  `omarchy-shell` (do-not-disturb). Values from the TV, the network or your
  settings are checked before they reach any of these.
- **Privilege:** only `pkexec ufw allow proto tcp from <tv-ip> to any port
  7236`, the first time you cast to a TV, and only if ufw is enabled. The
  address must be a private IPv4 address; anything else is refused before
  pkexec is reached.
- **Writes:** `~/.local/state/omaroku/prefs.json` (through `bin/state.py`,
  which opens every directory on the way with `O_NOFOLLOW`, checks ownership,
  caps the size, and replaces the file atomically through the verified
  directory), and the private runtime folder `$XDG_RUNTIME_DIR/omaroku`
  (created `0700`, verified as owned by you; there is no `/tmp` fallback).
- **Network:** Avahi discovery, Miracast to the chosen TV, and Roku's local
  control port (8060) for volume. Nothing goes beyond your network.
- **Does not** install packages, edit your configs, or start services.

## Security

- Discovery and casting stay on the local network. Casting to anything but a
  private IPv4 address is refused.
- Everything a TV sends is treated as untrusted: names are stripped to short
  printable text, ports and addresses are checked, RTSP messages are capped in
  size and headers, and Roku replies are size-limited.
- The sender listens only on the address that reaches the TV, only while a
  cast is connecting, and accepts the connection only from the chosen TV.
- With ufw, only the TV's own address is allowed to TCP 7236.
- Logs and settings are owner-only (`umask 077`, `0700` folders).
- **The stream is not encrypted.** Miracast's only protection is HDCP, which
  needs licensed keys. Anyone who can capture traffic on your Wi-Fi could
  record it. Use a network you trust.
- Roku volume control uses Roku's own unauthenticated local API (ECP).

## Known limits

- Roku accepts at most 1080p at 30 fps from a PC.
- Extend mode is choppy (about 8 fps) on Hyprland 0.56: every Wayland
  screen-copy path is capped there, and the virtual display cannot be captured
  directly. An HDMI dummy plug gives extend a real display to capture.
- Mirror mode shows the camera overlay on the laptop too, since the TV shows
  exactly the laptop screen. The overlay is a bare picture: no border, title bar,
  shadow or rounded corners.

## Layout

```
manifest.json         plugin manifest
Panel.qml             bar button and panel
OmaRokuIcon.qml       the drawn TV-and-stick mark (neon glow, live pulse)
SignalFlow.qml        laptop-to-TV dot-matrix particle flow in the panel
bin/omaroku           helper: process lifetime, audio, camera, firewall
bin/state.py          status for the panel, prefs, runtime folder, input checks
bin/backends/*.py     transports (miracast.py: discovery + sender)
bin/controls/*.py     TV remotes (roku.py: ECP volume and power)
assets/sync-test.mp4  flash and beep clip for audio sync
bin/session.py        audio session stream: the still card and your sound
tools/check_omaroku.py  tests for the parsers and input checks
assets/session/       the card (session-card.png) and what draws it:
                      stage.html, render.mjs, rat-dots.js, the lab still,
                      the pixel rat, Press Start 2P (OFL)
```

## Adding a TV type

Everything TV-specific sits behind two small interfaces, so a new kind of TV
is a new file, not a change to the panel or the helper.

**Transports** live in `bin/backends/<name>.py` (executable):

- `discover` prints a JSON list of `{"id": "<name>:<target>", "backend":
  "<name>", "name": "...", "ip": "..."}`. The panel lists every entry from
  every backend.
- `cast --ip <target> --output <hyprland-output> --name <tv name>` runs until
  stopped (SIGTERM), writing progress to `$XDG_RUNTIME_DIR/omaroku/state.json`
  (`state`: `connecting`, `streaming`, `error`, `idle`; `message`; `pid`). It
  reads `OMAROKU_ENCODER`, `OMAROKU_AUDIO` (the audio source to capture),
  `OMAROKU_TV_KEY`, `OMAROKU_RENDER_NODE` and `OMAROKU_CARD` from the
  environment. Treat everything the TV sends as untrusted, as `miracast.py` does.

**Remotes** live in `bin/controls/<name>.py`:

- `probe <ip>` exits 0 when this TV speaks the protocol.
- `key <ip> <key>` presses `VolumeUp`, `VolumeDown`, `VolumeMute`, and so on.

The helper tries each remote's `probe` when a cast starts and shows the
volume row only when one answers.

## Shader

The panel's dot backdrop is `shaders/aurora.frag`, compiled to `shaders/aurora.frag.qsb` with Qt's
`qsb` 6.12.1. How it is built, how to verify it (`tools/check-shader.sh`) and its origin and
license are in [`shaders/BUILD.md`](shaders/BUILD.md).

## License

MIT, see [LICENSE](LICENSE).

---

<div align="center">

<a href="https://github.com/labrat-0"><img src="https://raw.githubusercontent.com/labrat-0/omaroku/main/.github/ratlabs-footer.svg?v=202611291812" alt="The impediment to action advances action. What stands in the way becomes the way. Marcus Aurelius" width="100%"></a>

<sub>Built by <a href="https://github.com/labrat-0">Mick Donahue</a> at <a href="https://ratlabs.tech">RatLabs</a> · <a href="https://mickdonahue.io">write-ups</a></sub>

</div>
