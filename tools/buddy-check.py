#!/usr/bin/env python3
"""Does our desk buddy still draw what Anthropic's claude-desktop-buddy firmware draws?

    buddy-check.py                       compare every animal, every state, 1200 ticks, both screen modes
    buddy-check.py --species capybara    one animal
    buddy-check.py sheet <out.png> <species> [state:tick ...] [--scale 2] [--size 1365x720] [--kit DIR] [--first-tick 1]
                                         a picture: the device's frame beside our tile's, for each state:tick
    buddy-check.py preview <out.png> <animal.toml> [state:tick ...]
                                         a picture of an animal of your own (own_buddy.py), as the tile draws it

How it works. The firmware's own src/buddy.cpp and src/buddies/*.cpp are downloaded at a pinned commit and
compiled UNMODIFIED with g++, against small stand-in headers of ours (tools/buddy-ref/stubs) that replace the
display library; the display library's real 5x7 font is downloaded too. That program lists every character the
firmware draws: position, colour, size. tools/buddy-ref/tile_trace.js runs the positioning lines of
tiles/buddy-tile.html (between its BUDDY-GEOMETRY markers) in node with the translated animals and lists the
same. The lists must be equal, except where the device's 135-pixel screen edge moves a character (the tile has
no screen edge); those are counted and reported, not hidden.

Also checked: that the species file in third-party/ is what the translator makes from the pinned upstream.

Nothing downloaded is copied into the repository. Downloads and the build go to --work (default: a folder under
your cache directory). Needs git, g++ and node; `sheet` also needs Chrome or Chromium. Standard library only.
Note that this compiles and runs the firmware's C++ on your computer.
"""
import base64
import collections
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zlib

KIT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
REF = os.path.join(KIT, "tools", "buddy-ref")
UPSTREAM = "https://github.com/anthropics/claude-desktop-buddy.git"
UPSTREAM_COMMIT = "a280c6421931431ba6905aee9d2b50b2bfd8c103"
# The firmware's platformio.ini takes the display library from m5stack/M5StickCPlus without a version; this is
# that repository's font file at the commit current when this check was written.
FONT_URL = "https://raw.githubusercontent.com/m5stack/M5StickC-Plus/d77aeb6be8ff5a94c1ca52b3c255e482340e95f7/src/Fonts/glcdfont.c"
FONT_SHA256 = "bcef96191f98634c4d73c84d91d32a3692414657a49c2b897760de50037f20f3"
STATES = ["sleep", "idle", "busy", "attention", "celebrate", "dizzy", "heart"]
SCREEN_W = 135


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def prepare(work):
    """Download the pinned sources into `work` (once) and build the reference program. Returns its path."""
    for tool in ("git", "g++", "node"):
        if not shutil.which(tool): sys.exit(f"buddy-check: needs {tool} on the PATH")
    up, fontdir, build = (os.path.join(work, d) for d in ("upstream", "font", "build"))
    if not os.path.isdir(os.path.join(up, ".git")):
        os.makedirs(up, exist_ok=True)
        run(["git", "init", "-q", up])
        run(["git", "-C", up, "fetch", "-q", "--depth", "1", UPSTREAM, UPSTREAM_COMMIT])
        run(["git", "-C", up, "-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD"])
    head = run(["git", "-C", up, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    if head != UPSTREAM_COMMIT: sys.exit(f"buddy-check: {up} is at {head}, not the pinned {UPSTREAM_COMMIT}")
    if run(["git", "-C", up, "status", "--porcelain", "--", "src"], capture_output=True, text=True).stdout.strip():
        sys.exit(f"buddy-check: the upstream sources in {up} have been modified; delete the folder and run again")
    font = os.path.join(fontdir, "glcdfont.c")
    if not os.path.isfile(font):
        os.makedirs(fontdir, exist_ok=True)
        with urllib.request.urlopen(FONT_URL, timeout=60) as r: data = r.read()
        with open(font, "wb") as f: f.write(data)
    with open(font, "rb") as f:
        if hashlib.sha256(f.read()).hexdigest() != FONT_SHA256: sys.exit(f"buddy-check: {font} is not the pinned font file")
    os.makedirs(build, exist_ok=True)
    exe = os.path.join(build, "ref")
    srcs = [os.path.join(REF, "ref_main.cpp"), os.path.join(up, "src", "buddy.cpp")]
    srcs += sorted(os.path.join(up, "src", "buddies", f) for f in os.listdir(os.path.join(up, "src", "buddies")) if f.endswith(".cpp"))
    mine = [os.path.join(REF, "ref_main.cpp")] + [os.path.join(REF, "stubs", f) for f in os.listdir(os.path.join(REF, "stubs"))]
    if not os.path.isfile(exe) or any(os.path.getmtime(s) > os.path.getmtime(exe) for s in mine):
        # the stand-in headers first, then the font, then the firmware's own headers
        run(["g++", "-std=c++17", "-O1", "-w", "-I", os.path.join(REF, "stubs"), "-I", fontdir, "-I", os.path.join(up, "src"),
             "-o", exe] + srcs)
    return exe, up


def translate(up, out):
    run([sys.executable, "-I", os.path.join(KIT, "third-party", "parse_buddies.py"), os.path.join(up, "src", "buddies"), out],
        stdout=subprocess.DEVNULL)


def parse(line):
    """'name state scale tick|run|run' -> (key, [(x, y, colour, code, wrapped), ...]); for a wrapped character x, y
    are where the firmware meant it to go, and the characters after it in the same print follow on from there."""
    head, *runs = line.rstrip("\n").split("|")
    chars = []
    for r in runs:
        pos, codes = r.split(":")
        f = pos.split(",")
        wrapped = f[0].startswith("W")
        if wrapped: x, y, f = int(f[0][1:]), int(f[1]), f[2:]
        else: x, y = int(f[0]), int(f[1])
        size = int(f[4])
        for i in range(0, len(codes), 2):
            chars.append((x, y, f[2], int(codes[i:i + 2], 16), wrapped))
            x += 6 * size
    return head, chars


def compare(exe, tile, species_json, scale, ticks, only):
    """Per species: frames, frames equal, frames equal but for the screen edge, and what the edge did."""
    extra = [only] if only else []
    ref = subprocess.Popen([exe, "events", str(scale), str(ticks)] + extra, stdout=subprocess.PIPE, text=True)
    ours = subprocess.Popen(["node", os.path.join(REF, "tile_trace.js"), tile, species_json, str(scale), str(ticks)] + extra,
                            stdout=subprocess.PIPE, text=True)
    want = {}
    for line in ref.stdout:
        k, chars = parse(line); want[k] = chars
    stats = collections.defaultdict(lambda: collections.Counter())
    bad = []
    seen = 0
    for line in ours.stdout:
        k, got = parse(line); seen += 1
        name, state = k.split(" ")[0], int(k.split(" ")[1])
        s = stats[name]; s["frames"] += 1
        exp = want.get(k)
        if exp is None: bad.append((k, "the firmware has no such frame")); continue
        if [c[:4] for c in exp] != [c[:4] for c in got]:
            s["different"] += 1
            if len(bad) < 20:
                i = next((i for i in range(min(len(exp), len(got))) if exp[i][:4] != got[i][:4]), min(len(exp), len(got)))
                bad.append((k, f"character {i}: firmware {exp[i][:4] if i < len(exp) else None}, tile {got[i][:4] if i < len(got) else None}"))
            continue
        w = scale * 6
        wrap_ink = sum(1 for c in exp if c[4] and c[3] != 32)
        wrap_blank = sum(1 for c in exp if c[4] and c[3] == 32)
        cut = sum(1 for c in exp if not c[4] and c[3] != 32 and c[0] < 0)
        if wrap_ink or wrap_blank or cut:
            s["edge"] += 1
            if wrap_ink: s["frames_wrap_ink:%s" % STATES[state]] += 1
            if cut: s["frames_cut:%s" % STATES[state]] += 1
            s["frames_wrap_ink"] += 1 if wrap_ink else 0
            s["frames_cut"] += 1 if cut else 0
            s["frames_wrap_blank_only"] += 1 if (wrap_blank and not wrap_ink and not cut) else 0
        else:
            s["exact"] += 1
    if ref.wait() or ours.wait(): sys.exit("buddy-check: a tracer failed")
    if seen != len(want): bad.append(("", f"the firmware drew {len(want)} frames, the tile {seen}"))
    return stats, bad


def check(argv):
    opt = options(argv, {"--species": "", "--ticks": "1200", "--work": default_work()})
    exe, up = prepare(opt["--work"])
    tile = os.path.join(KIT, "tiles", "buddy-tile.html")
    shipped = os.path.join(KIT, "third-party", "claude-desktop-buddy-species.json")
    fresh = os.path.join(opt["--work"], "build", "species.json")
    translate(up, fresh)
    failed = False
    print(f"upstream {UPSTREAM_COMMIT[:7]}; {opt['--ticks']} ticks of every state; firmware C++ against tile positioning + translation\n")
    for scale, what in ((2, "home screen (2x): what the tile draws"), (1, "peek (1x)")):
        stats, bad = compare(exe, tile, fresh, scale, int(opt["--ticks"]), opt["--species"])
        print(f"{what}\n  {'animal':10} {'frames':>7} {'equal':>7} {'edge only':>9} {'DIFFERENT':>9}   at the device's screen edge")
        for name in sorted(stats):
            s = stats[name]
            edge = []
            if s["frames_wrap_ink"]:
                edge.append("%d frames: a character wraps to the left edge of the next line (%s)" % (s["frames_wrap_ink"],
                            ", ".join(sorted(k.split(":")[1] for k in s if k.startswith("frames_wrap_ink:")))))
            if s["frames_cut"]:
                edge.append("%d frames: a character is cut by the left edge (%s)" % (s["frames_cut"],
                            ", ".join(sorted(k.split(":")[1] for k in s if k.startswith("frames_cut:")))))
            if s["frames_wrap_blank_only"]: edge.append("%d frames: only a space wraps" % s["frames_wrap_blank_only"])
            print(f"  {name:10} {s['frames']:7} {s['exact']:7} {s['edge']:9} {s['different']:9}   {'; '.join(edge)}")
        for k, why in bad: print("  DIFFERENT", k, why)
        failed = failed or bool(bad)
        print()
    with open(shipped, "rb") as a, open(fresh, "rb") as b: same = a.read() == b.read()
    print("third-party/claude-desktop-buddy-species.json:", "is what parse_buddies.py makes from this upstream" if same
          else "IS NOT what parse_buddies.py makes from this upstream; regenerate it")
    failed = failed or not same
    print("\nFAILED" if failed else "\nOK: every character the firmware draws, the tile draws in the same place and colour.")
    return 1 if failed else 0


# ---------------------------------------------------------------- pictures

def png(path, w, h, rgb):
    def chunk(kind, data): return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\0" + bytes(rgb[y * w * 3:(y + 1) * w * 3]) for y in range(h))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


class Canvas:
    def __init__(self, w, h, bg): self.w, self.h, self.px = w, h, bytearray(bytes(bg) * (w * h))
    def blit(self, x0, y0, w, h, rgb):
        for y in range(h):
            if 0 <= y0 + y < self.h:
                a = ((y0 + y) * self.w + x0) * 3
                self.px[a:a + w * 3] = rgb[y * w * 3:(y + 1) * w * 3]
    def rect(self, x0, y0, w, h, col):
        self.blit(x0, y0, w, 1, bytes(col) * w); self.blit(x0, y0 + h - 1, w, 1, bytes(col) * w)
        for y in range(h):
            for x in (x0, x0 + w - 1):
                a = ((y0 + y) * self.w + x) * 3; self.px[a:a + 3] = bytes(col)
    def text(self, font, x0, y0, s, col, k=2):
        """Label text in the display's own 5x7 font."""
        for ch in s:
            c = ord(ch) if ord(ch) < 128 else 63
            for i in range(5):
                bits = font[c * 5 + i]
                for j in range(8):
                    if bits >> j & 1:
                        for dy in range(k):
                            a = ((y0 + j * k + dy) * self.w + x0 + i * k) * 3
                            self.px[a:a + 3 * k] = bytes(col) * k
            x0 += 6 * k


def read_font(work):
    with open(os.path.join(work, "font", "glcdfont.c"), encoding="latin-1") as f: t = f.read()
    return [int(v, 16) for v in re.findall(r"0x([0-9A-Fa-f]{2})", t[t.index("font[]"):])]


def device_frames(exe, species, state, scale, ticks):
    """[(w, h, rgb)] the firmware's own pixels: the strip it clears and draws the buddy in."""
    out = run([exe, "pixels", species, str(state), str(scale)] + [str(t) for t in ticks], capture_output=True).stdout
    frames, at, h = [], 0, 82 * scale
    for _ in ticks:
        head = b"P6\n135 240\n255\n"
        assert out[at:at + len(head)] == head
        at += len(head)
        frames.append((SCREEN_W, h, out[at:at + SCREEN_W * h * 3])); at += SCREEN_W * 240 * 3
    return frames


def scale_up(w, h, rgb, k):
    out = bytearray()
    for y in range(h):
        row = b"".join(rgb[(y * w + x) * 3:(y * w + x) * 3 + 3] * k for x in range(w))
        out += row * k
    return w * k, h * k, bytes(out)


PAGE = """<!doctype html><meta charset=utf-8><body style="margin:0;background:#0b0e13"><script>
(function () {
  var NOW = %(now)d, RealDate = Date, H = {};
  Date = class extends RealDate { constructor(...a) { if (a.length) super(...a); else super(NOW); } static now() { return NOW; } };
  window.phonebox = { on: function (k, f) { H[k] = f; }, goto: function () {}, run: function () {} };
  window.addEventListener('load', function () {
    var base = NOW, out = [], ticks = %(ticks)s, feeds = %(feeds)s;
    ticks.forEach(function (t) {
      NOW = base + (t - %(first)d) * 200;
      feeds.forEach(function (f) { if (H[f[0]]) H[f[0]](f[1]); });
      var c = document.getElementById('pet'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data, s = '';
      for (var i = 0; i < d.length; i += 0x8000) s += String.fromCharCode.apply(null, d.subarray(i, i + 0x8000));
      out.push({ tick: t, w: c.width, h: c.height, mood: document.getElementById('mood').textContent, rgba: btoa(s) });
    });
    var el = document.createElement('script'); el.type = 'application/json'; el.id = 'frames';
    el.textContent = JSON.stringify(out); document.body.appendChild(el);
  });
})();
</script>
"""
LABEL = {"sleep": "Asleep", "idle": "All quiet", "busy": "Busy", "attention": "Needs you", "celebrate": "Done", "dizzy": "Uh oh", "heart": "All clear"}


def tile_frames(kit, species, state, ticks, size, first, dirs=()):
    """[(w, h, rgb)] our tile's animal canvas, drawn by headless Chrome with a clock we set, over the panel's dark background."""
    import datetime
    chrome = next((c for c in ("google-chrome-stable", "google-chrome", "chromium", "chromium-browser") if shutil.which(c)), None)
    if not chrome: sys.exit("buddy-check: Chrome or Chromium not found on the PATH")
    sys.path.insert(0, kit)
    import apply
    html = apply.tile_html("buddy-tile.html", [os.path.join(kit, "tiles")], {"species": species, "inbox_key": "inbox", "_dirs": list(dirs)})
    one = lambda **kw: {"work": {"sessions": [dict(id="a", name="made-up session", since=0, **kw)]}}
    feeds = {"sleep": [["work", {"sessions": []}]], "idle": [["work", {"sessions": []}]],
             "busy": [["work", one(status="busy")["work"]]], "attention": [["work", one(status="waiting", waitingFor="approval")["work"]]],
             "celebrate": [["work", one(status="busy")["work"]], ["work", one(status="idle")["work"]]],
             "dizzy": [["work", one(status="error")["work"]]],
             "heart": [["work", {"sessions": []}], ["push", {"inbox": {"data": {"total": 0}}}]]}[STATES[state]]
    hour = 3 if STATES[state] == "sleep" else 12
    now = int(datetime.datetime.now().replace(hour=hour, minute=0, second=0, microsecond=0).timestamp() * 1000)
    w, h = size.split("x")
    with tempfile.TemporaryDirectory() as tmp:
        page = os.path.join(tmp, "tile.html")
        with open(page, "w", encoding="utf-8") as f:
            f.write(PAGE % {"now": now, "ticks": json.dumps(list(ticks)), "feeds": json.dumps(feeds), "first": first} + html)
        dom = run([chrome, "--headless=new", "--no-sandbox", "--hide-scrollbars", f"--window-size={w},{h}", "--virtual-time-budget=3000",
                   f"--user-data-dir={tmp}/profile", "--dump-dom", "file://" + page], capture_output=True, text=True).stdout
    m = re.search(r'<script type="application/json" id="frames">(.*?)</script>', dom, re.S)
    if not m: sys.exit("buddy-check: the tile did not draw")
    frames = []
    for fr in json.loads(m.group(1)):
        if fr["mood"] != LABEL[STATES[state]]: sys.exit(f"buddy-check: asked the tile for {STATES[state]}, it shows '{fr['mood']}'")
        d = base64.b64decode(fr["rgba"]); rgb = bytearray()
        for i in range(0, len(d), 4):
            a = d[i + 3]
            rgb += bytes(((d[i + c] * a + bg * (255 - a)) // 255) for c, bg in ((0, 0x0b), (1, 0x0e), (2, 0x13)))
        frames.append((fr["w"], fr["h"], bytes(rgb)))
    return frames


def sheet(argv):
    opt = options(argv, {"--scale": "2", "--size": "1365x720", "--kit": KIT, "--first-tick": "1", "--work": default_work(),
                         "--title": ""}, positional=True)
    pos = opt[""]
    if len(pos) < 2: sys.exit(__doc__)
    out, species = pos[0], pos[1]
    wanted = [(STATES.index(p.split(":")[0]), int(p.split(":")[1])) for p in pos[2:]] or [(s, 1) for s in range(7)]
    exe, _ = prepare(opt["--work"])
    font = read_font(opt["--work"])
    scale = int(opt["--scale"]); zoom = 2 if scale == 2 else 4
    rows = []
    for state in sorted(set(s for s, _ in wanted)):
        ticks = [t for s, t in wanted if s == state]
        dev = device_frames(exe, species, state, scale, ticks)
        ours = tile_frames(opt["--kit"], species, state, ticks, opt["--size"], int(opt["--first-tick"]))
        rows += [(state, t, scale_up(*d, zoom), o) for t, d, o in zip(ticks, dev, ours)]
    rows.sort(key=lambda r: wanted.index((r[0], r[1])))
    pad, lab = 16, 22
    cols = min(len(rows), 4)
    cw = max(r[2][0] + r[3][0] for r in rows) + pad * 3
    ch = max(max(r[2][1], r[3][1]) for r in rows) + lab + pad * 2
    head = 44
    cv = Canvas(cw * cols, head + ch * ((len(rows) + cols - 1) // cols), (0x0b, 0x0e, 0x13))
    cv.text(font, pad, 8, (opt["--title"] or f"{species}: device ({'home screen 2x' if scale == 2 else 'peek 1x'}, 135 px wide) | our tile")[: (cw * cols - 2 * pad) // 12], (0xe9, 0xed, 0xf3))
    cv.text(font, pad, 27, "left of each pair: the firmware's own pixels. right: the tile's canvas.", (0x8b, 0x93, 0xa3), 1)
    for i, (state, t, d, o) in enumerate(rows):
        x0, y0 = (i % cols) * cw + pad, head + (i // cols) * ch
        cv.text(font, x0, y0 + 2, f"{STATES[state]}  tick {t}", (0x8b, 0x93, 0xa3))
        cv.blit(x0, y0 + lab, *d); cv.rect(x0 - 1, y0 + lab - 1, d[0] + 2, d[1] + 2, (0x3a, 0x40, 0x4d))
        cv.blit(x0 + d[0] + pad, y0 + lab, *o); cv.rect(x0 + d[0] + pad - 1, y0 + lab - 1, o[0] + 2, o[1] + 2, (0x23, 0x28, 0x34))
    png(out, cv.w, cv.h, cv.px)
    print("wrote", out)
    return 0


def preview(argv):
    """An animal of your own (own_buddy.py format), as the tile draws it: a row of frames per state."""
    opt = options(argv, {"--size": "1365x720", "--work": default_work()}, positional=True)
    pos = opt[""]
    if len(pos) < 2: sys.exit(__doc__)
    out, path = pos[0], os.path.abspath(pos[1])
    sys.path.insert(0, KIT)
    import own_buddy
    try: animal = own_buddy.compile_animal(path)
    except own_buddy.Bad as e: sys.exit(str(e))
    species = os.path.basename(path)[:-5]
    wanted = [(STATES.index(p.split(":")[0]), int(p.split(":")[1])) for p in pos[2:]]
    if not wanted:      # the first four steps of every state the file has
        for s in animal["states"]:
            e = animal["every"][s]
            wanted += [(STATES.index(s), t) for t in sorted({1, e, 2 * e, 3 * e})]
    try: font = read_font(opt["--work"])
    except OSError: prepare(opt["--work"]); font = read_font(opt["--work"])     # the label font comes with the reference download
    rows = []
    for state in sorted(set(s for s, _ in wanted)):
        ticks = [t for s, t in wanted if s == state]
        rows.append((state, ticks, tile_frames(KIT, species, state, ticks, opt["--size"], 1, [os.path.dirname(path)])))
    pad, lab = 16, 22
    fw, fh = rows[0][2][0][0], rows[0][2][0][1]
    cols = max(len(r[1]) for r in rows)
    cv = Canvas(130 + cols * (fw + pad) + pad, 36 + len(rows) * (fh + lab + pad), (0x0b, 0x0e, 0x13))
    cv.text(font, pad, 8, f"{species}: as the buddy tile draws it", (0xe9, 0xed, 0xf3))
    for i, (state, ticks, frames) in enumerate(rows):
        y0 = 36 + i * (fh + lab + pad)
        cv.text(font, pad, y0 + lab + fh // 2 - 8, STATES[state], (0xe9, 0xed, 0xf3))
        for k, (t, f) in enumerate(zip(ticks, frames)):
            x0 = 130 + k * (fw + pad)
            cv.text(font, x0, y0 + 6, f"tick {t}", (0x8b, 0x93, 0xa3), 1)
            cv.blit(x0, y0 + lab, *f); cv.rect(x0 - 1, y0 + lab - 1, f[0] + 2, f[1] + 2, (0x23, 0x28, 0x34))
    png(out, cv.w, cv.h, cv.px)
    print("wrote", out)
    return 0


def default_work():
    return os.path.join(os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"), "phonebox-kit", "buddy-ref")


def options(argv, opt, positional=False):
    pos, i = [], 0
    while i < len(argv):
        if argv[i] in opt and i + 1 < len(argv): opt[argv[i]] = argv[i + 1]; i += 2
        elif argv[i].startswith("--") or not positional: sys.exit(__doc__)
        else: pos.append(argv[i]); i += 1
    opt[""] = pos
    return opt


if __name__ == "__main__":
    sys.exit({"sheet": sheet, "preview": preview}[sys.argv[1]](sys.argv[2:]) if sys.argv[1:2] in (["sheet"], ["preview"])
             else check(sys.argv[1:]))
