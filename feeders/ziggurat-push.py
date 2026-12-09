#!/usr/bin/env python3
"""Push Ziggurat team status to the PhoneBox desk panel.

Ziggurat (https://github.com/awall451/ziggurat) runs teams of coding agents; this shows what they are doing and
what is waiting on you. Needs ZIGGURAT_URL (your console) and the console's token in ZIGGURAT_TOKEN_FILE
(default ~/.config/ziggurat/mcp-token).

Read-only towards Ziggurat. Per run it makes these GET requests to the console:

  /api/mcp/teams                    every team's state, waiting counts, cycles and spend (bearer token)
  /api/projects                     each team's accent colour (no login needed)
  /p/<id>/topology/__data.json      each team's latest agent tree, running or finished (no login needed)

It then POSTs to the local PhoneBox agent:

  zig          everything the custom "Ziggurat" tile draws: teams, totals, and the
               topology of each running team (see ziggurat-tile.html)
  zig-waiting  plain number of things waiting on the owner, for a stock "Pushed value" tile

Every value is pushed with a time-to-live, so if this script stops running the
panel shows "no data" instead of a stale number.

Standard library only. Run by phonebox-ziggurat.timer once a minute.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# Where your Ziggurat console answers, for example https://ziggurat.example.net. No default: set ZIGGURAT_URL.
ZIGGURAT_URL = os.environ.get("ZIGGURAT_URL", "").rstrip("/")
TOKEN_FILE = os.path.expanduser(os.environ.get("ZIGGURAT_TOKEN_FILE", "~/.config/ziggurat/mcp-token"))
PHONEBOX_URL = os.environ.get("PHONEBOX_URL", "http://127.0.0.1:8765").rstrip("/")
TTL_SECONDS = int(os.environ.get("PUSH_TTL_SECONDS", "300"))
TIMEOUT = 10
MAX_TOPOLOGY_NODES = 60

# What the console counts as waiting on the owner, with the words shown on the panel.
WAITING_WORDS = [
    ("escalations", "escalation", "escalations"),
    ("questions", "question", "questions"),
    ("messages", "message", "messages"),
    ("issues", "issue", "issues"),
    ("planDrafts", "plan draft", "plan drafts"),
    ("focusPaused", "focus paused", "focus paused"),
]


def get_json(path, token=None):
    headers = {"accept": "application/json"}
    if token:
        headers["authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"{ZIGGURAT_URL}{path}", headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return json.load(res)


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


def waiting_text(waiting):
    """'1 escalation · 3 messages' for one team, or '' when nothing waits."""
    parts = []
    for key, one, many in WAITING_WORDS:
        n = int(waiting.get(key) or 0)
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    return " · ".join(parts)


def waiting_count(waiting):
    return sum(int(waiting.get(key) or 0) for key, _, _ in WAITING_WORDS)


def unflatten(flat):
    """Rebuild the value from SvelteKit's __data.json encoding: a flat list where containers hold indexes."""
    memo = {}

    def go(i):
        if not isinstance(i, int) or i < 0:
            return None
        if i in memo:
            return memo[i]
        v = flat[i]
        if isinstance(v, dict):
            out = memo[i] = {}
            for k, x in v.items():
                out[k] = go(x)
            return out
        if isinstance(v, list):
            if v and isinstance(v[0], str):  # a tagged value such as ["Date", ...]; not needed here
                return None
            out = memo[i] = []
            for x in v:
                out.append(go(x))
            return out
        return v

    return go(0)


def short_model(model):
    for name in ("fable", "mythos", "opus", "sonnet", "haiku"):
        if name in (model or ""):
            return name
    return (model or "")[:12]


def fetch_topology(team_id):
    """The latest cycle's agent tree for one team (running or finished), trimmed to what the tile draws.

    This is the same data the console's own topology page loads. None if the team has no cycle recorded.
    """
    data = get_json(f"/p/{urllib.parse.quote(team_id)}/topology/__data.json")
    tree = None
    tiers = []
    for node in data.get("nodes") or []:
        if node and node.get("type") == "data":
            page = unflatten(node["data"])
            if not isinstance(page, dict):
                continue
            if page.get("tree"):
                tree = page["tree"]
            if isinstance(page.get("project"), dict) and page["project"].get("tiers"):
                tiers = [str(x)[:24] for x in page["project"]["tiers"][:3]]
    if not tree or not tree.get("nodes"):
        return None
    session = tree.get("session") or {}
    total = session.get("total") or {}
    nodes = []
    for n in (tree.get("nodes") or [])[:MAX_TOPOLOGY_NODES]:
        nodes.append({
            "id": n.get("id"),
            "p": n.get("parent"),
            "l": (n.get("label") or n.get("agentType") or "agent")[:28],
            "d": (n.get("description") or n.get("rawType") or "")[:48],
            "k": n.get("kind") or "",
            "s": n.get("status") or "",
            "m": short_model(n.get("model") or n.get("requestedModel")),
            "c": round(float(n.get("costUsd") or 0), 2),
        })
    return {
        "live": bool(session.get("live")),
        "tiers": tiers,
        "ended": session.get("ended"),
        "claudeVersion": session.get("claudeVersion"),
        "started": session.get("started"),
        "agents": session.get("agents") or len(nodes),
        "toolCalls": total.get("toolCalls") or 0,
        "costUsd": round(float(total.get("costUsd") or 0), 2),
        "byStatus": total.get("byStatus") or {},
        "nodes": nodes,
    }


def build(teams, accents):
    total = 0
    who = []
    out = []
    spend = 0.0
    cycles = merged = failed = 0

    for t in teams:
        waiting = t.get("waiting") or {}
        n = waiting_count(waiting)
        total += n
        if n:
            who.append(f"{t['name']} {n}")

        state = t.get("state") or "unknown"
        if not t.get("reachable", True):
            state = "unreachable"
        last24 = t.get("last24") or {}
        spend += float(last24.get("costUsd") or 0)
        cycles += int(last24.get("cycles") or 0)
        merged += int(last24.get("merged") or 0)
        failed += int(last24.get("failed") or 0)

        entry = {
            "id": t["id"],
            "name": t["name"],
            "accent": accents.get(t["id"]) or "#4fd8ff",
            "state": state,
            "today": t.get("today"),
            "cap": t.get("cap"),
            "waiting": n,
            "waitingText": waiting_text(waiting),
            "cost24": round(float(last24.get("costUsd") or 0), 2),
            "merged24": int(last24.get("merged") or 0),
            "cycles24": int(last24.get("cycles") or 0),
            "topology": None,
        }
        if state != "unreachable":
            try:
                entry["topology"] = fetch_topology(t["id"])
            except (OSError, urllib.error.URLError, KeyError, ValueError, TypeError) as e:
                print(f"topology read failed for {t['id']}: {getattr(e, 'reason', None) or e}", file=sys.stderr)
        out.append(entry)

    return {
        "at": int(time.time()),
        "total": total,
        "who": " · ".join(who),
        "spend24": round(spend, 2),
        "cycles24": cycles,
        "merged24": merged,
        "failed24": failed,
        "teams": out,
    }


def main():
    if not ZIGGURAT_URL:
        sys.exit("Set ZIGGURAT_URL to the address of your Ziggurat console.")
    try:
        with open(TOKEN_FILE, encoding="utf-8") as f:
            token = f.read().strip()
        teams = get_json("/api/mcp/teams", token)["teams"]
    except (OSError, urllib.error.URLError, KeyError, ValueError) as e:
        reason = getattr(e, "reason", None) or e
        print(f"ziggurat read failed: {reason}", file=sys.stderr)
        # Say so on the panel rather than leaving the last good number up.
        try:
            push("zig", {"at": int(time.time()), "error": f"Ziggurat not reachable: {reason}"[:120]})
            push("zig-waiting", {"value": "offline", "sub": f"Ziggurat: {reason}"[:80], "level": "error"})
        except OSError as pe:
            print(f"phonebox push failed: {pe}", file=sys.stderr)
        return 1

    accents = {}
    try:
        for p in get_json("/api/projects")["projects"]:
            accents[p["id"]] = p.get("accent")
    except (OSError, urllib.error.URLError, KeyError, ValueError) as e:
        print(f"accent colours not read: {getattr(e, 'reason', None) or e}", file=sys.stderr)

    data = build(teams, accents)
    try:
        push("zig", data)
        push("zig-waiting", {
            "value": data["total"],
            "sub": data["who"] or "nothing waiting",
            "level": "warn" if data["total"] else "ok",
        })
    except OSError as e:
        print(f"phonebox push failed: {e}", file=sys.stderr)
        return 1

    trees = [t["name"] + (" (live)" if t["topology"]["live"] else "") for t in data["teams"] if t["topology"]]
    print(f"pushed: {data['total']} waiting ({data['who'] or 'none'}), spend ${data['spend24']:.0f}, topology for {', '.join(trees) or 'no team'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
