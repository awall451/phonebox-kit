// Runs the buddy tile's own positioning code (the lines between BUDDY-GEOMETRY-BEGIN and BUDDY-GEOMETRY-END in
// tiles/buddy-tile.html) with the translated animals, and prints every character drawn in the same format as
// the reference renderer (ref_main.cpp), so the two can be compared line by line.
//
//   node tile_trace.js <buddy-tile.html> <species.json> <scale 1|2> <ticks> [species]
'use strict';
var fs = require('fs');
var tile = fs.readFileSync(process.argv[2], 'utf8'), all = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
var scale = +process.argv[4], ticks = +process.argv[5], only = process.argv[6];
var a = tile.indexOf('BUDDY-GEOMETRY-BEGIN'), b = tile.indexOf('// BUDDY-GEOMETRY-END');
if (a < 0 || b < a) throw new Error('geometry markers not found in the tile');
var block = tile.slice(tile.indexOf('\n', a), b);
var events = [];
function cell(ch, x, y, color) { events.push([x, y, color, ch.charCodeAt(0)]); }
var env = new Function('cell', block +
  '\nreturn { scale: function (s) { SCALE = s; }, states: function (js) { return eval("(" + js + ")"); } };')(cell);
env.scale(scale);
var STATES = ['sleep', 'idle', 'busy', 'attention', 'celebrate', 'dizzy', 'heart'];
function hex(n, w) { var s = n.toString(16).toUpperCase(); while (s.length < w) s = '0' + s; return s; }
// the firmware's SPECIES_TABLE order does not matter here: the comparison matches frames by name
var out = [];
Object.keys(all).sort().forEach(function (name) {
  if (only && only !== name) return;
  var st = env.states(all[name].js);
  for (var s = 0; s < 7; s++) for (var t = 1; t <= ticks; t++) {
    events.length = 0;
    st[STATES[s]](t);
    var line = name + ' ' + s + ' ' + scale + ' ' + t, prev = null;
    for (var i = 0; i < events.length; i++) {
      var e = events[i];
      if (!(prev && e[1] === prev[1] && e[0] === prev[0] + 6 * scale && e[2] === prev[2]))
        line += '|' + e[0] + ',' + e[1] + ',' + hex(e[2], 4) + ',0000,' + scale + ':';
      line += hex(e[3], 2);
      prev = e;
    }
    out.push(line);
    if (out.length >= 2000) { fs.writeSync(1, out.join('\n') + '\n'); out = []; }
  }
});
if (out.length) fs.writeSync(1, out.join('\n') + '\n');
