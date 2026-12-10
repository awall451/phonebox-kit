#!/usr/bin/env python3
"""Play the buddy's moods on the panel, one after another, to look at the animations.

    buddy-demo.py                          all seven moods, 10 seconds each
    buddy-demo.py celebrate attention      only these
    buddy-demo.py idle:230 --seconds 6     a mood can start at a tick of its animation (5 ticks a second)

This is the one script here that shows something on a live panel that is not true: for those seconds the buddy
ignores your sessions. So the line under the animal reads "demo", every push has a short ttl, the tile times
the demo itself, and when the script ends (or is stopped) the buddy goes back to the real state by itself.
Standard library only.
"""
import json
import os
import sys
import time
import urllib.request

PHONEBOX_URL = os.environ.get("PHONEBOX_URL", "http://127.0.0.1:8765").rstrip("/")
MOODS = ["sleep", "idle", "busy", "attention", "celebrate", "dizzy", "heart"]


def main(argv):
    seconds, picks, i = 10, [], 1
    while i < len(argv):
        if argv[i] == "--seconds" and i + 1 < len(argv): seconds = int(argv[i + 1]); i += 2
        elif argv[i].startswith("--"): sys.exit(__doc__)
        else: picks.append(argv[i]); i += 1
    for n, pick in enumerate(picks or MOODS):
        mood, _, tick = pick.partition(":")
        if mood not in MOODS: sys.exit(f"buddy-demo: no mood '{mood}'; there are {', '.join(MOODS)}")
        body = {"id": f"{os.getpid()}-{n}-{int(time.time())}", "mood": mood, "seconds": seconds, "tick": int(tick or 1)}
        req = urllib.request.Request(f"{PHONEBOX_URL}/api/push/buddy-demo?ttl={seconds + 5}", data=json.dumps(body).encode(),
                                     method="POST", headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=10): pass
        print(mood, flush=True)
        time.sleep(seconds)


if __name__ == "__main__":
    main(sys.argv)
