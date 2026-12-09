#!/usr/bin/env python3
"""Show the Spotify devices on the desk panel and move playback to one of them.

    spotify-devices.py push        read the devices Spotify can see now and push them to the panel ("sp-devices")
    spotify-devices.py move <n>    move playback to device number n, then push; n = 0 only refreshes the list

The panel's device tile (device-strip.html) shows the pushed list and, when a device is tapped, runs the
PhoneBox shortcut `sp-device` with that device's number, which runs `move <n>` here. A custom tile can hand
a shortcut only a number, so each device keeps the number it was first given
(~/.config/desk-panel/spotify-device-numbers.json).

It uses the sign-in of spotify-playlists-sync.py (same token file). `push` only reads. `move` makes the one
request in this folder that changes anything at Spotify (PUT /v1/me/player), and needs the
user-modify-playback-state permission: if the sign-in predates it, run `spotify-playlists-sync.py login-url`
and `finish` once more.

Spotify lists only devices that are awake: a phone whose app has been closed for a while, or a speaker in
standby, is missing until it is opened once.

Standard library only.
"""
import importlib.util
import json
import os
import sys
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("spotify_playlists_sync", os.path.join(HERE, "spotify-playlists-sync.py"))
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)

NUMBERS = os.path.join(sync.HOME, "spotify-device-numbers.json")   # device id -> its number on the panel
PUSH_KEY = "sp-devices"
TTL_SECONDS = 180            # the timer pushes every minute; three misses and the tile says it has no list
API = "https://api.spotify.com/v1/me/player"


def numbered(devices, numbers):
    """The list for the tile. Gives each new device the next free number; returns (rows, changed)."""
    changed = False
    rows = []
    for d in devices:
        if not d.get("id") or d.get("is_restricted"):
            continue                       # restricted devices cannot be given playback through the API
        if d["id"] not in numbers:
            numbers[d["id"]] = max(numbers.values(), default=0) + 1
            changed = True
        rows.append({"n": numbers[d["id"]], "name": d.get("name") or "Device", "type": d.get("type") or "",
                     "active": bool(d.get("is_active"))})
    rows.sort(key=lambda r: r["n"])
    return rows, changed


def push(note=None):
    devices = sync.spotify_get(API + "/devices", sync.access_token()).get("devices") or []
    numbers = sync.load(NUMBERS) or {}
    rows, changed = numbered(devices, numbers)
    if changed:
        sync.save(NUMBERS, numbers)
    body = {"devices": rows}
    if note:
        body["note"] = note
    sync.phonebox("POST", f"/api/push/{PUSH_KEY}?ttl={TTL_SECONDS}", body)
    return rows


def move(n):
    if n <= 0:
        return push()
    numbers = sync.load(NUMBERS) or {}
    device_id = next((i for i, k in numbers.items() if k == n), None)
    if device_id is None:
        return push("That device is not known any more.")
    req = urllib.request.Request(API, data=json.dumps({"device_ids": [device_id]}).encode(), method="PUT",
                                 headers={"authorization": f"Bearer {sync.access_token()}", "content-type": "application/json"})
    note = None
    try:
        with urllib.request.urlopen(req, timeout=sync.TIMEOUT) as res:
            res.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        note = {401: "Spotify sign-in needs renewing.", 403: "Spotify did not allow it (permission missing, or not Premium).",
                404: "That device is asleep. Open Spotify on it once."}.get(e.code, f"Spotify said no ({e.code}).")
        print(f"move {n}: {e.code} {detail[:200]}", file=sys.stderr)
    return push(note)


def main(argv):
    if len(argv) == 2 and argv[1] == "push":
        rows = push()
    elif len(argv) == 3 and argv[1] == "move":
        rows = move(int(float(argv[2])))
    else:
        sys.exit(__doc__)
    print(", ".join(("*" if r["active"] else "") + f"{r['n']}:{r['name']}" for r in rows) or "no devices")


if __name__ == "__main__":
    main(sys.argv)
