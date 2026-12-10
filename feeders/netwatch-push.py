#!/usr/bin/env python3
"""Watch this computer's network quality and push it to the PhoneBox panel for tiles/netwatch-tile.html.

    netwatch-push.py              run until stopped, pushing every few seconds (phonebox-netwatch.service)
    netwatch-push.py --dry-run [N]  watch for N seconds (default 20), print what would be pushed, push nothing

It answers "is the network slow right now, and where": no speed test, so it costs next to no bandwidth.

- Pings three places once a second each: the router (the default gateway), the first hop past it (usually
  the modem or the ISP), and a far address on the internet. The nearest one that goes bad is where the
  trouble is: router bad = wifi or the home network, only the hop and beyond = the ISP, only the far one =
  further out.
- On wifi, reads the link from `iw`: signal, bit rates, and how often frames had to be sent again.
- Reads how much this computer is sending and receiving, from /proc/net/dev. That is use, not capacity: a
  slow line and an idle one both look low, so it is shown beside the pings, not instead of them.
- Notes each bad spell (start, end, where, worst loss and latency) in a log file, so "when did it happen"
  has an answer after the tile has moved on.

Settings, all optional, from the environment (see examples/panel.env):

  NETWATCH_GATEWAY   the router to ping; default: the default gateway, looked up again every minute
  NETWATCH_HOP       the hop past the router: an address, "off", or empty to find it with a TTL-limited
                     ping (NETWATCH_HOP_TTL, default 2)
  NETWATCH_INTERNET  the far address; default 1.1.1.1
  NETWATCH_IFACE     the interface to read; default: the one the default route uses
  NETWATCH_KEY       the push key; default "netwatch"
  NETWATCH_LOG       the log of bad spells; default ~/.local/state/phonebox-netwatch.jsonl

Linux only. Needs `ping` (iputils) and, for the wifi part, `iw`; without `iw` the wifi part is left out.
Standard library only.
"""
import collections
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

PHONEBOX_URL = os.environ.get("PHONEBOX_URL", "http://127.0.0.1:8765").rstrip("/")
KEY = os.environ.get("NETWATCH_KEY", "netwatch")
GATEWAY = os.environ.get("NETWATCH_GATEWAY", "").strip()
HOP = os.environ.get("NETWATCH_HOP", "").strip()
HOP_TTL = int(os.environ.get("NETWATCH_HOP_TTL", "2"))
INTERNET = os.environ.get("NETWATCH_INTERNET", "").strip() or "1.1.1.1"
IFACE = os.environ.get("NETWATCH_IFACE", "").strip()
LOG = os.path.expanduser(os.environ.get("NETWATCH_LOG", "") or "~/.local/state/phonebox-netwatch.jsonl")

STEP = 5            # seconds per point on the tile's graph, and between pushes
HISTORY = 72        # points kept: six minutes
WINDOW = 30         # seconds the levels are judged over
TTL = 30            # seconds a push lives; a dead feeder shows as missing data within half a minute
EPISODE_KEEP = 24 * 3600

# (warn, bad) for the 95th-percentile latency in ms, per place; loss is judged the same everywhere.
LATENCY = {"router": (30, 100), "hop": (50, 150), "internet": (80, 200)}
LOSS = (2, 10)      # percent
SIGNAL = (-67, -75)  # dBm: weaker than the first is fair, weaker than the second is poor
NAMES = {"router": "Router", "hop": "ISP", "internet": "Internet"}

REPLY = re.compile(r"icmp_seq=(\d+) .*time=([\d.]+) ms")
NO_ANSWER = re.compile(r"no answer yet for icmp_seq=(\d+)")
TTL_EXCEEDED = re.compile(r"From ([0-9a-fA-F:.]+)(?: \(([0-9a-fA-F:.]+)\))?.*[Tt]ime to live exceeded")


def run(args, timeout=5):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


# ---------------------------------------------------------------- where to ping

def default_route():
    """(interface, gateway address) of the IPv4 default route, from /proc/net/route; (None, None) if none."""
    try:
        with open("/proc/net/route", encoding="ascii") as f:
            next(f)
            for line in f:
                p = line.split()
                if len(p) > 3 and p[1] == "00000000" and int(p[3], 16) & 2:
                    g = int(p[2], 16)
                    return p[0], ".".join(str((g >> s) & 255) for s in (0, 8, 16, 24))
    except (OSError, ValueError, StopIteration):
        pass
    return None, None


def find_hop(gateway):
    """The first address past the router that answers pings of its own, or None.

    Hops are found with TTL-limited pings towards the far address. Many ISP routers report themselves that
    way but ignore pings sent to them, so up to four hops are tried, starting at NETWATCH_HOP_TTL."""
    for ttl in range(HOP_TTL, HOP_TTL + 4):
        m = TTL_EXCEEDED.search(run(["ping", "-n", "-c", "1", "-W", "2", "-t", str(ttl), INTERNET]))
        if not m:
            continue
        addr = m.group(2) or m.group(1)
        if addr != gateway and REPLY.search(run(["ping", "-n", "-c", "3", "-i", "0.3", "-W", "1", addr])):
            return addr
    return None


class Pinger:
    """One `ping` running all the time against one address; keeps (time, ms or None for lost) per reply."""

    def __init__(self, kind):
        self.kind, self.host, self.proc = kind, None, None
        self.samples = collections.deque(maxlen=WINDOW * 4)
        self.lock = threading.Lock()
        self.thread = None

    def target(self, host):
        if host == self.host:
            return
        self.stop()
        self.host = host
        with self.lock:
            self.samples.clear()
        if host:
            self.thread = threading.Thread(target=self._loop, args=(host,), daemon=True)
            self.thread.start()

    def stop(self):
        self.host = None
        p, self.proc = self.proc, None
        if p and p.poll() is None:
            p.terminate()

    def _add(self, ms):
        with self.lock:
            self.samples.append((time.time(), ms))

    def _loop(self, host):
        while self.host == host:
            try:
                self.proc = subprocess.Popen(["ping", "-n", "-O", "-i", "1", "-W", "1", host],
                                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            except OSError as e:
                print(f"cannot run ping: {e}", file=sys.stderr)
                return
            for line in self.proc.stdout:
                if self.host != host:
                    break
                m = REPLY.search(line)
                if m:
                    self._add(float(m.group(2)))
                elif NO_ANSWER.search(line):
                    self._add(None)
            # ping ended: network unreachable, address gone, or we were told to stop. Count the gap as lost.
            if self.host == host:
                self._add(None)
                time.sleep(1)

    def since(self, t):
        with self.lock:
            return [ms for (at, ms) in self.samples if at >= t]


# ---------------------------------------------------------------- the link itself

def wifi_link(iface):
    """Station counters and rates from `iw`, or None when the interface is not wifi or iw is missing."""
    if not iface or not shutil.which("iw") or not os.path.isdir(f"/sys/class/net/{iface}/wireless"):
        return None
    out = run(["iw", "dev", iface, "station", "dump"])
    if not out.strip():
        return {"iface": iface, "connected": False}

    def num(label):
        m = re.search(r"^\s*" + re.escape(label) + r":\s*(-?[\d.]+)", out, re.M)
        return float(m.group(1)) if m else None

    link = run(["iw", "dev", iface, "link"])
    ssid = re.search(r"^\s*SSID: (.*)$", link, re.M)
    freq = re.search(r"^\s*freq: ([\d.]+)", link, re.M)
    return {"iface": iface, "connected": True,
            "ssid": ssid.group(1).strip() if ssid else None,
            "freq": float(freq.group(1)) if freq else None,
            "signal": num("signal avg") if num("signal avg") is not None else num("signal"),
            "tx_rate": num("tx bitrate"), "rx_rate": num("rx bitrate"),
            "tx_packets": num("tx packets"), "tx_retries": num("tx retries"),
            "tx_failed": num("tx failed"), "beacon_loss": num("beacon loss")}


def counters(iface):
    """(received, sent) bytes so far on the interface, from /proc/net/dev."""
    try:
        with open("/proc/net/dev", encoding="ascii") as f:
            for line in f:
                name, _, rest = line.partition(":")
                if name.strip() == iface:
                    p = rest.split()
                    return int(p[0]), int(p[8])
    except (OSError, ValueError, IndexError):
        pass
    return None


# ---------------------------------------------------------------- judging

def level(value, limits, lower_is_worse=False):
    if value is None:
        return None
    warn, bad = limits
    if lower_is_worse:
        return "bad" if value < bad else "warn" if value < warn else "ok"
    return "bad" if value >= bad else "warn" if value >= warn else "ok"


def worst(*levels):
    for l in ("bad", "warn", "ok"):
        if l in levels:
            return l
    return None


def p95(values):
    s = sorted(values)
    return s[min(len(s) - 1, int(round(0.95 * (len(s) - 1))))]


def summarise(samples, kind):
    """Median, 95th percentile and loss over the window, and their level; None with too few samples."""
    if len(samples) < 3:
        return None
    got = [ms for ms in samples if ms is not None]
    loss = round(100 * (len(samples) - len(got)) / len(samples))
    s = {"loss": loss, "ms": round(statistics.median(got), 1) if got else None,
         "p95": round(p95(got), 1) if got else None}
    s["level"] = "bad" if not got else worst(level(s["p95"], LATENCY[kind]), level(loss, LOSS))
    return s


def end_of(places):
    """The farthest place that answered: it stands for the whole path."""
    return places.get("internet") or places.get("hop") or places.get("router")


def lossy(s):
    return s["ms"] is None or s["loss"] >= LOSS[0]


def slow(s, kind):
    return s["ms"] is None or level(s["p95"], LATENCY[kind]) != "ok"


def verdict(places, wired):
    """How the whole path is doing, and where the trouble starts.

    The far address is the whole path, so its level is the verdict's level. The trouble is put at the nearest
    place that has the same kind of problem as the far one: loss if the far one loses pings, else latency.
    A nearer place's own loss counts only while the far one loses pings too: routers, ISP ones most of all,
    drop pings addressed to themselves when busy while the traffic through them is fine. Such a place keeps
    its loss figure but is marked `loss_counts: False`, and its level then comes from its latency alone."""
    if not places:
        return {"level": "bad", "where": "", "text": "No network"}
    end = end_of(places)
    path_lossy = lossy(end)
    for kind, s in places.items():
        s["loss_counts"] = s is end or path_lossy
        if not s["loss_counts"] and s["ms"] is not None:
            s["level"] = level(s["p95"], LATENCY[kind])
    if end["level"] == "ok":
        return {"level": "ok", "where": "", "text": "All good"}
    for kind in ("router", "hop", "internet"):
        s = places.get(kind)
        if not s or not (lossy(s) if path_lossy else slow(s, kind)):
            continue
        where = ("Home network" if wired else "Wifi") if kind == "router" else NAMES[kind]
        what = "down" if s["ms"] is None else f"{s['loss']}% loss" if path_lossy else f"slow, {s['p95']:.0f} ms"
        return {"level": end["level"], "where": where, "text": f"{where} {what}"}
    return {"level": end["level"], "where": "", "text": "Network slow"}


# ---------------------------------------------------------------- bad spells

class Episodes:
    """Spells of two or more steps in a row that were not well; each is logged when it ends."""

    def __init__(self):
        self.done = collections.deque(maxlen=20)
        self.open, self.bad_run, self.good_run = None, 0, 0
        try:
            with open(LOG, encoding="utf-8") as f:
                for line in f.readlines()[-20:]:
                    self.done.append(json.loads(line))
        except (OSError, ValueError):
            pass

    def step(self, now, v, places):
        notwell = v["level"] != "ok"
        self.bad_run, self.good_run = (self.bad_run + 1, 0) if notwell else (0, self.good_run + 1)
        if notwell and self.open is None and self.bad_run >= 2:
            self.open = {"start": int(now - STEP), "end": None, "where": v["where"], "loss": 0, "p95": 0}
        if self.open is not None:
            if notwell:
                end = end_of(places)  # the whole path: what traffic actually saw
                if end:
                    self.open["loss"] = max(self.open["loss"], end["loss"])
                    self.open["p95"] = max(self.open["p95"], round(end["p95"] or 0))
            elif self.good_run >= 2:
                self.open["end"] = int(now - STEP)
                self._log(self.open)
                self.done.append(self.open)
                self.open = None

    def _log(self, ep):
        try:
            os.makedirs(os.path.dirname(LOG), exist_ok=True)
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(ep) + "\n")
        except OSError as e:
            print(f"could not log bad spell: {e}", file=sys.stderr)

    def recent(self, now):
        eps = [e for e in self.done if now - (e.get("end") or now) < EPISODE_KEEP]
        if self.open:
            eps.append(self.open)
        return eps[-5:][::-1]


# ---------------------------------------------------------------- main loop

def push(data):
    url = f"{PHONEBOX_URL}/api/push/{urllib.parse.quote(KEY)}?ttl={TTL}"
    req = urllib.request.Request(url, data=json.dumps(data, separators=(",", ":")).encode("utf-8"),
                                 headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=5) as res:
        res.read()


class Watch:
    def __init__(self):
        self.pingers = {k: Pinger(k) for k in ("router", "hop", "internet")}
        self.hist = {k: collections.deque(maxlen=HISTORY) for k in self.pingers}
        self.lost = {k: collections.deque(maxlen=HISTORY) for k in self.pingers}
        self.rx = collections.deque(maxlen=HISTORY)
        self.tx = collections.deque(maxlen=HISTORY)
        self.iface = self.gateway = None
        self.last_count = self.last_wifi = None
        self.wifi_names = {}
        self.next_route = self.next_hop = 0
        self.episodes = Episodes()

    def targets(self, now):
        if now >= self.next_route:
            iface, gw = default_route()
            self.iface = IFACE or iface
            if (GATEWAY or gw) != self.gateway:
                self.gateway = GATEWAY or gw
                self.next_hop = 0  # the router changed (roamed to another network): look for the hop again
            self.pingers["router"].target(self.gateway)
            self.pingers["internet"].target(INTERNET if self.gateway else None)
            self.next_route = now + 60
        if now >= self.next_hop:
            if HOP.lower() == "off":
                host = None
            elif HOP:
                host = HOP
            else:
                host = find_hop(self.gateway) if self.gateway else None
            self.pingers["hop"].target(host)
            self.next_hop = now + (600 if host or not self.gateway else 60)

    def step(self, now):
        self.targets(now)
        places, hosts = {}, {}
        for kind, p in self.pingers.items():
            recent = p.since(now - STEP)
            got = [ms for ms in recent if ms is not None]
            self.hist[kind].append(round(statistics.median(got), 1) if got else None)
            self.lost[kind].append(round(100 * (len(recent) - len(got)) / len(recent)) if recent else 0)
            if not p.host:
                continue
            s = summarise(p.since(now - WINDOW), kind)
            if s:
                places[kind], hosts[kind] = s, p.host

        wifi = self.wifi_part()
        rate = self.rate_part()
        v = verdict(places, wired=wifi is None)  # also marks whose loss counts
        hops = [dict(s, kind=kind, name=NAMES[kind], host=hosts[kind],
                     hist=list(self.hist[kind]), lost=list(self.lost[kind])) for kind, s in places.items()]
        if wifi and wifi.get("connected") is False:
            v = {"level": "bad", "where": "Wifi", "text": "Wifi not connected"}
        self.episodes.step(now, v, places)
        return {"v": 1, "at": int(now), "step": STEP, "verdict": v, "hops": hops,
                "wifi": wifi, "rate": rate, "episodes": self.episodes.recent(now)}

    def wifi_part(self):
        w = wifi_link(self.iface)
        if not w or not w["connected"]:
            self.last_wifi = None
            return w and {"iface": w["iface"], "connected": False}
        prev, self.last_wifi = self.last_wifi, w
        retry = None
        if prev and w["tx_packets"] is not None and prev["tx_packets"] is not None:
            sent = w["tx_packets"] - prev["tx_packets"]
            again = (w["tx_retries"] or 0) - (prev["tx_retries"] or 0) + (w["tx_failed"] or 0) - (prev["tx_failed"] or 0)
            if sent >= 20:  # too few frames say nothing
                retry = round(100 * max(0, again) / sent, 1)
        beacons = None
        if prev and w["beacon_loss"] is not None and prev["beacon_loss"] is not None:
            beacons = int(w["beacon_loss"] - prev["beacon_loss"])
        band = None if not w["freq"] else "6 GHz" if w["freq"] > 5925 else "5 GHz" if w["freq"] > 4900 else "2.4 GHz"
        return {"iface": w["iface"], "connected": True, "ssid": w["ssid"], "band": band,
                "signal": w["signal"], "tx": w["tx_rate"], "rx": w["rx_rate"], "retry": retry,
                "beacon_loss": beacons, "level": level(w["signal"], SIGNAL, lower_is_worse=True)}

    def rate_part(self):
        c = counters(self.iface) if self.iface else None
        prev, self.last_count = self.last_count, (time.time(), c) if c else None
        if not c or not prev:
            self.rx.append(None); self.tx.append(None)
            return None
        dt = max(0.5, time.time() - prev[0])
        rx, tx = max(0, (c[0] - prev[1][0]) / dt), max(0, (c[1] - prev[1][1]) / dt)
        self.rx.append(round(rx)); self.tx.append(round(tx))
        return {"iface": self.iface, "rx": round(rx), "tx": round(tx), "hrx": list(self.rx), "htx": list(self.tx)}

    def stop(self):
        for p in self.pingers.values():
            p.stop()


def main(argv):
    dry = "--dry-run" in argv
    if any(a not in ("--dry-run",) and not a.isdigit() for a in argv[1:]):
        sys.exit(__doc__)
    if not shutil.which("ping"):
        sys.exit("ping not found (install iputils)")
    seconds = next((int(a) for a in argv[1:] if a.isdigit()), 20)
    w = Watch()
    w.targets(time.time())
    next_at = time.time() + STEP
    failing = False
    try:
        while True:
            time.sleep(max(0, next_at - time.time()))
            now = time.time()
            next_at += STEP
            if next_at < now:          # suspended or stalled: start the clock again instead of catching up
                next_at = now + STEP
            data = w.step(now)
            if dry:
                seconds -= STEP
                if seconds <= 0:
                    print(json.dumps(data, indent=1))
                    return 0
                continue
            try:
                push(data)
                if failing:
                    print("pushing again")
                failing = False
            except (OSError, urllib.error.URLError) as e:
                if not failing:
                    print(f"phonebox push failed, will keep trying: {getattr(e, 'reason', e)}", file=sys.stderr)
                failing = True
    except KeyboardInterrupt:
        return 0
    finally:
        w.stop()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
