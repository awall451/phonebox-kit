#!/usr/bin/env python3
"""Put pages, custom tiles and shortcuts on a PhoneBox panel from one config file.

    apply.py <panel.toml>             make the panel match the file
    apply.py <panel.toml> --dry-run   say what would change, write nothing

It talks only to the PhoneBox agent on this computer (GET, then PUT /api/settings) and touches only what
the file names: the listed pages' widgets, title and icon, the shortcuts the tiles need, and, if the file has
[[screen]] entries, which screen shows which pages. Every other page and setting is left as it is.

A settings write makes every panel redraw, so nothing is written when the panel already matches. PhoneBox
adds fields of its own to saved objects; only the fields this script sets are compared.

The config format is described in examples/panel.toml. Needs Python 3.11 or newer; standard library only.
"""
import json
import os
import re
import sys
import tomllib
import urllib.request

import own_buddy

KIT = os.path.dirname(os.path.abspath(__file__))
PHONEBOX_URL = os.environ.get("PHONEBOX_URL", "http://127.0.0.1:8765").rstrip("/")

# What a tile's buttons run on this computer. A custom tile can only start shortcuts, so using a tile adds the
# shortcuts it needs; they also show up on PhoneBox's Shortcuts page. Linux commands (playerctl, wpctl).
TILE_SHORTCUTS = {
    "player-tile.html": [
        {"id": "pb-play", "label": "Play / pause", "icon": "⏯️", "color": "#1db954", "cmd": "playerctl", "args": "-p spotify play-pause", "toggle": False},
        {"id": "pb-next", "label": "Next track", "icon": "⏭️", "color": "#1db954", "cmd": "playerctl", "args": "-p spotify next", "toggle": False},
        {"id": "pb-prev", "label": "Previous track", "icon": "⏮️", "color": "#1db954", "cmd": "playerctl", "args": "-p spotify previous", "toggle": False},
        {"id": "pb-mute", "label": "Mute", "icon": "🔇", "color": "#f59e0b", "cmd": "builtin:mute", "toggle": False},
        # the tile sends 0 to 1; wpctl takes that as the computer's volume, and spotify-volume-link.py copies it to Spotify
        {"id": "pb-vol", "label": "Volume", "icon": "🔊", "color": "#64748b", "cmd": "wpctl", "args": "set-volume @DEFAULT_AUDIO_SINK@",
         "toggle": False, "value": {"min": 0, "max": 1, "step": 0.01}},
        # the tile sends the place in the song, in whole seconds
        {"id": "pb-seek", "label": "Seek", "icon": "⏩", "color": "#64748b", "cmd": "playerctl", "args": "-p spotify position",
         "toggle": False, "value": {"min": 0, "max": 36000, "step": 1}},
    ],
    "device-strip.html": [
        # the tile sends the number of the Spotify device to move playback to (0 = just refresh the list)
        {"id": "sp-device", "label": "Spotify device", "icon": "🔈", "color": "#1db954", "cmd": "python3",
         "args": "-B " + os.path.join(KIT, "feeders", "spotify-devices.py") + " move", "toggle": False,
         "value": {"min": 0, "max": 99, "step": 1}},
    ],
}


def call(method, path, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(PHONEBOX_URL + path, data=data, method=method,
                                 headers={"content-type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=10) as res:
        return json.load(res)


def find_tile(name, dirs):
    for d in dirs:
        path = os.path.join(d, name)
        if os.path.isfile(path):
            return path
    sys.exit(f"tile {name} not found in: {', '.join(dirs)}")


TAP_PAGE = re.compile(r"/\*TAP_PAGE\*/'([^']*)'")


def tile_html(name, dirs, buddy, tap=None, on_screen=None):
    """The tile's HTML. A tile with a TAP_PAGE line opens that page on a tap: `tap` (the widget's own setting)
    replaces the page, "" turns the tap off; without it, on_screen(page) False also turns it off."""
    with open(find_tile(name, dirs), encoding="utf-8") as f:
        html = f.read()
    found = TAP_PAGE.search(html)
    if found:
        page = tap if tap is not None else found.group(1) if not on_screen or on_screen(found.group(1)) else ""
        html = html[:found.start()] + "/*TAP_PAGE*/" + json.dumps(page) + html[found.end():]
    if "/*BUDDY_DATA*/null" in html:
        html = html.replace("/*BUDDY_DATA*/null", buddy_data(buddy))
    return html


def buddy_data(buddy):
    """One animal's state functions, its colour and the pet's name, as JavaScript for buddy-tile.html."""
    species = buddy.get("species", "cat")
    with open(os.path.join(KIT, "third-party", "claude-desktop-buddy-species.json"), encoding="utf-8") as f:
        every = json.load(f)
    own = own_buddy.find(species, buddy.get("_dirs", []))     # an animal of the user's own wins over a built-in one
    pixel = pixel_animal(species) if not own else None
    if own:
        try: every[species] = own_buddy.compile_animal(own)
        except own_buddy.Bad as e: sys.exit(str(e))
    if pixel is None and species not in every:
        sys.exit(f"[buddy] species '{species}' is not a .toml file in your buddy_dirs and not one of: "
                 + ", ".join(sorted(list(every) + pixel_species())))
    animal = pixel or every[species]
    fields = ["name: " + json.dumps(buddy.get("name") or animal.get("name") or species.capitalize(), ensure_ascii=False),
              "color: " + json.dumps(animal["color"])]
    if buddy.get("inbox_key"):
        fields += ["inboxKey: " + json.dumps(buddy["inbox_key"]),
                   "inboxLabel: " + json.dumps(buddy.get("inbox_label") or "waiting", ensure_ascii=False)]
    if pixel:
        # a pixel animal: its sprite, what it says (unless speech = false) and the animation code shared with rocky-tile.html
        with open(os.path.join(KIT, "pixel", "pixel-core.js"), encoding="utf-8") as f:
            core = f.read().strip()
        fields += ['kind: "pixel"', "sprite: " + json.dumps(pixel["sprite"], separators=(",", ":"))]
        if buddy.get("speech", True) and pixel.get("say"):
            fields.append("say: " + json.dumps(pixel["say"], ensure_ascii=False))
        fields.append("core: " + core)
    else:
        # "js" is JavaScript source (an object of seven functions), so it goes in as code, not as a JSON string
        fields.append("states: " + every[species]["js"])
    return ("{" + ", ".join(fields) + "}").replace("</", "<\\/")


def pixel_species():
    d = os.path.join(KIT, "pixel")
    return sorted(f[:-5] for f in os.listdir(d) if f.endswith(".json")) if os.path.isdir(d) else []


def pixel_animal(species):
    """A pixel animal from the kit's pixel/ folder (tools/rocky-sprite.mjs writes rocky-pixel.json), or None."""
    if species not in pixel_species():
        return None
    with open(os.path.join(KIT, "pixel", species + ".json"), encoding="utf-8") as f:
        return json.load(f)


def widget(w, dirs, buddy, on_screen=None):
    """A widget as PhoneBox stores it. `tile = "x.html"` makes a Custom HTML widget from that file."""
    out = {"id": w["id"], "type": "html" if "tile" in w else w["type"], "x": w["x"], "y": w["y"], "w": w["w"], "h": w["h"]}
    if "tile" in w:
        out["options"] = {"html": tile_html(w["tile"], dirs, buddy, w.get("tap"), on_screen), "url": "", "transparent": w.get("transparent", True)}
    elif "options" in w:
        out["options"] = w["options"]
    return out


def covers(live, ours):
    """True when everything we set is already there. Extra fields in `live` (PhoneBox's own) do not count."""
    if isinstance(ours, dict):
        return isinstance(live, dict) and all(k in live and covers(live[k], v) for k, v in ours.items())
    if isinstance(ours, list):
        return isinstance(live, list) and len(live) == len(ours) and all(covers(a, b) for a, b in zip(live, ours))
    return live == ours


def differences(live, ours, where):
    """Human-readable list of what differs, down to the field."""
    if covers(live, ours):
        return []
    if isinstance(ours, dict) and isinstance(live, dict):
        out = []
        for k, v in ours.items():
            out += differences(live.get(k), v, f"{where}.{k}") if k in live else [f"{where}.{k}: missing"]
        return out
    if isinstance(ours, list) and isinstance(live, list) and len(live) == len(ours):
        out = []
        for a, b in zip(live, ours):
            name = b.get("id", "?") if isinstance(b, dict) else "?"
            out += differences(a, b, f"{where}[{name}]")
        return out
    if isinstance(ours, str) and isinstance(live, str) and len(ours) > 200:
        a, b = live.splitlines(), ours.splitlines()
        changed = sum(1 for x in set(a) ^ set(b))
        return [f"{where}: text differs ({len(live)} -> {len(ours)} characters, about {changed} lines)"]
    if isinstance(ours, list) and isinstance(live, list):
        return [f"{where}: {len(live)} entries -> {len(ours)}"]
    return [f"{where}: {json.dumps(live, ensure_ascii=False)[:80]} -> {json.dumps(ours, ensure_ascii=False)[:80]}"]


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    dry = "--dry-run" in argv
    if len(args) != 1 or set(argv[1:]) - set(args) - {"--dry-run"}:
        sys.exit(__doc__)
    path = os.path.abspath(args[0])
    with open(path, "rb") as f:
        conf = tomllib.load(f)
    base = os.path.dirname(path)
    dirs = [os.path.join(base, d) for d in conf.get("tile_dirs", [])] + [os.path.join(KIT, "tiles")]
    buddy = dict(conf.get("buddy", {}), _dirs=[os.path.join(base, d) for d in conf.get("buddy_dirs", [])])

    cfg = call("GET", "/api/settings")
    before = json.loads(json.dumps(cfg))
    changes = []

    wanted_shortcuts = []
    for p in conf.get("page", []):
        found = next((x for x in cfg["pages"] if x["id"] == p["id"]), None)
        if found is None:
            found = {"id": p["id"], "title": p.get("title", p["id"]), "icon": p.get("icon", ""), "enabled": True, "widgets": []}
            cfg["pages"].insert(min(p.get("position", len(cfg["pages"])), len(cfg["pages"])), found)
            changes.append(f"page {p['id']}: new")
        for key in ("title", "icon"):
            if key in p:
                found[key] = p[key]
        if "before" in p:   # screens list their pages in this global order
            cfg["pages"].remove(found)
            cfg["pages"].insert(next(i for i, x in enumerate(cfg["pages"]) if x["id"] == p["before"]), found)
        # a tile's tap may open another page: only where every screen that shows this page also shows that one
        # (no screens set up = every screen shows every page)
        screens = [s["pages"] for s in conf["screen"]] if "screen" in conf else [ph.get("pages", []) for ph in cfg.get("phones", [])]
        on_screen = lambda target, here=p["id"]: all(target in pages for pages in screens if here in pages)
        widgets = [widget(w, dirs, buddy, on_screen) for w in p.get("widget", [])]
        old = next((x for x in before["pages"] if x["id"] == p["id"]), {})
        changes += differences({k: old.get(k) for k in ("title", "icon") if k in p}, {k: p[k] for k in ("title", "icon") if k in p}, f"page {p['id']}")
        changes += differences(old.get("widgets", []), widgets, f"page {p['id']}.widgets")
        found["widgets"] = widgets
        for w in p.get("widget", []):
            wanted_shortcuts += TILE_SHORTCUTS.get(w.get("tile"), [])
    if [x["id"] for x in before["pages"]] != [x["id"] for x in cfg["pages"]]:
        changes.append("page order: " + " ".join(x["id"] for x in before["pages"]) + " -> " + " ".join(x["id"] for x in cfg["pages"]))

    shortcuts = cfg.setdefault("shortcuts", [])
    for s in wanted_shortcuts + conf.get("shortcut", []):
        old = next((o for o in shortcuts if o.get("id") == s["id"]), None)
        changes += differences(old or {}, s, f"shortcut {s['id']}")
        if old is None:
            shortcuts.append(dict(s))
        else:
            old.update(s)

    if "screen" in conf:
        phones = [{"id": s["id"], "name": s["name"], "pages": s["pages"], "homePage": s.get("home", s["pages"][0])} for s in conf["screen"]]
        changes += differences(cfg.get("phones", []), phones, "screens")
        cfg["phones"] = phones

    if not changes:
        print("panel already matches; nothing written")
        return 0
    print("\n".join(changes))
    if dry:
        print(f"dry run: {len(changes)} difference(s), nothing written")
        return 0
    call("PUT", "/api/settings", cfg)
    print(f"applied {len(changes)} change(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
