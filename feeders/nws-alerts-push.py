#!/usr/bin/env python3
"""Push active National Weather Service alerts for one point to the PhoneBox desk panel.

One request to api.weather.gov (alerts/active?point=LAT,LON), then two pushed values:

  wx-alert   big tile: the most serious active alert and when it ends, or "No alerts"
  wx-alerts  list: every active alert, most serious first

This is a glance aid, not a warning system. It depends on this computer, the USB
cable and the internet all being up. If the lookup fails the tile says so; it never
shows "No alerts" unless the Weather Service actually answered with none.

Standard library only. Run by phonebox-nws.timer every two minutes.
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

# Where to ask about. No default: set NWS_LAT and NWS_LON (decimal degrees, United States only).
LAT = os.environ.get("NWS_LAT", "")
LON = os.environ.get("NWS_LON", "")
PLACE = os.environ.get("NWS_PLACE", "")
PHONEBOX_URL = os.environ.get("PHONEBOX_URL", "http://127.0.0.1:8765").rstrip("/")
TTL_SECONDS = int(os.environ.get("PUSH_TTL_SECONDS", "600"))
TIMEOUT = 15
# The page the panel jumps to when a new Warning starts; empty turns the jump off.
JUMP_PAGE = os.environ.get("NWS_JUMP_PAGE", "home")
STATE_FILE = os.path.expanduser(os.environ.get("NWS_STATE_FILE", "~/.local/state/phonebox-nws-seen.json"))
TEST_FILE = os.environ.get("NWS_TEST_FILE", "")

SEVERITY_RANK = {"Extreme": 0, "Severe": 1, "Moderate": 2, "Minor": 3}


def fetch_alerts():
    if TEST_FILE:  # a saved alerts response, for trying the panel without a real alert
        with open(TEST_FILE, encoding="utf-8") as f:
            return [x["properties"] for x in json.load(f)["features"]]
    url =f"https://api.weather.gov/alerts/active?point={LAT},{LON}"
    req = urllib.request.Request(
        url,
        # The Weather Service requires a User-Agent; a generic client name, no personal contact.
        headers={"user-agent": "desk-panel-alerts/1.0", "accept": "application/geo+json"},
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        data = json.load(res)
    return [f["properties"] for f in data["features"]]


def push(key, data):
    url = f"{PHONEBOX_URL}/api/push/{urllib.parse.quote(key)}?ttl={TTL_SECONDS}"
    req = urllib.request.Request(
        url,
        data=json.dumps(data).encode("utf-8"),
        headers={"content-type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        res.read()


def rank(alert):
    """Most serious first: any warning before any watch, tornado first within each, then by severity."""
    event = alert.get("event") or ""
    kind = 0 if "Warning" in event else 1 if "Watch" in event else 2
    return (kind, 0 if "Tornado" in event else 1, SEVERITY_RANK.get(alert.get("severity"), 4))


def level_of(alert):
    """Red means act now (a warning); amber means be ready (a watch, advisory or statement)."""
    return "error" if "Warning" in (alert.get("event") or "") else "warn"


def until(alert):
    """'until 9:00 PM' or 'until Mon 6:00 AM' in this computer's time zone, '' if unknown."""
    stamp = alert.get("ends") or alert.get("expires")
    if not stamp:
        return ""
    try:
        end = datetime.fromisoformat(stamp).astimezone()
    except ValueError:
        return ""
    now = datetime.now().astimezone()
    fmt = "%-I:%M %p" if end.date() == now.date() else "%a %-I:%M %p"
    return "until " + end.strftime(fmt)


def build(alerts):
    if not alerts:
        return (
            {"value": "No alerts", "sub": f"{PLACE} · Weather Service".lstrip(" ·"), "level": "ok"},
            {"items": [{"label": "No active alerts", "value": "clear", "level": "ok"}]},
        )
    alerts = sorted(alerts, key=rank)
    top = alerts[0]
    sub = until(top)
    if len(alerts) > 1:
        sub = f"{sub} · +{len(alerts) - 1} more".lstrip(" ·")
    headline = {"value": top.get("event") or "Alert", "sub": sub or PLACE, "level": level_of(top)}
    rows = [
        {"label": a.get("event") or "Alert", "value": until(a) or "active", "level": level_of(a)}
        for a in alerts
    ]
    return headline, {"items": rows}


def new_warnings(alerts):
    """Warnings not seen on an earlier run. Remembers only what is active now, so the file stays small."""
    active = sorted(a.get("id") or a.get("event") or "" for a in alerts if "Warning" in (a.get("event") or ""))
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            seen = set(json.load(f))
    except (OSError, ValueError):
        seen = set()
    fresh = [x for x in active if x not in seen]
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(active, f)
    except OSError as e:
        print(f"could not save seen warnings: {e}", file=sys.stderr)
    return fresh


def jump_to_page():
    """Bring the panel to the alerts page. It jumps once per new Warning, not on every run."""
    req = urllib.request.Request(f"{PHONEBOX_URL}/api/goto/{urllib.parse.quote(JUMP_PAGE)}", data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        res.read()


def main():
    if not TEST_FILE and not (LAT and LON):
        sys.exit("Set NWS_LAT and NWS_LON (decimal degrees) to the place you want alerts for.")
    try:
        alerts = fetch_alerts()
    except (OSError, urllib.error.URLError, KeyError, ValueError) as e:
        reason = getattr(e, "reason", None) or e
        print(f"weather service lookup failed: {reason}", file=sys.stderr)
        try:
            push("wx-alert", {"value": "Alerts unknown", "sub": "Weather Service not reachable", "level": "warn"})
            push("wx-alerts", {"items": [{"label": "Lookup failed, check another source", "value": "unknown", "level": "warn"}]})
        except OSError as pe:
            print(f"phonebox push failed: {pe}", file=sys.stderr)
        return 1

    headline, rows = build(alerts)
    try:
        push("wx-alert", headline)
        push("wx-alerts", rows)
    except OSError as e:
        print(f"phonebox push failed: {e}", file=sys.stderr)
        return 1

    jumped = ""
    if JUMP_PAGE and new_warnings(alerts):
        try:
            jump_to_page()
            jumped = f"; new Warning, panel sent to {JUMP_PAGE}"
        except OSError as e:
            print(f"phonebox page jump failed: {e}", file=sys.stderr)

    print(f"pushed: {headline['value']} ({headline['sub']}); {len(alerts)} active{jumped}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
