// Stand-in for <Arduino.h>: only what src/stats.h and src/buddy.cpp need to compile on a PC.
#pragma once
#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <algorithm>
using std::min;
using std::max;
uint32_t millis();          // defined in ref_main.cpp: a clock the driver steps by hand
