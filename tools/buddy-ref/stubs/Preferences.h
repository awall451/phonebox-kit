// Stand-in for the ESP32 <Preferences.h> (flash storage). Nothing is stored: every read returns the default the
// caller passes, as on a device that has never saved anything. src/stats.h compiles against this unmodified;
// src/buddy.cpp only uses its species index load / save.
#pragma once
#include <stdint.h>
#include <stddef.h>
class Preferences {
 public:
  bool begin(const char*, bool = false) { return true; }
  void end() {}
  uint32_t getUInt(const char*, uint32_t d = 0) { return d; }
  uint16_t getUShort(const char*, uint16_t d = 0) { return d; }
  uint8_t getUChar(const char*, uint8_t d = 0) { return d; }
  bool getBool(const char*, bool d = false) { return d; }
  size_t getBytes(const char*, void*, size_t) { return 0; }
  size_t getString(const char*, char*, size_t) { return 0; }
  size_t putUInt(const char*, uint32_t) { return 4; }
  size_t putUShort(const char*, uint16_t) { return 2; }
  size_t putUChar(const char*, uint8_t) { return 1; }
  size_t putBool(const char*, bool) { return 1; }
  size_t putBytes(const char*, const void*, size_t n) { return n; }
  size_t putString(const char*, const char*) { return 0; }
};
