"""Turn claude-desktop-buddy's species .cpp files into JavaScript the buddy tile can run.

  python3 -I parse_buddies.py <dir with the .cpp files (src/buddies)> <out.json>

Each species file has seven state functions (doSleep ... doHeart). A state function is more than a list of
frames: it picks a pose from a sequence, may shift the whole sprite sideways or up (shake, hop, bob), and draws
particles on top (z, dots, !, confetti, stars, hearts) with their own timing and colours. The first version of
this script kept only the frames and the sequence, which is why the animals looked wrong on the panel.

So this version translates each state function whole. The C++ in those functions is a small, regular subset
(constant arrays, integer arithmetic, if / for, and four drawing calls), and the translation is token by token:
string literals are kept as they are, declarations become `var`, `{...}` initialisers become `[...]`,
`sizeof(X)` becomes `X.length`, and integer division gets `|0`. Every identifier left in the result must be a
local of that function, the tick `t`, a BUDDY_* constant or one of the drawing calls; anything else stops the
script. The output is {species: {"color": "#rrggbb", "js": "{sleep:function(t){...},...}"}}.

A few poses whose upstream art is plainly wrong are redrawn by hand: art-fixes.json, next to this script, lists
each with what upstream has and what replaces it. The script stops if upstream no longer matches.

The tile supplies the drawing calls (buddyPrintSprite, buddySetCursor, buddySetColor, buddyPrint) and the
BUDDY_* constants, with the same meaning as src/buddy.cpp at 1x scale.
"""
import json
import os
import re
import sys

STATES = ["sleep", "idle", "busy", "attention", "celebrate", "dizzy", "heart"]
API = {"buddyPrintSprite", "buddySetCursor", "buddySetColor", "buddyPrint"}
CONSTS = {"BUDDY_X_CENTER", "BUDDY_CANVAS_W", "BUDDY_Y_BASE", "BUDDY_Y_OVERLAY", "BUDDY_CHAR_W", "BUDDY_CHAR_H",
          "BUDDY_BG", "BUDDY_HEART", "BUDDY_DIM", "BUDDY_YEL", "BUDDY_WHITE", "BUDDY_CYAN", "BUDDY_GREEN",
          "BUDDY_PURPLE", "BUDDY_RED", "BUDDY_BLUE"}
KEYWORDS = {"var", "for", "if", "else", "continue", "length", "t"}
INT = r"(?:uint8_t|uint16_t|uint32_t|int8_t|int16_t|int32_t|int)"
TOKEN = re.compile(r'"(?:[^"\\\n]|\\.)*"|//[^\n]*|/\*.*?\*/', re.S)


def rgb565(v):
    r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
    return "#%02x%02x%02x" % (r * 255 // 31, g * 255 // 63, b * 255 // 31)


def body_of(text, start):
    """The text between the brace at `start` and its partner, skipping braces inside strings and comments."""
    depth, i = 0, start
    while i < len(text):
        m = TOKEN.match(text, i)
        if m:
            i = m.end(); continue
        if text[i] == "{": depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0: return text[start + 1:i]
        i += 1
    raise ValueError("unbalanced braces")


def translate(body, where):
    strings = []

    def keep(m):
        s = m.group(0)
        if not s.startswith('"'): return " "            # a comment
        if not re.fullmatch(r'"(?:[\x20-\x21\x23-\x5b\x5d-\x7e\xa1-\xff]|\\[\\"])*"', s):
            raise ValueError(f"{where}: string with an unexpected character: {s}")
        strings.append(s); return "\x00%d\x00" % (len(strings) - 1)

    code = TOKEN.sub(keep, body)
    code = re.sub(r"\bstatic\s+", "", code)
    code = re.sub(r"\bconst\s+char\s*\*\s*const\s*\*?\s*(\w+)\s*\[\d*\]\s*=", r"var \1 =", code)   # sprite rows, pose table
    code = re.sub(r"\bconst\s+char\s*\*\s*(\w+)\s*=", r"var \1 =", code)
    code = re.sub(r"\bconst\s+" + INT + r"\s+(\w+)\s*\[\d*\]\s*=", r"var \1 =", code)               # SEQ, shifts, colours
    code = re.sub(r"=\s*\{([^{}]*)\}\s*;", r"= [\1];", code)
    code = re.sub(r"\b(?:const\s+)?" + INT + r"\s+(\w+)\s*=", r"var \1 =", code)
    code = re.sub(r"\(\s*int\s*\)", "", code)
    code = re.sub(r"\bsizeof\s*\(\s*(\w+)\s*\)", r"\1.length", code)
    # C divides integers towards zero; every division in these files is by a literal
    code, n = re.subn(r"(\b\w+\b|\([^()]*\))\s*/\s*(\d+)\b", r"((\1/\2)|0)", code)
    if code.count("/") != n: raise ValueError(f"{where}: a division this script does not understand")
    local = set(re.findall(r"\bvar\s+(\w+)", code))
    for word in set(re.findall(r"[A-Za-z_]\w*", re.sub(r"\b0x[0-9A-Fa-f]+\b", "0", code))):
        if word not in local | API | CONSTS | KEYWORDS:
            raise ValueError(f"{where}: unexpected word '{word}'")
    if re.search(r"[^\w\s\x00()\[\]{};,.=<>!&|?:+\-*/%]", code): raise ValueError(f"{where}: unexpected symbol")
    code = re.sub(r"\s+", " ", code).strip()
    return re.sub(r"\x00(\d+)\x00", lambda m: strings[int(m.group(1))], code)


def apply_fixes(code, fixes, where):
    """Replace hand-corrected poses (art-fixes.json) in one translated state function."""
    for pose, fix in fixes.items():
        m = re.search(r"var %s = (\[[^\]]*\]);" % re.escape(pose), code)
        if not m:
            raise ValueError(f"{where}: art fix names a pose {pose} that upstream no longer has")
        if json.loads(m.group(1)) != fix["was"]:
            raise ValueError(f"{where}.{pose}: upstream changed this pose; check whether the art fix is still wanted")
        if len(fix["now"]) != len(fix["was"]):
            raise ValueError(f"{where}.{pose}: an art fix must keep the number of rows")
        code = code[:m.start(1)] + json.dumps(fix["now"], ensure_ascii=False) + code[m.end(1):]
    return code


def main(src, out):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "art-fixes.json"), encoding="utf-8") as f:
        fixes = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    res = {}
    for fn in sorted(os.listdir(src)):
        if not fn.endswith(".cpp"): continue
        name = fn[:-4]
        with open(os.path.join(src, fn), encoding="utf-8") as f: text = f.read()
        fns = {}
        for m in re.finditer(r"static void do(\w+)\(uint32_t t\)\s*\{", text):
            st = m.group(1).lower()
            if st not in STATES: raise ValueError(f"{name}: unknown state function do{m.group(1)}")
            fns[st] = translate(body_of(text, m.end() - 1), f"{name}.{st}")
            fns[st] = apply_fixes(fns[st], fixes.get(name, {}).get(st, {}), f"{name}.{st}")
        if sorted(fns) != sorted(STATES): raise ValueError(f"{name}: has states {sorted(fns)}")
        cm = re.search(r'extern const Species \w+ = \{\s*"(\w+)",\s*(0x[0-9A-Fa-f]{4}),', text)
        if not cm or cm.group(1) != name: raise ValueError(f"{name}: no species record")
        res[name] = {"color": rgb565(int(cm.group(2), 16)),
                     "js": "{" + ",".join("%s:function(t){%s}" % (s, fns[s]) for s in STATES) + "}"}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=0, sort_keys=True)
    print(len(res), "species,", 7 * len(res), "state functions,", os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
