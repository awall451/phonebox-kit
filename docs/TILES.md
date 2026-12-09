# Writing custom tiles for PhoneBox

What we worked out while building the tiles here, by using PhoneBox, reading its settings page and the files
beside its agent. It held for versions 0.10.13 to 0.10.18. PhoneBox's own source and documentation are at
https://github.com/ersinkoc/phonebox and are the authority where they say otherwise.

## What a custom tile is

A "Custom HTML" widget holds one HTML document, stored inside PhoneBox's settings. On the panel it runs in a
sandboxed iframe:

- No network calls of its own, and no web fonts. Use the fonts on the device (`Roboto`, `monospace`).
- The iframe is the tile's own viewport, so size everything in `vh` / `vw` and the tile scales with its cell.
  Do not use pixel sizes.
- It may start with no height for a moment; anything measured at load must be measured again later
  (the buddy re-fits its canvas whenever the height changes).

## Getting data in

```js
phonebox.on('work',  fn)   // { sessions: [{ id, name, status, waitingFor, since, ... }] }  AI coding sessions
phonebox.on('state', fn)   // { media: {...}, audio: {...}, pc: {...}, ... }                 the computer
phonebox.on('push',  fn)   // { <key>: { data: <whatever was pushed> }, ... }               your own values
phonebox.on('weather', fn) // PhoneBox's weather
phonebox.on('quotas', fn)  // AI usage quotas
```

Handlers are called again whenever the data changes, and PhoneBox re-sends freely, so a handler must be cheap
and must not restart animations.

Your own values go in with a push from any script on the computer:

```bash
curl -X POST 'http://127.0.0.1:8765/api/push/my-key?ttl=300' -H 'content-type: application/json' -d '{"total": 2}'
```

- **Always set a ttl.** A value without one stays forever; with one, a dead feeder shows as missing data
  instead of stale data. Write tiles so a missing value hides that part.
- Pushed values live in the agent's memory. They are gone when the agent restarts, until the feeder runs again.

## Getting actions out

```js
phonebox.goto('music')            // switch page
phonebox.run('shortcut-id')       // run a PhoneBox shortcut
phonebox.run('shortcut-id', 0.4)  // ... with a number, if the shortcut declares a value range
```

- `run` works only for ids in the settings' `shortcuts` list. It does not reach deck actions (playlist buttons).
- A tile can hand a shortcut **one number**, nothing else. The number is appended to the shortcut's arguments.
  To pick among named things (Spotify devices), keep a numbered list on the computer and send the number;
  `feeders/spotify-devices.py` does this.
- So a tile button is: a shortcut that runs a command, the command doing the work and pushing the new state
  back. `apply.py` adds the shortcuts our tiles need (`TILE_SHORTCUTS`).

## Changing the panel

- Go through the agent's API: `GET` then `PUT http://127.0.0.1:8765/api/settings`. Do not edit
  `~/.config/PhoneBox/config.json` while the agent runs. Back the file up first.
- **Every settings write makes every panel redraw.** Anything on a timer must skip the write when nothing
  changed. PhoneBox adds fields of its own to saved objects, so compare only the fields you set (`covers()` in
  `apply.py`).
- `POST /api/goto/<page-id>` switches the page. The panel shows a countdown of about ten seconds first and
  holds the switch while someone is touching the screen.
- `widgets.json` and `templates.json` beside the agent binary list every built-in widget type and its options.
- Playlist button shape: `{id, label, kind: "playlist", target: "spotify:playlist:...", enabled: true}`.
- PhoneBox's own tiles cannot be rearranged inside or given extra controls. When one does not fit, replace it
  with a tile of your own (the music bar) or give the new control its own tile beside it (the device picker).

## Trying a tile without the panel

```bash
python3 tools/render.py tiles/device-strip.html out.png --feed examples/feed/devices.json --size 978x196
```

draws the tile in headless Chrome with a stand-in `phonebox` and your made-up data. The size is the tile's
size in panel pixels: screen width / 12 x columns, screen height / 6 x rows, less the gaps. Do this before
putting a tile on the panel, and never push fake data to a live panel to see how something looks: it lands on
the real screen, and a fake weather warning is still a weather warning to whoever walks past.

Then look at the real device. Fonts, the WebView's age (an old tablet may be frozen on an old Chrome) and
touch behaviour differ from the desktop.

## Things that bit us

- **Timers drift in a WebView.** Do not count ticks with `setInterval`; read the clock and derive the tick.
- **Touch sliders** need press, hold, then move; fire the shortcut on release or throttled, not on every pixel.
- **Old WebViews** lack newer JavaScript. The tiles here stay with `var` and plain functions.
- **adb over a USB hub** is fragile: a hub's USB-C socket is often power only, and the phone then charges but
  never connects. With two devices attached every `adb` command needs `-s <serial>`.
- **The agent exits after updating itself.** Run it as a service that restarts (see the README).
