// Stand-in for <M5StickCPlus.h>: the part of its display library that the buddy code draws with, on a PC.
//
// The firmware draws into `TFT_eSprite spr`, a 135x240 16-bit off-screen image, through a TFT_eSPI pointer.
// This file re-implements, following M5StickC-Plus src/utility/Sprite.cpp and In_eSPI.cpp line by line, the
// calls the buddy code makes: setCursor, setTextColor(fg, bg), setTextSize, print, fillRect. It is OUR reading
// of that library, not the library itself (which needs the ESP32 SDK to compile). What is copied:
//   - write(): UTF-8 decoding (a lead byte draws nothing and does not move the cursor), the built-in font 1
//     with 6x8 cells times the text size, and line wrap: a character that would cross the right edge moves to
//     x = 0 of the next text line (textwrapX is on by default and the firmware never turns it off).
//   - drawChar(): every character is drawn with its background (the whole 6x8 cell, scaled), clipped to the image.
//   - the font table itself is the library's own Fonts/glcdfont.c, compiled in unmodified.
// On top of that, every character written is recorded in `events`, for the comparison with our tile.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <vector>
#include "Arduino.h"
#include "glcdfont.c"        // the display library's 5x7 font: `font[]`, five column bytes per character

struct BuddyEvent {
  int32_t x, y;              // where the cell was drawn (top left), after any line wrap
  int32_t wantX, wantY;      // where the cursor was before a line wrap moved it
  uint16_t code, fg, bg;
  uint8_t size;
  bool wrapped;
};

class TFT_eSPI {
 public:
  int32_t cursor_x = 0, cursor_y = 0;
  uint16_t textcolor = 0xFFFF, textbgcolor = 0xFFFF;
  uint8_t textsize = 1, textfont = 1;
  bool textwrapX = true, textwrapY = false;
  int32_t _iwidth = 0, _iheight = 0;
  std::vector<uint16_t> _img;
  std::vector<BuddyEvent> events;
  uint8_t decoderState = 0;
  uint16_t decoderBuffer = 0;

  void setCursor(int16_t x, int16_t y) { cursor_x = x; cursor_y = y; }
  void setTextColor(uint16_t c) { textcolor = textbgcolor = c; }
  void setTextColor(uint16_t c, uint16_t b) { textcolor = c; textbgcolor = b; }
  void setTextSize(uint8_t s) { textsize = (s > 0) ? s : 1; }
  size_t print(const char* s) { size_t n = 0; while (*s) n += write((uint8_t)*s++); return n; }
  size_t print(char c) { return write((uint8_t)c); }

  void drawPixel(int32_t x, int32_t y, uint32_t color) {
    if (x < 0 || y < 0 || x >= _iwidth || y >= _iheight) return;
    _img[x + y * _iwidth] = (uint16_t)color;
  }
  void fillRect(int32_t x, int32_t y, int32_t w, int32_t h, uint32_t color) {
    if (x >= _iwidth || y >= _iheight) return;
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > _iwidth) w = _iwidth - x;
    if (y + h > _iheight) h = _iheight - y;
    if (w < 1 || h < 1) return;
    for (int32_t j = 0; j < h; j++) for (int32_t i = 0; i < w; i++) _img[x + i + (y + j) * _iwidth] = (uint16_t)color;
  }

  // In_eSPI.cpp TFT_eSPI::decodeUTF8(uint8_t)
  uint16_t decodeUTF8(uint8_t c) {
    if ((c & 0x80) == 0x00) { decoderState = 0; return (uint16_t)c; }
    if (decoderState == 0) {
      if ((c & 0xE0) == 0xC0) { decoderBuffer = ((c & 0x1F) << 6); decoderState = 1; return 0; }
      if ((c & 0xF0) == 0xE0) { decoderBuffer = ((c & 0x0F) << 12); decoderState = 2; return 0; }
      if ((c & 0xF8) == 0xF0) return (uint16_t)c;
    } else {
      if (decoderState == 2) { decoderBuffer |= ((c & 0x3F) << 6); decoderState--; return 0; }
      decoderBuffer |= (c & 0x3F); decoderState = 0; return decoderBuffer;
    }
    decoderState = 0;
    return (uint16_t)c;
  }

  // Sprite.cpp TFT_eSprite::write, the branch for the built-in font 1 (no free font is ever selected)
  size_t write(uint8_t utf8) {
    uint16_t uniCode = decodeUTF8(utf8);
    if (!uniCode) return 1;
    if (utf8 == '\r') return 1;
    if (uniCode == '\n') uniCode += 22;
    else if (uniCode < 32) return 1;
    uint16_t width = 6, height = 8;
    height = height * textsize;
    if (utf8 == '\n') { cursor_y += height; cursor_x = 0; return 1; }
    BuddyEvent e;
    e.wantX = cursor_x; e.wantY = cursor_y; e.wrapped = false;
    if (textwrapX && (cursor_x + width * textsize > _iwidth)) { cursor_y += height; cursor_x = 0; e.wrapped = true; }
    if (textwrapY && (cursor_y >= _iheight)) cursor_y = 0;
    e.x = cursor_x; e.y = cursor_y; e.code = uniCode; e.fg = textcolor; e.bg = textbgcolor; e.size = textsize;
    events.push_back(e);
    drawChar(cursor_x, cursor_y, uniCode, textcolor, textbgcolor, textsize);
    cursor_x += 6 * textsize;
    return 1;
  }

  // Sprite.cpp TFT_eSprite::drawChar, the 'classic' built-in font. Its three code paths (size 1 with
  // background; size 1 without; larger) paint the same pixels as this one loop.
  void drawChar(int32_t x, int32_t y, uint16_t c, uint32_t color, uint32_t bg, uint8_t size) {
    if ((x >= _iwidth) || (y >= _iheight) || ((x + 6 * size - 1) < 0) || ((y + 8 * size - 1) < 0)) return;
    if (c < 32) return;
    bool fillbg = (bg != color);
    for (int8_t i = 0; i < 6; i++) {
      uint8_t line = (i == 5 || (size_t)(c * 5 + i) >= sizeof(font)) ? 0 : font[c * 5 + i];
      for (int8_t j = 0; j < 8; j++) {
        if (line & 0x1) fillRect(x + i * size, y + j * size, size, size, color);
        else if (fillbg) fillRect(x + i * size, y + j * size, size, size, bg);
        line >>= 1;
      }
    }
  }
};

class TFT_eSprite : public TFT_eSPI {
 public:
  void createSprite(int16_t w, int16_t h) { _iwidth = w; _iheight = h; _img.assign((size_t)w * h, 0); }
};
