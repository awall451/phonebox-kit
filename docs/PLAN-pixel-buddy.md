# Plan: Carl's pixel Rocky as a buddy animal

Status: draft, waiting for the owner's approval. Nothing is implemented yet.

## TL;DR

1. Carl's pixel Rocky (PR #1) becomes a second kind of buddy animal. `species = "rocky-pixel"` in `[buddy]`
   puts his art and animation in the left column of our buddy tile; the right panel (name, level, XP, fed /
   mood / energy, inbox, latest sessions) does not change.
2. Carl's page is split in two: an animation core (sprite, painting, particles, red tint, water reflection,
   pacing; driven by `setMood()` on a canvas it is given) and his page around it (text, layout, tap, his mood
   rules). His `tiles/rocky-tile.html` is rebuilt from both and is proven to draw exactly what it drew before.
3. Our tile keeps deciding the mood (our "Done" rule, our night hours, the demo); a small table maps our
   seven states to his seven moods.
4. Under the animal: Carl's speech lines instead of "Busy" / "Needs you" (default; four questions at the end).

## 1. What is in PR #1 (commit `d7e952a`)

- `tools/rocky-sprite.mjs` (Node, no packages): draws 14 frames as pixel maps (64 x 41 sprite pixels,
  sandstone or dusk palette), run-length packs them, and fills `tools/rocky-sprite.template.html` at its
  `/*SPRITE*/null` marker to write `tiles/rocky-tile.html` (committed, so nobody needs Node to use it).
- The template holds everything else in one closure: the mood table (frames and pace per mood, with a
  `burst` that slows down after a few seconds), particle bitmaps, palette tinting for the error mood, the
  per-frame painting with its water reflection (canvas 73 x 58), `tick()` / `loop()` / `setMood()`, whole-number
  scaling (`fit()`), and his page: name, speech line, session names, his mood rules (`think()`), tap to the
  `work` page.

## 2. The split

New file `pixel/pixel-core.js`: one function expression, Carl's code moved, not rewritten.

```js
(function (S, cv) {          // S = sprite data, cv = a canvas the caller owns and places
  ... MOODS, BITS, PL/PR/PT/RR, mix, tint, PALS, rows, picture, particles, tick, loop, wake, visibility ...
  return { W: W, H: H, setMood: setMood, mood: function () { return mood; } };
})
```

- What leaves the core: `document.body.className` (moved to Carl's page, in a callback after `setMood`),
  `fit()`, `think()`, the text and the tap. Nothing else changes: same timers, same random seed, same order
  of operations, same particle colours.
- `tools/rocky-sprite.template.html` keeps Carl's page and gets a second marker, `/*PIXEL_CORE*/`; the
  generator fills it with `pixel/pixel-core.js` and `/*SPRITE*/` with the frames, as before. The built
  `tiles/rocky-tile.html` stays committed and still works on its own (one file, no network).
- The generator also writes `pixel/rocky-pixel.json`: the frames (same data as in his tile) plus what the
  buddy tile needs: default name `"Rocky"`, a colour for the level and bars (proposed: his sandstone
  `#c28f58`), and the speech lines (section 5). Committed; Node is only needed to change Carl's art.

**Proof that his tile is unchanged**, before (PR head) against after (rebuilt):

- A node harness loads each tile with a stand-in canvas that records every `fillRect` / `drawImage` /
  `clearRect`, a fake clock and fake `setTimeout`, feeds the same session data, and runs each of the seven
  moods for 300 ticks. The two recordings must be byte-equal. Same for the dusk palette.
- PNG renders of his tile, before and after, all seven moods at the same tick, compared pixel by pixel and
  sent as one sheet.

## 3. The buddy tile with a pixel animal

- `BUDDY_DATA` gains `kind: "pixel"`, `sprite: {...}`, `say: {...}` and `core: <pixel-core.js source>`.
  ASCII animals keep `states: {...}` and no `kind`; everything about them, including the lines between
  `BUDDY-GEOMETRY-BEGIN` and `-END`, stays as it is.
- When `kind` is `"pixel"`, the tile gives the core its own canvas in the left column (the ASCII `#pet` canvas
  is hidden), scaled by a whole number: `floor(0.6 * tile height / 58)`, so every sprite pixel is the same
  size. On the phone's buddy tile (1385 x 877) that is 9, a 657 x 522 canvas (see the mock picture).
- Our `draw()` keeps running as today and decides the mood. Instead of drawing ASCII it calls
  `core.setMood(MAP[m])`, which does nothing when the mood is the same; the core paces its own frames (about
  one a second when quiet, Carl's numbers), so the 50 ms `draw()` loop costs nothing extra.

| Our state (label today) | Rocky mood |
|---|---|
| idle ("All quiet") | quiet |
| busy ("Busy") | busy; busy3 when 3 or more sessions are working |
| attention ("Needs you") | asking |
| dizzy ("Uh oh") | error |
| celebrate ("Done") | done |
| sleep ("Asleep") | asleep |
| heart ("All clear") | quiet (Carl has no matching animation) |

- Our rules stay ours: "Done" only after a working session goes idle (not when one disappears), our night
  hours, our order of priority (asking before error before done before busy), `tools/buddy-demo.py`. No tap.

## 4. How it is chosen

- `[buddy] species = "rocky-pixel"`. `apply.py` looks in this order: your own `.toml` animals, then
  `pixel/<species>.json` in the kit, then the 18 built-in ASCII animals. Name: `[buddy] name`, else the
  file's default name ("Rocky"; today an empty name would show "Rocky-pixel").
- `apply.py` reads `pixel/pixel-core.js` and the JSON from the kit at apply time; no build step, no Node.
- `tools/render.py` needs no change (it uses `apply.tile_html`).
- Not in this plan: pixel animals of your own from `buddy_dirs`. The JSON format would allow it later.

## 5. The label under the animal

- With a pixel animal whose file has speech lines, the label is his line for the mood:

| Our state | Line |
|---|---|
| idle | All quiet. Rocky watch. |
| busy | Rocky work. (3 or more: Work work work.) |
| attention | Question? Rocky need you. |
| dizzy | Bad bad bad. |
| celebrate | Good good good. Fist my bump. |
| sleep | Rocky sleep. You watch. |
| heart | All clear. (ours; Carl has no line for it) |

- His lines are longer than ours. At our 9vh the asking line wraps to three lines (checked in a mock), so with
  speech lines the label is 7vh, at most two lines, as wide as the canvas. The line below it ("1 asking · 2 in
  Ziggurat") stays ours.
- `[buddy] speech = false` keeps our short labels with the pixel animal. Default `true`.

## 6. What stays untouched

The right panel, the bars and how they are worked out, the feeds (`work`, `buddy`, the inbox key, the demo),
the 18 ASCII animals and your own `.toml` animals, `third-party/`, the geometry block, `tools/buddy-check.py`
(must still end with OK), and Carl's standalone tile as a tile of its own.

## 7. Files

- new `pixel/pixel-core.js`, `pixel/rocky-pixel.json` (generated, committed)
- changed `tools/rocky-sprite.template.html` (core moved out), `tools/rocky-sprite.mjs` (fills two markers,
  writes the JSON), `tiles/rocky-tile.html` (rebuilt), `tiles/buddy-tile.html` (pixel kind, mapping, label),
  `apply.py` (finds pixel animals), `README.md` and `examples/panel.toml` (the new species and `speech`).

## 8. Verification

1. `tools/buddy-check.py`: ends with OK. `tools/check-private.py`: clean.
2. Carl's tile: the recording comparison and the before / after sheet from section 2.
3. Buddy tile at 1385 x 877, all seven states, pixel Rocky beside today's ASCII animal (an own `.toml` animal)
   in the same states, with made-up sessions: sent as PNGs.
4. A wide and a narrow tile size, to see the whole-number scaling and that the left column never reaches the
   panel.
5. On the phone only after your yes: config backup, `species = "rocky-pixel"` in the panel config,
   `./apply --dry-run`, `./apply`, screenshots of Home in two moods. Undo: one line back, `./apply`.

Not checkable off the device: speed and smoothness on the phone's old WebView, and how
`image-rendering: pixelated` looks there (Carl's tile relies on it too; neither has been tried on a panel).

## 9. Open questions

1. With pixel Rocky, Carl's speech lines replace "Busy" / "Needs you" under the animal (default: yes)?
2. "All clear" (Ziggurat inbox empty) shows the quiet animation with the label "All clear." (default: yes)?
3. Merge Carl's PR #1 as it is first (merge commit), and our integration lands on top as a follow-up
   (default: yes; if not, this branch starts from his PR head instead)?
4. The name Rocky and the book lines stay in the public kit (Carl flagged it as a fan reference) (default: yes)?
5. Level and bar colour for pixel Rocky: his sandstone `#c28f58` (default), or keep the buddy's orange
   `#e8825a`?
