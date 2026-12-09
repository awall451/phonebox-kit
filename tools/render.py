#!/usr/bin/env python3
"""Draw a custom tile off the panel, with made-up data, and save a PNG. Nothing is sent to PhoneBox.

    render.py <tile.html> <out.png> [--feed feed.json] [--size 1385x877] [--config panel.toml] [--clock HH:MM]

The tile gets a stand-in `window.phonebox` whose on('push' | 'work' | 'state' | 'weather' | 'quotas') handlers are
called with the matching part of feed.json, for example {"push": {"buddy": {"data": {"level": 3}}}}; a list
under a key is delivered one entry after another.
--config is only needed for buddy-tile.html (which animal, name, inbox). --clock sets the time the tile sees.
Use this before putting a tile on the panel, and never push test data to a live panel to see how it looks.

Needs Chrome or Chromium on the PATH. Standard library only.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import apply  # noqa: E402  (the kit's apply.py, for the buddy data)

STUB = """<!doctype html><meta charset=utf-8><body style="margin:0;background:#0b0e13"><script>
(function () {
  var FEED = %s, NOW = %s, RealDate = Date, H = {};
  if (NOW) Date = class extends RealDate { constructor(...a) { if (a.length) super(...a); else super(NOW); } static now() { return NOW; } };
  window.phonebox = { on: function (k, f) { H[k] = f; }, goto: function () {}, run: function () {} };
  window.addEventListener('load', function () {
    // a list under a key is delivered one entry after another: [working, then idle] shows the buddy's "Done"
    for (var k in FEED) if (H[k]) (Array.isArray(FEED[k]) ? FEED[k] : [FEED[k]]).forEach(function (v) { H[k](v); });
  });
})();
</script>
"""


def main(argv):
    pos, opt, i = [], {"--size": "1385x877"}, 1
    while i < len(argv):
        if argv[i] in ("--feed", "--size", "--config", "--clock") and i + 1 < len(argv):
            opt[argv[i]] = argv[i + 1]; i += 2
        elif argv[i].startswith("--"): sys.exit(__doc__)
        else: pos.append(argv[i]); i += 1
    if len(pos) != 2: sys.exit(__doc__)
    chrome = next((c for c in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
    if not chrome: sys.exit("Chrome or Chromium not found on the PATH")
    feed = json.load(open(opt["--feed"], encoding="utf-8")) if "--feed" in opt else {}
    buddy = {}
    if "--config" in opt:
        conf = tomllib.load(open(opt["--config"], "rb"))
        base = os.path.dirname(os.path.abspath(opt["--config"]))
        buddy = dict(conf.get("buddy", {}), _dirs=[os.path.join(base, d) for d in conf.get("buddy_dirs", [])])
    now = "null"
    if "--clock" in opt:
        h, m = opt["--clock"].split(":")
        now = str(int(datetime.datetime.now().replace(hour=int(h), minute=int(m), second=0, microsecond=0).timestamp() * 1000))
    html = apply.tile_html(os.path.basename(pos[0]), [os.path.dirname(os.path.abspath(pos[0]))], buddy)
    w, h = opt["--size"].split("x")
    with tempfile.TemporaryDirectory() as tmp:
        page = os.path.join(tmp, "tile.html")
        with open(page, "w", encoding="utf-8") as f:
            f.write(STUB % (json.dumps(feed), now) + html)
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--hide-scrollbars", f"--window-size={w},{h}",
                        "--virtual-time-budget=3000", f"--user-data-dir={tmp}/profile", "--screenshot=" + os.path.abspath(pos[1]),
                        "file://" + page], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("wrote", pos[1])


if __name__ == "__main__":
    main(sys.argv)
