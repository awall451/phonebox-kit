#!/usr/bin/env python3
"""Feed the desk buddy: push its level and how well fed it is to the PhoneBox panel.

"Tokens feed the pet" is the idea of Anthropic's claude-desktop-buddy. Here the numbers come from the
claude-token-tracking-dashboard (https://github.com/awall451/claude-token-tracking-dashboard) running on this
computer, read-only: its stats.json at TOKEN_TRACKER_URL (default http://127.0.0.1:9420). Without that
tracker, do not install this feeder; the buddy then simply has no level and no fed bar.

  level  one level per million output tokens Claude has written, all time
  into   how far into the current level, 0 to 1
  fed    0 to 10: output tokens in the last 24 hours against a normal day. 10 = twice the 30-day daily average

Pushed as "buddy" with a time-to-live, so if this stops the tile hides the level and the fed bar
instead of showing old numbers. Standard library only.
"""
import json
import os
import sys
import urllib.parse
import urllib.request

PHONEBOX_URL = os.environ.get("PHONEBOX_URL", "http://127.0.0.1:8765").rstrip("/")
TRACKER_URL = os.environ.get("TOKEN_TRACKER_URL", "http://127.0.0.1:9420").rstrip("/")
TTL_SECONDS = 900          # the timer runs every 5 minutes
TOKENS_PER_LEVEL = 1_000_000
TIMEOUT = 10


def figures(stats):
    """The buddy's numbers from the tracker's stats. Separate from the network calls so it can be tested offline."""
    lifetime = int(stats["totals"]["output_tokens"])
    last24 = int(stats["rolling"]["24h"]["output_tokens"])
    days = sorted(stats.get("by_day", {}))[-31:-1]          # the 30 days before today
    normal = sum(int(stats["by_day"][d].get("output_tokens", 0)) for d in days) / len(days) if days else 0
    fed = 10 * last24 / (2 * normal) if normal else 0
    return {
        "level": lifetime // TOKENS_PER_LEVEL,
        "into": round((lifetime % TOKENS_PER_LEVEL) / TOKENS_PER_LEVEL, 3),
        "fed": max(0, min(10, round(fed))),
        "last24": last24,
    }


def main():
    try:
        with urllib.request.urlopen(f"{TRACKER_URL}/stats.json", timeout=TIMEOUT) as res:
            data = figures(json.load(res))
    except Exception as err:  # tracker down or its format changed: push nothing, the old value times out
        print(f"buddy-push: token tracker not readable ({err}); nothing pushed", file=sys.stderr)
        return 1
    req = urllib.request.Request(
        f"{PHONEBOX_URL}/api/push/{urllib.parse.quote('buddy')}?ttl={TTL_SECONDS}",
        data=json.dumps(data).encode("utf-8"), headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        res.read()
    print(f"buddy-push: level {data['level']} ({data['into']:.0%} into it), fed {data['fed']}/10")
    return 0


if __name__ == "__main__":
    sys.exit(main())
