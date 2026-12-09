#!/usr/bin/env python3
"""Make this computer's volume control drive Spotify's volume.

Why: the PhoneBox music tile's volume slider sets this computer's system volume. The music
itself plays on another device (a phone) through Spotify Connect, with the Spotify app here
acting as the remote. Spotify does relay its own volume to the playing device, so this service
copies every change of the system volume to Spotify:

    panel slider -> system volume (default output) -> playerctl -p spotify volume -> the phone

It waits for changes with `pactl subscribe` (no polling) and writes only when the value moved.
Mute counts as volume 0. If Spotify is not running, the change is skipped quietly.

Side effect: this computer's own speakers follow the same level. Stop the service to unlink:
    systemctl --user disable --now spotify-volume-link.service

Standard library only; needs pactl, wpctl and playerctl.
"""
import re
import subprocess
import sys
import time

PLAYER = "spotify"
MIN_GAP = 0.15  # seconds between writes while a slider is being dragged


def system_volume():
    """Default output volume as 0.0-1.0 (0.0 when muted), or None if it cannot be read."""
    try:
        out = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    m = re.search(r"Volume:\s*([0-9.]+)", out)
    if not m:
        return None
    if "MUTED" in out:
        return 0.0
    return max(0.0, min(1.0, float(m.group(1))))


def set_spotify(volume):
    try:
        r = subprocess.run(["playerctl", "-p", PLAYER, "volume", f"{volume:.2f}"],
                           capture_output=True, text=True, timeout=5)
        return r.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main():
    last = None
    last_write = 0.0

    def sync():
        nonlocal last, last_write
        v = system_volume()
        if v is None or (last is not None and abs(v - last) < 0.005):
            return
        wait = MIN_GAP - (time.monotonic() - last_write)
        if wait > 0:
            time.sleep(wait)
            v = system_volume()
            if v is None:
                return
        if set_spotify(v):
            last = v
            last_write = time.monotonic()
            print(f"spotify volume -> {round(v * 100)}%", flush=True)

    sync()  # start in step with the slider the panel shows
    while True:
        try:
            events = subprocess.Popen(["pactl", "subscribe"], stdout=subprocess.PIPE, text=True)
        except OSError as e:
            print(f"cannot run pactl: {e}", file=sys.stderr)
            return 1
        for line in events.stdout:
            if "on sink #" in line or "on server" in line:  # a volume or mute change, or a new default output
                sync()
        events.wait()
        time.sleep(2)  # the sound server went away; wait and listen again


if __name__ == "__main__":
    sys.exit(main())
