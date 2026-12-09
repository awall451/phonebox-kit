// Driver for the reference renderer: runs claude-desktop-buddy's own src/buddy.cpp and src/buddies/*.cpp,
// compiled unmodified, and reports what they draw. Ours; nothing here is upstream code.
//
//   ref events <scale 1|2> <ticks> [species]      one line per frame: every character drawn, in order
//   ref pixels <species> <state 0..6> <scale> <tick> [<tick> ...]     one binary PPM (135 x 240) per tick
//
// scale 2 is the device's home screen, scale 1 its "peek" (pet / info) screens; the firmware switches with
// buddySetPeek(). A frame is one buddyTick() call; the fake clock moves 200 ms per call, so call number k
// draws tick k, exactly as the firmware's own tick counter would (it never draws tick 0).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <M5StickCPlus.h>
#include "buddy.h"

TFT_eSprite spr;                       // the firmware's main.cpp: TFT_eSprite spr; spr.createSprite(135, 240)
static uint32_t fakeNow = 0;
uint32_t millis() { return fakeNow; }

static void start(uint8_t species, int scale) {
  buddyInit();                         // tick counter back to 0 (the stand-in storage has no saved species)
  buddySetSpeciesIdx(species);
  buddySetPeek(scale == 1);
  buddyInvalidate();
  fakeNow = 0;
}
static void step(uint8_t state) { spr.events.clear(); buddyTick(state); fakeNow += 200; }

// Characters that follow each other on one text line are written as one run: x,y,colour,size:hex codes.
// A character the display library wrapped to the next line starts a run marked W<x it was meant for>,<y>.
static void printFrame(const char* name, int state, int scale, uint32_t tick) {
  printf("%s %d %d %u", name, state, scale, tick);
  const BuddyEvent* prev = nullptr;
  for (const BuddyEvent& e : spr.events) {
    bool joins = prev && !e.wrapped && e.y == prev->y && e.x == prev->x + 6 * prev->size && e.fg == prev->fg
                 && e.bg == prev->bg && e.size == prev->size;
    if (!joins) {
      printf("|");
      if (e.wrapped) printf("W%d,%d,", e.wantX, e.wantY);
      printf("%d,%d,%04X,%04X,%d:", e.x, e.y, e.fg, e.bg, e.size);
    }
    printf("%02X", e.code);
    prev = &e;
  }
  printf("\n");
}

int main(int argc, char** argv) {
  spr.createSprite(135, 240);
  if (argc >= 4 && !strcmp(argv[1], "events")) {
    int scale = atoi(argv[2]); uint32_t ticks = (uint32_t)atoi(argv[3]);
    for (uint8_t s = 0; s < buddySpeciesCount(); s++) {
      buddySetSpeciesIdx(s);
      if (argc > 4 && strcmp(argv[4], buddySpeciesName())) continue;
      for (int st = 0; st < 7; st++) {
        start(s, scale);
        for (uint32_t t = 1; t <= ticks; t++) { step((uint8_t)st); printFrame(buddySpeciesName(), st, scale, t); }
      }
    }
    return 0;
  }
  if (argc >= 6 && !strcmp(argv[1], "pixels")) {
    buddySetSpecies(argv[2]);
    if (strcmp(buddySpeciesName(), argv[2])) { fprintf(stderr, "no species %s\n", argv[2]); return 2; }
    uint8_t s = buddySpeciesIdx(); int st = atoi(argv[3]), scale = atoi(argv[4]);
    for (int a = 5; a < argc; a++) {
      uint32_t want = (uint32_t)atoi(argv[a]);
      start(s, scale);
      std::fill(spr._img.begin(), spr._img.end(), 0);
      for (uint32_t t = 1; t <= want; t++) step((uint8_t)st);
      printf("P6\n135 240\n255\n");
      for (uint16_t v : spr._img) {
        unsigned char rgb[3] = { (unsigned char)(((v >> 11) & 31) * 255 / 31), (unsigned char)(((v >> 5) & 63) * 255 / 63),
                                 (unsigned char)((v & 31) * 255 / 31) };
        fwrite(rgb, 1, 3, stdout);
      }
    }
    return 0;
  }
  fprintf(stderr, "usage: ref events <scale> <ticks> [species] | ref pixels <species> <state> <scale> <tick>...\n");
  return 2;
}
