#!/usr/bin/env python3
"""Keep the desk panel's playlist buttons in step with your Spotify playlists.

PhoneBox's own Spotify connection can control playback but is not allowed to read your playlist
list. This script signs in separately, read-only, with the same Spotify app (Client ID), lists
your playlists and what you played recently (albums and other playlists such as "This Is ..." too), and
writes one PhoneBox "playlist" button for each, most recently played first. The panel's Playlists
tile then shows them all; tapping one starts it through PhoneBox's own connection.

    spotify-playlists-sync.py login-url            print the Spotify sign-in link (step 1)
    spotify-playlists-sync.py finish '<address>'   finish sign-in with the address the browser landed on (step 2)
    spotify-playlists-sync.py sync                 read playlists and update the panel's buttons
    spotify-playlists-sync.py status               say whether it is signed in

Sign-in uses PKCE: no client secret. The browser is sent to http://127.0.0.1:8888/callback, which
does not need to load; copy that address and hand it to `finish`. Tokens are kept in
~/.config/desk-panel/ (mode 600). This script makes only GET requests to Spotify's API; spotify-devices.py,
which shares the sign-in, makes one kind of PUT (move playback to another device).

Standard library only.
"""
import base64
import calendar
import hashlib
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HOME = os.path.expanduser(os.environ.get("DESK_PANEL_HOME", "~/.config/desk-panel"))
PENDING = os.path.join(HOME, "spotify-pending.json")
TOKEN = os.path.join(HOME, "spotify-token.json")
HISTORY = os.path.join(HOME, "playlist-last-played.json")  # playlist uri -> when it was last heard (epoch seconds)
PHONEBOX_URL = os.environ.get("PHONEBOX_URL", "http://127.0.0.1:8765").rstrip("/")
REDIRECT_URI = "http://127.0.0.1:8888/callback"
# The last one is for spotify-devices.py (moving playback to another device); nothing in this file uses it.
SCOPES = ("playlist-read-private playlist-read-collaborative user-read-recently-played user-read-playback-state "
          "user-modify-playback-state")
BUTTON_PREFIX = "sp-"  # ids of the buttons this script owns; everything else in PhoneBox is left alone
TIMEOUT = 15


def save(path, data):
    os.makedirs(HOME, mode=0o700, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f)


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def phonebox(method, path, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(PHONEBOX_URL + path, data=data, method=method,
                                 headers={"content-type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        return json.load(res)


def client_id():
    cid = ((phonebox("GET", "/api/settings").get("controls") or {}).get("spotifyClientId") or "").strip()
    if not cid:
        sys.exit("No Spotify Client ID in PhoneBox yet (Settings > Spotify connection).")
    return cid


def token_request(fields):
    req = urllib.request.Request("https://accounts.spotify.com/api/token",
                                 data=urllib.parse.urlencode(fields).encode(), method="POST",
                                 headers={"content-type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            return json.load(res)
    except urllib.error.HTTPError as e:
        sys.exit(f"Spotify refused: {e.code} {e.read().decode('utf-8', 'replace')[:300]}")


def cmd_login_url():
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(24)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    save(PENDING, {"verifier": verifier, "state": state, "at": int(time.time())})
    print("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
        "client_id": client_id(), "response_type": "code", "redirect_uri": REDIRECT_URI,
        "code_challenge_method": "S256", "code_challenge": challenge, "scope": SCOPES, "state": state,
    }))


def cmd_finish(address):
    pending = load(PENDING) or sys.exit("No sign-in in progress. Run login-url first.")
    q = urllib.parse.parse_qs(urllib.parse.urlparse(address.strip()).query)
    if q.get("error"):
        sys.exit(f"Spotify said: {q['error'][0]}")
    if q.get("state", [""])[0] != pending["state"]:
        sys.exit("That address belongs to a different sign-in attempt. Run login-url again and use the new link.")
    tok = token_request({"grant_type": "authorization_code", "code": q.get("code", [""])[0],
                         "redirect_uri": REDIRECT_URI, "client_id": client_id(), "code_verifier": pending["verifier"]})
    tok["expires_at"] = int(time.time()) + int(tok.get("expires_in", 3600)) - 60
    save(TOKEN, tok)
    os.remove(PENDING)
    print("Signed in. Scopes:", tok.get("scope"))


def access_token():
    tok = load(TOKEN) or sys.exit("Not signed in. Run login-url, then finish.")
    if time.time() < tok.get("expires_at", 0):
        return tok["access_token"]
    new = token_request({"grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": client_id()})
    new.setdefault("refresh_token", tok["refresh_token"])  # Spotify may or may not rotate it
    new["expires_at"] = int(time.time()) + int(new.get("expires_in", 3600)) - 60
    save(TOKEN, new)
    return new["access_token"]


def spotify_get(url, token):
    req = urllib.request.Request(url, headers={"authorization": f"Bearer {token}"}, method="GET")
    with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
        body = res.read()
    return json.loads(body) if body.strip() else {}  # "nothing is playing" comes back empty


THIS_IS_PREFIX = "37i9dQZF1DZ06evO"  # ids of Spotify's "This Is <artist>" playlists start with this
MAX_EXTRA = 15                        # how many recently played things from outside your library get a button


def last_played(token):
    """What was heard recently and when: {uri: {"t": epoch seconds, "artists": {name: count}, "name": str or None}}.

    Covers playlists (yours or anyone's, including Spotify's own such as "This Is ...") and albums.
    Spotify has no list of recently played playlists. It does give the last 50 played tracks with the
    place each was played from, and what is playing now; both are folded into a small file so the order
    reaches back further than 50 tracks. Missing permission or a failed call just leaves the file as it is.
    """
    seen = load(HISTORY) or {}
    before = json.dumps(seen, sort_keys=True)

    def note(uri, when, artist):
        if not uri.startswith(("spotify:playlist:", "spotify:album:")):
            return
        e = seen.setdefault(uri, {"t": 0, "artists": {}, "name": None})
        if when > e["t"]:
            e["t"] = when
        if artist:
            e["artists"][artist] = e["artists"].get(artist, 0) + 1

    try:
        recent = spotify_get("https://api.spotify.com/v1/me/player/recently-played?limit=50", token)
        newest = max([e["t"] for e in seen.values()] or [0])
        for item in recent.get("items") or []:
            if not item.get("played_at"):
                continue
            when = calendar.timegm(time.strptime(item["played_at"][:19], "%Y-%m-%dT%H:%M:%S"))
            artists = (item.get("track") or {}).get("artists") or [{}]
            # count an artist only for plays not seen on an earlier run, so the tallies do not inflate
            note((item.get("context") or {}).get("uri") or "", when, artists[0].get("name") if when > newest else None)
        now = spotify_get("https://api.spotify.com/v1/me/player", token)
        if now.get("is_playing"):
            note((now.get("context") or {}).get("uri") or "", int(time.time()), None)
    except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
        print(f"play history not read ({getattr(e, 'code', None) or e}); keeping the order already known", file=sys.stderr)
    if json.dumps(seen, sort_keys=True) != before:
        save(HISTORY, seen)
    return seen


def name_for(uri, entry, token):
    """A label for something played that is not in your own playlist list. Looked up once, then remembered."""
    if entry.get("name"):
        return entry["name"]
    kind, ident = uri.split(":")[1], uri.split(":")[2]
    top = sorted(entry.get("artists", {}).items(), key=lambda kv: -kv[1])
    name = None
    if not entry.get("lookup_failed"):
        try:
            if kind == "album":
                a = spotify_get(f"https://api.spotify.com/v1/albums/{ident}", token)
                who = ((a.get("artists") or [{}])[0].get("name") or "").strip()
                name = (a.get("name") or "").strip() + (f" · {who}" if who else "")
            else:
                name = (spotify_get(f"https://api.spotify.com/v1/playlists/{ident}?fields=name", token).get("name") or "").strip()
        except (urllib.error.URLError, OSError, ValueError):
            entry["lookup_failed"] = True  # Spotify hides its own playlists from apps like this one; do not ask again
    if name:
        entry["name"] = name
        return name
    # No name from Spotify: work one out from what was played there. Not remembered, so it can improve.
    if kind == "playlist" and ident.startswith(THIS_IS_PREFIX) and top:
        return "This Is " + top[0][0]
    if top:
        return ("Album: " if kind == "album" else "Mix: ") + ", ".join(n for n, _ in top[:2])
    return "Recently played"


def my_playlists(token):
    out, url = [], "https://api.spotify.com/v1/me/playlists?limit=50"
    while url and len(out) < 500:
        page = spotify_get(url, token)
        for p in page.get("items") or []:
            if p and p.get("uri") and p.get("name"):
                out.append({"id": p["id"], "name": p["name"].strip(), "uri": p["uri"]})
        url = page.get("next")
    return out


def button_label(name):
    """A playlist name that fits a panel button: no emoji (the old phone draws many as empty boxes), at most 32 characters."""
    plain = "".join(ch for ch in name if ord(ch) < 0x2190 or 0x3000 <= ord(ch) < 0xD800 or 0xF900 <= ord(ch) < 0xFE00)
    plain = " ".join(plain.split()) or name.strip()
    return plain if len(plain) <= 32 else plain[:31].rstrip() + "…"


def cmd_sync():
    token = access_token()
    playlists = my_playlists(token)
    heard = last_played(token)
    mine_by_uri = {p["uri"]: p for p in playlists}

    # Recently played things first, newest on top: your own playlists, plus up to MAX_EXTRA playlists and
    # albums from outside your library ("This Is ..." and the like). Then the rest of your playlists in Spotify's order.
    entries, extra = [], 0
    for uri, e in sorted(heard.items(), key=lambda kv: -kv[1].get("t", 0)):
        if uri in mine_by_uri:
            entries.append(mine_by_uri[uri])
        elif extra < MAX_EXTRA:
            extra += 1
            kind, ident = uri.split(":")[1], uri.split(":")[2]
            entries.append({"id": ("al-" if kind == "album" else "") + ident, "name": name_for(uri, e, token), "uri": uri})
    save(HISTORY, heard)  # keeps any names just looked up
    entries += [p for p in playlists if p["uri"] not in heard]

    cfg = phonebox("GET", "/api/settings")
    controls = cfg.setdefault("controls", {})
    others = [a for a in (controls.get("actions") or []) if not str((a or {}).get("id", "")).startswith(BUTTON_PREFIX)]
    mine = [{"id": BUTTON_PREFIX + p["id"], "label": button_label(p["name"]), "kind": "playlist", "target": p["uri"], "enabled": True}
            for p in entries]
    # PhoneBox adds its own fields to saved buttons, so compare only what this script sets
    key = lambda a: (a.get("id"), a.get("label"), a.get("kind"), a.get("target"))
    have = [key(a) for a in (controls.get("actions") or []) if str((a or {}).get("id", "")).startswith(BUTTON_PREFIX)]
    if have == [key(a) for a in mine]:
        print(f"{len(mine)} buttons already up to date")  # no write: saving settings makes the panel redraw
        return
    controls["actions"] = others + mine
    phonebox("PUT", "/api/settings", cfg)
    print(f"{len(mine)} buttons written: {len(playlists)} playlists of yours, {extra} recent from elsewhere ({len(others)} other buttons untouched)")
    for p in entries[:12]:
        print("  -", p["name"])
    if len(entries) > 12:
        print(f"  … and {len(entries) - 12} more")


def cmd_status():
    tok = load(TOKEN)
    print("signed in, scopes: " + str(tok.get("scope")) if tok else "not signed in")


def main():
    args = sys.argv[1:]
    if args[:1] == ["login-url"]:
        cmd_login_url()
    elif args[:1] == ["finish"] and len(args) == 2:
        cmd_finish(args[1])
    elif args[:1] == ["sync"]:
        cmd_sync()
    elif args[:1] == ["status"]:
        cmd_status()
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main())
