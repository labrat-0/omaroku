<div align="center">

<a href="https://ratlabs.tech"><img src="https://raw.githubusercontent.com/labrat-0/omaroku/main/.github/ratlabs-banner.svg?v=202611290858" alt="RatLabs · OmaRoku" width="100%"></a>

![python](https://img.shields.io/badge/python-own_sender-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b&logo=python&logoColor=7aa2f7)
![cast](https://img.shields.io/badge/cast-roku_%C2%B7_miracast-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b)
![license](https://img.shields.io/badge/license-MIT-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b)
[![ratlabs](https://img.shields.io/badge/ratlabs-lab-24283b?style=for-the-badge&labelColor=1a1b26&color=24283b)](https://ratlabs.tech)

</div>

# OmaRoku

Cast your Omarchy desktop to a Roku TV, or any TV that accepts Miracast from a
PC, straight from the bar. No extra app window and no screen picker.

<p align="center"><img src="preview.png" alt="The OmaRoku panel: cast mode, the TVs found on the network, sound and camera options" width="600"></p>

- **Mirror** the laptop screen, or **extend** onto the TV as a second display
  (workspace 9)
- **Sound** on the TV only, the laptop only, or both
- **TV volume and mute** from the panel (Roku, over the local network)
- **Audio sync** control with a built-in flash-and-beep test
- **Camera overlay**: your webcam pinned in a bottom corner, for casts or
  screen recordings, with or without a TV
- **RATLABS session**: send just your sound to the TV, under a full-screen
  RATLABS SESSIONS card (the ratlabs.tech dot-matrix rat and wordmark in the
  lab). Your desktop never leaves the laptop
- **Laptop screen off**: go TV-only while casting; the laptop panel goes dark
  and comes back on its own when you stop, or if the cast drops
- Notifications are silenced while casting and restored afterwards

> Work in progress. Plugins run as unsandboxed code on your machine;
> read the source before installing.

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
git clone <this repo> ~/repos/omaroku
ln -s ~/repos/omaroku ~/.config/omarchy/plugins/io.github.labrat-0.omaroku
omarchy-shell shell rescanPlugins
omarchy plugin enable io.github.labrat-0.omaroku
```

Then add the window and workspace rules to Hyprland:

```
cp ~/repos/omaroku/hypr/omaroku.lua ~/.config/hypr/omaroku.lua
echo 'require("hypr.omaroku")' >> ~/.config/hypr/hyprland.lua
```

If you use ufw, the first cast to each TV asks for your password once to
allow that TV's address (and only that address) to reach TCP 7236.

## Remove

```
~/repos/omaroku/bin/omaroku stop
omarchy plugin disable io.github.labrat-0.omaroku
rm ~/.config/omarchy/plugins/io.github.labrat-0.omaroku
rm ~/.config/hypr/omaroku.lua   # and delete the require line from hyprland.lua
rm -rf ~/.local/state/omaroku ~/.cache/omaroku.log
```

Firewall rules the plugin added carry the comment `omaroku miracast`
(`sudo ufw status numbered` to find and delete them).

## Use

Open **OmaRoku** in the bar, pick mirror, extend or RATLABS session, then pick a TV.

| Key | Action |
|---|---|
| `m` / `e` / `v` | Mirror / extend / RATLABS session mode |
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

Kept in `~/.local/state/omaroku/prefs.json`: `sound`, `camera`, `corner`,
per-TV `sync`, optional `encoder` (`auto`, `vaapi`, `nvenc`, `x264`) and
`camera_device` (default `/dev/video0`). The extended display mode is a
plugin setting in `shell.json` (`extendMode`, default `1920x1080@60`).

### Laptop screen off

This darkens the laptop panel through its backlight (`brightnessctl`) instead
of powering it off. Hyprland keeps drawing it, so mirror capture keeps getting
frames, and extend keeps working. Omarchy's own `omarchy brightness display
off` powers off every display, which would freeze the TV. The previous
brightness is restored when you toggle back, when casting stops, or by a small
watchdog if the cast process dies; the brightness keys work at any time.

### RATLABS session

A session casts sound, not the screen. The TV shows a still 1080p card,
`assets/session/session-card.png`, drawn the way the ratlabs.tech hero draws
itself: the lab room with the site's grade, vignette and scanlines, the
dot-matrix pixel rat, dot-matrix RATLABS and SESSIONS, and the site's tagline.
`bin/session.py` streams that card with your sound. A still costs almost nothing
to encode (about a third of one core with VA-API), so the sound always keeps
up.

Sound follows the **Sound** option as usual; *laptop only* is switched to *TV
only* for a session, since the point is the TV. Notifications are left alone,
because nothing from the desktop reaches the TV.

To change the card, edit `assets/session/stage.html` and capture it again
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

## Security

- Discovery and casting stay on the local network. Casting to a non-private
  address is refused.
- The sender listens only on the address that reaches the TV, only while a
  cast is connecting, and accepts the connection only from the chosen TV.
- With ufw, only the TV's own address is allowed to TCP 7236.
- Logs and settings are owner-only (`umask 077`).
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
  exactly the laptop screen.

## Layout

```
manifest.json         plugin manifest
Panel.qml             bar button and panel
OmaRokuIcon.qml       the drawn TV-and-stick mark (neon glow, live pulse)
SignalFlow.qml        laptop-to-TV dot-matrix particle flow in the panel
bin/omaroku           helper: process lifetime, audio, camera, firewall, prefs
bin/backends/*.py     transports (miracast.py: discovery + sender)
bin/controls/*.py     TV remotes (roku.py: ECP volume and power)
hypr/omaroku.lua      Hyprland window and workspace rules
assets/sync-test.mp4  flash and beep clip for audio sync
bin/session.py        RATLABS session stream: the still card and your sound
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
  `OMAROKU_TV_KEY` and `OMAROKU_RENDER_NODE` from the environment.

**Remotes** live in `bin/controls/<name>.py`:

- `probe <ip>` exits 0 when this TV speaks the protocol.
- `key <ip> <key>` presses `VolumeUp`, `VolumeDown`, `VolumeMute`, and so on.

The helper tries each remote's `probe` when a cast starts and shows the
volume row only when one answers.

## License

MIT, see [LICENSE](LICENSE).

---

<div align="center">

<a href="https://github.com/labrat-0"><img src="https://raw.githubusercontent.com/labrat-0/omaroku/main/.github/ratlabs-footer.svg?v=202611291812" alt="The impediment to action advances action. What stands in the way becomes the way. Marcus Aurelius" width="100%"></a>

<sub>Built by <a href="https://github.com/labrat-0">Mick Donahue</a> at <a href="https://ratlabs.tech">RatLabs</a> · <a href="https://mickdonahue.io">write-ups</a></sub>

</div>
