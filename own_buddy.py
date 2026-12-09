"""Turn an animal of your own (a .toml file, format in examples/buddies/frog.toml) into what the buddy tile runs.

    python3 own_buddy.py <animal.toml>      check the file and say what is in it

apply.py uses this when [buddy] species names a file in one of the config's buddy_dirs. The result has the same
shape as an entry of third-party/claude-desktop-buddy-species.json: a colour and JavaScript that draws one tick
through the tile's buddyPrintSprite / buddySetCursor / buddySetColor / buddyPrint. This code and the particle
presets are ours; nothing here comes from claude-desktop-buddy.

Positions are in characters across and rows down, measured from the middle of the animal's top row; the tile's
drawing surface is the firmware's home screen (6x8 pixel cells, shown at 2x). Standard library, Python 3.11+.
"""
import json
import os
import sys
import tomllib

STATES = ["sleep", "idle", "busy", "attention", "celebrate", "dizzy", "heart"]
NAMED = {"white": 0xFFFF, "dim": 0x8410, "yellow": 0xFFE0, "cyan": 0x07FF, "green": 0x07E0, "purple": 0xA01F,
         "red": 0xF800, "blue": 0x041F, "pink": 0xF810}
# Ready-made particles. Each entry is one particle, in the same fields a file may use itself.
PRESETS = {
    "zzz": [{"text": "z", "color": "dim", "x": 3.5, "y": 0.5, "dx": 0.17, "dy": -0.25, "period": 10},
            {"text": "Z", "color": "white", "x": 4.5, "y": 0.0, "dx": 0.17, "dy": -0.13, "period": 10, "phase": 4},
            {"text": "z", "color": "dim", "x": 2.8, "y": -0.6, "dx": 0.08, "dy": -0.07, "period": 10, "phase": 7}],
    "dots": [{"frames": [".", "..", "...", " ..", "  .", ""], "color": "white", "x": 4.5, "y": -0.5}],
    "alert": [{"text": "!", "color": "yellow", "x": -0.8, "y": -2.2, "blink": 2},
              {"text": "!", "color": "yellow", "x": 0.6, "y": -1.7, "blink": 3}],
    "confetti": [{"text": "*", "color": c, "x": x, "y": -2.6, "dy": 0.45, "period": 6, "phase": p}
                 for c, x, p in (("yellow", -5.0, 0), ("pink", -3.0, 3), ("cyan", -1.0, 1), ("white", 1.5, 4),
                                 ("green", 3.5, 2), ("purple", 5.0, 5))],
    "hearts": [{"text": "v", "color": "pink", "x": x, "y": -0.6, "dy": -0.22, "period": 8, "phase": p}
               for x, p in ((-3.5, 0), (-1.5, 3), (0.5, 6), (2.5, 2), (4.0, 5))],
    "stars": [{"text": "*", "color": "yellow", "every": 2, "path": [[-2.5, -1.5], [-1.0, -2.0], [1.0, -2.0], [2.5, -1.5], [1.0, -1.2], [-1.0, -1.2]]},
              {"text": "*", "color": "cyan", "every": 2, "path": [[2.5, -1.5], [1.0, -1.2], [-1.0, -1.2], [-2.5, -1.5], [-1.0, -2.0], [1.0, -2.0]]}],
}


class Bad(Exception):
    pass


def colour(v, where):
    if isinstance(v, str) and v in NAMED: return NAMED[v]
    if isinstance(v, str) and len(v) == 7 and v[0] == "#":
        try: r, g, b = int(v[1:3], 16), int(v[3:5], 16), int(v[5:7], 16)
        except ValueError: raise Bad(f"{where}: '{v}' is not a colour")
        return (r >> 3) << 11 | (g >> 2) << 5 | (b >> 3)
    raise Bad(f"{where}: colour must be \"#rrggbb\" or one of {', '.join(sorted(NAMED))}")


def css(v565):
    return "#%02x%02x%02x" % (((v565 >> 11) & 31) * 255 // 31, ((v565 >> 5) & 63) * 255 // 63, (v565 & 31) * 255 // 31)


def number(d, key, default, where, lo=None, whole=False):
    v = d.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or (whole and int(v) != v) or (lo is not None and v < lo):
        raise Bad(f"{where}: {key} must be a {'whole ' if whole else ''}number" + (f" of at least {lo}" if lo is not None else ""))
    return int(v) if whole else v


def text(s, where):
    if not isinstance(s, str) or any(ord(c) < 32 or ord(c) == 127 for c in s): raise Bad(f"{where}: must be plain text on one line")
    return s


def particle(p, body, where):
    if not isinstance(p, dict): raise Bad(f"{where}: a particle is a preset name or a table")
    unknown = set(p) - {"text", "frames", "color", "x", "y", "dx", "dy", "period", "phase", "blink", "every", "path"}
    if unknown: raise Bad(f"{where}: unknown field {sorted(unknown)[0]}")
    if ("text" in p) == ("frames" in p): raise Bad(f"{where}: give either text or frames")
    frames = [text(f, where) for f in (p["frames"] if "frames" in p else [p["text"]])]
    if not frames or not isinstance(p.get("frames", []), list): raise Bad(f"{where}: frames must be a list of texts")
    out = {"f": frames, "c": body if p.get("color", "body") == "body" else colour(p["color"], where),
           "x": number(p, "x", 0, where), "y": number(p, "y", 0, where), "dx": number(p, "dx", 0, where),
           "dy": number(p, "dy", 0, where), "n": number(p, "period", 1, where, 1, True), "h": number(p, "phase", 0, where, 0, True),
           "b": number(p, "blink", 0, where, 0, True), "e": number(p, "every", 1, where, 1, True)}
    if "path" in p:
        path = p["path"]
        if not isinstance(path, list) or not path or any(not isinstance(q, list) or len(q) != 2 or
                any(isinstance(n, bool) or not isinstance(n, (int, float)) for n in q) for q in path):
            raise Bad(f"{where}: path must be a list of [x, y] pairs")
        out["path"] = path
    return out


def compile_animal(path):
    """{"color": "#rrggbb", "js": <JavaScript expression giving {state: function (t) {...}}>, "states": [...], "every": {...}}"""
    name = os.path.basename(path)
    try:
        with open(path, "rb") as f: conf = tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise Bad(f"{name}: {e}")
    unknown = set(conf) - {"color", "align", "poses"} - set(STATES)
    if unknown: raise Bad(f"{name}: unknown entry '{sorted(unknown)[0]}' (states are {', '.join(STATES)})")
    body = colour(conf.get("color", "#e8825a"), f"{name}: color")
    align = conf.get("align", "grid")
    if align not in ("grid", "centre", "center"): raise Bad(f"{name}: align must be \"grid\" or \"centre\"")
    poses = conf.get("poses")
    if not isinstance(poses, dict) or not poses: raise Bad(f"{name}: needs a [poses] table")
    for k, rows in poses.items():
        if not isinstance(rows, list) or not rows: raise Bad(f"{name}: pose {k} must be a list of rows")
        for r in rows: text(r, f"{name}: pose {k}")
    width = max(len(r) for rows in poses.values() for r in rows)
    if "idle" not in conf: raise Bad(f"{name}: needs at least an [idle] state")
    P, S, every = {}, {}, {}
    for k, rows in poses.items():
        if align == "grid":       # each row as [first inked column, its text]; a blank row draws nothing
            P[k] = [[len(r) - len(r.lstrip(" ")), r.strip(" ")] if r.strip(" ") else None for r in rows]
        else:
            P[k] = rows
    for st in STATES:
        if st not in conf: continue
        d, where = conf[st], f"{name}: [{st}]"
        if not isinstance(d, dict): raise Bad(f"{where} must be a table")
        unknown = set(d) - {"every", "steps", "shake", "particles"}
        if unknown: raise Bad(f"{where}: unknown field {sorted(unknown)[0]}")
        steps = d.get("steps")
        if not isinstance(steps, list) or not steps: raise Bad(f"{where}: needs steps, a list of pose names")
        q = []
        for s in steps:
            if isinstance(s, str): s = {"pose": s}
            if not isinstance(s, dict) or set(s) - {"pose", "x", "y"} or s.get("pose") not in poses:
                raise Bad(f"{where}: a step is a pose name or {{ pose = \"name\", x = 0, y = 0 }}; poses are {', '.join(poses)}")
            q.append([s["pose"], round(number(s, "x", 0, where) * 6), round(number(s, "y", 0, where) * 8)])
        parts = []
        for p in d.get("particles", []) if isinstance(d.get("particles", []), list) else [d["particles"]]:
            if isinstance(p, str):
                if p not in PRESETS: raise Bad(f"{where}: no particle preset '{p}'; there are {', '.join(sorted(PRESETS))}")
                parts += [particle(x, body, where) for x in PRESETS[p]]
            else:
                parts.append(particle(p, body, where))
        every[st] = number(d, "every", 5, where, 1, True)
        S[st] = {"e": every[st], "q": q, "k": round(number(d, "shake", 0, where, 0) * 6), "p": parts}
    j = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    # 23 is where the home screen puts a sprite's top row, in the units buddySetCursor takes (it doubles them).
    js = ("(function(){var C=%d,W=%d,G=%s,P=%s,S=%s;"
          "function sprite(rows,x,y){var i,r;if(!G){buddyPrintSprite(rows,rows.length,y,C,x);return;}"
          "for(i=0;i<rows.length;i++){r=rows[i];if(!r)continue;buddySetColor(C);"
          "buddySetCursor(BUDDY_X_CENTER-3*W+6*r[0]+x,23+y+8*i);buddyPrint(r[1]);}}"
          "function run(d,t){var q=d.q[((t/d.e)|0)%%d.q.length],i,o,n,x,y,w;"
          "sprite(P[q[0]],q[1]+(d.k?((t&1)?d.k:-d.k):0),q[2]);"
          "for(i=0;i<d.p.length;i++){o=d.p[i];if(o.b&&!(((t/o.b)|0)&1))continue;n=(t+o.h)%%o.n;x=o.x+o.dx*n;y=o.y+o.dy*n;"
          "if(o.path){w=o.path[((t/o.e)|0)%%o.path.length];x=w[0];y=w[1];}"
          "buddySetColor(o.c);buddySetCursor(BUDDY_X_CENTER+Math.round(x*6),23+Math.round(y*8));"
          "buddyPrint(o.f[((t/o.e)|0)%%o.f.length]);}}"
          "return {%s};})()") % (body, width, "true" if align == "grid" else "false", j(P), j(S),
                                 ",".join("%s:function(t){run(S.%s,t);}" % (s, s) for s in S))
    return {"color": css(body), "js": js, "states": list(S), "every": every, "poses": len(poses), "width": width}


def find(species, dirs):
    """The path of <species>.toml in the first of `dirs` that has it, or None."""
    for d in dirs:
        p = os.path.join(d, species + ".toml")
        if os.path.isfile(p): return p
    return None


if __name__ == "__main__":
    if len(sys.argv) != 2: sys.exit(__doc__)
    try: a = compile_animal(sys.argv[1])
    except Bad as e: sys.exit(str(e))
    missing = [s for s in STATES if s not in a["states"]]
    print(f"{os.path.basename(sys.argv[1])}: {a['poses']} poses, {a['width']} characters wide, colour {a['color']}, states: {', '.join(a['states'])}"
          + (f"; {', '.join(missing)} will show idle" if missing else ""))
