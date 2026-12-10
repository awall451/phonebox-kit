# phonebox-kit

Custom tiles and helper scripts for [PhoneBox](https://github.com/ersinkoc/phonebox), the open-source app that
turns an old phone or tablet into a desk panel driven by an agent on your computer. A separate project, not
affiliated with PhoneBox. Nothing of PhoneBox is in this repository, and PhoneBox itself is not modified: everything here goes through the agent's local API and
its "Custom HTML" widget.

![A phone as a desk panel: clock and weather from PhoneBox, the desk buddy and the music bar from this kit](docs/img/panel-home.png)

Built and used on Linux. The tiles work anywhere PhoneBox does; the scripts and shortcuts use `playerctl`,
`wpctl`, `pactl` and systemd user units.

| | |
|---|---|
| ![buddy](docs/img/buddy.png) | **Desk buddy.** An ASCII animal whose mood follows your Claude Code sessions: busy, needs you, done, asleep. 18 animals from Anthropic's claude-desktop-buddy, animated the way the original firmware does it. |
| ![rocky](docs/img/rocky.png) | **Rocky.** A second desk buddy, in pixel art: a small alien made of stone blocks who works, asks, fist-bumps and sleeps with your sessions, and speaks in notes. A tile of his own, or the buddy's animal (`species = "rocky-pixel"`). |
| ![player](docs/img/player.png) | **Music bar.** Cover, song, transport, mute, volume and a seek bar in one two-row tile. |
| ![devices](docs/img/device-strip.png) | **Spotify device picker.** One button per device; tap to move playback there. |

## What is here

| Path | What it is | Needs |
|---|---|---|
| `tiles/buddy-tile.html` | The desk buddy. Mood from PhoneBox's own session feed; name, level, fed / mood / energy bars, three latest sessions | nothing; level and fed bar need `buddy-push.py` |
| `tiles/rocky-tile.html` | Rocky, a pixel-art desk buddy. Mood from PhoneBox's own session feed, like the buddy; shows the names of the sessions behind the mood | nothing |
| `tiles/player-tile.html` | Music bar for the Spotify app on the computer | `playerctl`, `wpctl` |
| `tiles/device-strip.html` | Spotify device picker | `spotify-devices.py` and its timer |
| `tiles/ziggurat-tile.html` | A full page for [Ziggurat](https://github.com/awall451/ziggurat), which runs teams of coding agents: one row per team (state, cycles today, spend, what waits on you); tap a row for that team's latest agent tree | `ziggurat-push.py` |
| `tiles/netwatch-tile.html` | Network quality in a small tile: is it slow now, and where (wifi, ISP, beyond); six minutes of latency and lost pings; wifi signal; traffic. Tap for the recent bad spells | `netwatch-push.py` |
| `tiles/alert-strip.html` | One-line weather alert pill: amber for a watch, red for a warning | `nws-alerts-push.py` |
| `feeders/spotify-playlists-sync.py` | Signs in to Spotify (read-only by itself) and writes one PhoneBox playlist button per playlist, most recently played first | your own Spotify developer app |
| `feeders/spotify-devices.py` | Lists the Spotify devices that are awake; moves playback to one. Shares the sign-in above | Spotify Premium |
| `feeders/spotify-volume-link.py` | Copies the computer's volume to Spotify, so the panel's slider sets the volume of whatever device is playing | `pactl`, `playerctl` |
| `feeders/netwatch-push.py` | Pings the router, the first hop past it and a far address once a second each, reads the wifi link from `iw` and the traffic from `/proc`, and logs each bad spell. No speed test: next to no bandwidth | Linux, `ping`; `iw` for the wifi part |
| `feeders/nws-alerts-push.py` | Active US National Weather Service alerts for one point | a US location |
| `feeders/ziggurat-push.py` | Reads team status and each team's latest agent tree from your Ziggurat console and pushes them. Only reads. Its count of things waiting on you can also be the buddy's inbox (`inbox_key = "zig"`) | a [Ziggurat](https://github.com/awall451/ziggurat) console and its token |
| `feeders/buddy-push.py` | The buddy's level and fed bar, from your token use | [claude-token-tracking-dashboard](https://github.com/awall451/claude-token-tracking-dashboard) running locally. Optional: without it the buddy just has no level and no fed bar |
| `apply.py` | Puts pages, tiles and shortcuts on the panel from one config file. Has `--dry-run` | Python 3.11+ |
| `systemd/` | User-unit templates for the feeders and for the PhoneBox agent itself, and `install-units.py` | systemd |
| `tools/render.py` | Draws a tile off the panel with made-up data and saves a PNG | Chrome or Chromium |
| `tools/check-private.py` | Push guard: refuses to publish if a tracked file contains a string from your private list | |
| `own_buddy.py`, `examples/buddies/` | Animals of your own for the buddy, from a `.toml` file of poses | |
| `tools/rocky-sprite.mjs`, `tools/rocky-sprite.template.html` | Draw Rocky's frames as pixel maps and build `tiles/rocky-tile.html` and `pixel/rocky-pixel.json`. Only needed to change the drawing; what they build is in the repository | `node` |
| `pixel/` | Pixel animals for the buddy: `pixel-core.js` is Rocky's animation (shared by both tiles), `rocky-pixel.json` his frames and lines | |
| `tools/buddy-demo.py` | Plays the buddy's moods on the panel, one after another, for a look at the animations. The line under the animal says "demo" meanwhile | |
| `tools/buddy-check.py` | Proves the buddy tile draws what the claude-desktop-buddy firmware draws, and makes side-by-side pictures | `git`, `g++`, `node` |
| `third-party/` | The animals: `parse_buddies.py` translates claude-desktop-buddy's C++ state functions to JavaScript | |
| `docs/TILES.md` | How custom tiles work, and what we learned the hard way | |

Everything is standard-library Python and plain HTML; there is nothing to install or build.

## Setting up

Keep your own settings **outside** this repository (your layout, device ids and location are yours; and you
can then pull updates here without conflicts).

1. **Config.** Copy `examples/panel.toml` and `examples/panel.env` somewhere of your own and edit them. The
   comments in both explain every field.
2. **Look before you write.**
   ```bash
   python3 apply.py ~/my-panel/panel.toml --dry-run
   ```
   lists exactly what would change on the panel. Back up `~/.config/PhoneBox/config.json`, then run it without
   `--dry-run`. It touches only the pages your file names and the shortcuts our tiles need.
3. **Feeders.** `python3 systemd/install-units.py --env ~/my-panel/panel.env --dry-run`, then without
   `--dry-run`; it writes the unit files and reloads systemd, nothing more. Enable only what you use:
   ```bash
   systemctl --user enable --now phonebox-agent.service      # the agent itself; see the note below
   systemctl --user enable --now phonebox-spdevices.timer phonebox-playlists.timer spotify-volume-link.service
   systemctl --user enable --now phonebox-nws.timer
   systemctl --user enable --now phonebox-buddy.timer        # only with the token tracker
   systemctl --user enable --now phonebox-ziggurat.timer     # only with a Ziggurat console
   systemctl --user enable --now phonebox-netwatch.service   # network quality; runs all the time
   loginctl enable-linger "$USER"                            # keep them running when you are logged out
   ```
4. **Spotify** (only for the playlist buttons and the device picker). Create an app at
   developer.spotify.com, add the redirect address `http://127.0.0.1:8888/callback`, and put its Client ID in
   PhoneBox (Settings > Spotify connection). Then:
   ```bash
   python3 feeders/spotify-playlists-sync.py login-url     # open the link in any browser, agree
   python3 feeders/spotify-playlists-sync.py finish '<the 127.0.0.1:8888/callback?... address the browser landed on>'
   ```
   The page at that address does not load; that is expected, only the address is needed. No client secret is
   used. Tokens are kept in `~/.config/desk-panel/`, readable only by you.

### Why run the agent as a service

The PhoneBox agent updates itself and then exits, expecting to be started again. Started by hand it stays down
and every screen says "PC not connected" although USB is fine. `systemd/phonebox-agent.service` restarts it and
asks the feeders to push again, because pushed values live in the agent's memory.

## The buddy

- **Mood** comes from PhoneBox's session feed: a session asking for approval or input is "Needs you"; working is
  "Busy"; a session that was working and went idle is "Done" for 20 seconds; an error is "Uh oh"; 00:30 to
  07:30 with nothing going on is "Asleep"; otherwise "All quiet".
- **Level** is one per million output tokens ever written; **fed** is the last 24 hours against your normal day.
  Both from `buddy-push.py`.
- **Mood bar** is 10, minus 3 per session asking or in error, minus your inbox count if you push one.
  **Energy** is a clock: full at 07:30, down to 2 by 00:30.
- **Inbox** (optional): push `{"total": N}` under a key of your choice and name it in the config; the buddy then
  says "N <label>" and shows "All clear" at zero. With Ziggurat, `ziggurat-push.py` already pushes one as `zig`.
- The animal is the firmware's own: its seven state functions per animal (pose sequences, hops, shakes,
  particles), translated to JavaScript with the art unchanged, five ticks a second. The tile places every
  character where the device's home screen places it (the firmware's 2x mode: each sprite row is trimmed of its
  padding and centred on its own, particles spread twice as far). Three things differ on purpose:
  - the letters are the panel's smooth monospace font, not the device's 5x7 dot font;
  - there is no 135-pixel left or right screen edge (the top edge is kept). On the device, at 2x, a character past the right edge jumps to the left
    end of the next line and one past the left edge is cut; here it is drawn where the firmware asked;
  - the background is the tile's, not black.

  Oddities in the art itself (a row a character short, a third eye on the cactus) are upstream's and are kept.

### An animal of your own

Besides the 18 built-in animals the buddy can show one you draw yourself: a `.toml` file with your poses as
rows of text, the order they play in for each mood, and particles (ready-made `zzz`, `dots`, `alert`,
`confetti`, `hearts`, `stars`, or your own). `examples/buddies/frog.toml` is a complete, commented example.

1. Copy it to a folder of your own, next to your panel config, and edit.
2. Look at it:
   ```bash
   python3 tools/buddy-check.py preview out.png ~/my-panel/buddies/frog.toml
   ```
3. In your config: `buddy_dirs = ["buddies"]` and `[buddy] species = "frog"`; then `apply.py` as usual.

By default your rows are placed on one character grid, exactly as typed (`align = "grid"`); `align = "centre"`
places them the way the device does. These animals are yours: `tools/buddy-check.py` has no firmware to compare
them with, so the preview picture is the check.

### Rocky, the pixel buddy

`tiles/rocky-tile.html` is a separate tile, not one of the buddy's animals: a small canvas sprite in place of
characters. Use it like any other tile (`tile = "rocky-tile.html"`); it needs no feeder and takes no `[buddy]`
settings. Moods are the buddy's, from the same session feed, with one more: three or more working sessions
make him work faster. "Done" is for a session that went from working to idle, as with the buddy; a session
closed mid-work does not count.

A tap on him opens the `work` page. Pages are set per screen, so `apply.py` turns the tap off when a screen
that shows Rocky's page does not also show `work`. To choose yourself, give the widget `tap = "ai"` (any page
id) or `tap = ""` (a tap does nothing).

He can also be the buddy's animal, with the buddy's name, level, bars and session list beside him:

```toml
[buddy]
species = "rocky-pixel"      # the pixel/rocky-pixel.json animal; name defaults to "Rocky"
speech = true                # his lines under him ("Rocky work.", "Question? Rocky need you."); false: the buddy's own labels
```

The buddy tile then decides the mood as it always does (its "Done", its night hours, `buddy-demo.py`) and
hands it to his animation: idle and "All clear" are quiet, busy is busy (faster with three or more working),
needs you is asking, an error is his red one, done is the fist bump, asleep is asleep. He is scaled by a whole
number of screen pixels to about 60% of the tile's height. Nothing else in the buddy changes.

It is made to be cheap, because every frame a tile draws makes the panel's browser draw too, which matters on
a small computer or an old phone: the canvas is 73 by 58 pixels and scaled up with CSS by a whole number,
each frame is painted once and kept, and the canvas is redrawn only when the picture changes. That is about
one frame a second when all is quiet, two when working, a short faster burst for "needs you", an error or
"done", and one frame every two and a half seconds asleep. Nothing is drawn while the page is hidden.

To change the drawing (shapes, poses, colours) edit `tools/rocky-sprite.mjs`, the animation and its timing in
`pixel/pixel-core.js`, or his tile's page in `tools/rocky-sprite.template.html`, then build and look at it off
the panel (the build rewrites both `tiles/rocky-tile.html` and `pixel/rocky-pixel.json`):

```bash
node tools/rocky-sprite.mjs            # or: node tools/rocky-sprite.mjs dusk   (grey-brown stone)
python3 tools/render.py tiles/rocky-tile.html out.png --feed my-feed.json --size 500x200
```

where `my-feed.json` holds made-up sessions, for example
`{"work": {"sessions": [{"name": "alpha", "status": "busy"}]}}`.

### Checking the buddy against the firmware

```bash
python3 tools/buddy-check.py
```

downloads claude-desktop-buddy at the pinned commit (`a280c64`) and the display library's 5x7 font, compiles the
firmware's `src/buddy.cpp` and `src/buddies/*.cpp` unmodified against stand-in display headers
(`tools/buddy-ref/stubs`, our re-implementation of the few display calls they use), and compares every
character drawn (position, colour, size) with what the tile's positioning code draws: all 18 animals, 7 states,
1200 ticks, in both of the firmware's modes. It also checks that the species file is what the translator makes
from that upstream. Needs `git`, `g++` and `node`; nothing downloaded is copied into this repository. It
compiles and runs the firmware's C++ on your computer.

```bash
python3 tools/buddy-check.py sheet out.png capybara idle:1 attention:9 celebrate:3
```

draws the device's own pixels beside the tile's canvas for the frames you name (also needs Chrome).

To regenerate the animals from upstream, clone anthropics/claude-desktop-buddy into an empty folder, run
`python3 -I third-party/parse_buddies.py <clone>/src/buddies third-party/claude-desktop-buddy-species.json`,
then run the check. To follow a newer upstream, change the pinned commit at the top of `tools/buddy-check.py`.

## Network quality

`netwatch-push.py` answers "is the network slow right now, and where" without a speed test. Once a second it
pings three places: the router, the first hop past it that answers pings (usually your ISP), and a far address.
The far address is the whole path, so it decides whether things are well; the nearest place that is also
unwell in the same way (lost pings, or else slow ones) is named as where the trouble starts. Router unwell =
wifi or the home network; only the ISP hop and beyond = the ISP. A nearer router that answers slowly or drops
pings while the far address is fine is not counted, and its drops are not drawn: busy routers, ISP ones most
of all, answer pings to themselves last, and the traffic through them is fine.

On wifi it also shows the signal (green above -67 dBm, amber to -75, red below), the band, the link rate and
how many frames had to be sent again. Each bad spell is logged as one JSON line (start, end, where, worst loss
and latency) to `~/.local/state/phonebox-netwatch.jsonl`, so you can look back at when drops happened.

To see the difference between wifi and a cable, run it on a computer on wifi; one on a cable, next to it, is the
comparison. `--dry-run` watches for 20 seconds and prints what it would push.

## Good to know

- The agent's API on `127.0.0.1:8765` has no login and can run commands on your computer. Do not expose it
  beyond localhost.
- `spotify-devices.py move` is the only thing here that changes anything at Spotify (it moves playback).
  Everything else only reads.
- Spotify lists only devices that are awake. A phone whose app was closed for a while is missing until you
  open it once.
- The weather tile is a glance aid, not a warning system.
- Used with PhoneBox 0.10.13 to 0.10.18. PhoneBox updates itself, sometimes several times a day, and a new
  version can change what these tiles lean on. Consider turning automatic updates off in the agent's settings
  and updating on purpose, then looking at the panel.

## Licence

MIT, see `LICENSE`. The animals are from Anthropic's claude-desktop-buddy (MIT), see
`third-party/claude-desktop-buddy.LICENSE`.
