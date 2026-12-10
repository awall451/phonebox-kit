# CLAUDE.md

Guidance for Claude Code when working in this repository.

## What this is

Custom tiles and feeder scripts for the third-party app PhoneBox (https://github.com/ersinkoc/phonebox, MIT).
We do not modify PhoneBox or copy its code here. Public repository. Read `README.md` for what
each piece is and `docs/TILES.md` for how PhoneBox tiles work and what has gone wrong before.

No build, test or lint step. Scripts are standard-library Python (3.11+); tiles are plain HTML with old-style
JavaScript (`var`, no modules) because panels run old WebViews.

## Rules

- **Nothing personal goes in here.** No names, hostnames, addresses, coordinates, device ids or serials, no
  Spotify Client ID, no screenshots of a real panel. Settings come from the user's config and env files, which
  live outside this repository; no script may carry a personal default. Run `tools/check-private.py` before
  committing; screenshots are drawn with `tools/render.py` and made-up data.
- Tiles are sized in `vh` / `vw`, make no network calls, and hide any part whose data is missing.
- Render a tile with `tools/render.py` before it goes near a panel. Do not push test data to a live panel. The one exception is
  `tools/buddy-demo.py`, only when the user asks for a demo: it labels itself "demo" on the panel and ends by itself.
- Change PhoneBox settings only through the agent's API, and skip the write when nothing changed (`apply.py`
  does both). Never edit `~/.config/PhoneBox/config.json` under a running agent.
- A pushed value always has a ttl.
- Do not restart the PhoneBox agent to test something.
- `feeders/spotify-devices.py move` is the only request here that changes anything at Spotify. Keep it that way
  unless the user asks for more; do not move playback, change volume or start playlists to test.
- `third-party/claude-desktop-buddy-species.json` is generated. Change `parse_buddies.py` and regenerate from a
  fresh clone of the upstream sources in an empty directory, with `python3 -I`.
- The buddy tile's lines between `BUDDY-GEOMETRY-BEGIN` and `-END` mirror the firmware's `src/buddy.cpp`. After
  touching them, `parse_buddies.py` or the species file, run `tools/buddy-check.py`; it must end with OK.
- Keep `README.md` and `examples/` in step with any change to config fields, env names or unit files: they are
  the only documentation another user has.
