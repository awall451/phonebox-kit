#!/usr/bin/env python3
"""Write the systemd user units for the feeders into ~/.config/systemd/user.

    install-units.py [--env FILE] [--from DIR]... [--only NAME]... [--dry-run]

The unit files next to this script are templates: @SRC@ becomes the folder the template's `systemd/` sits in,
and @ENV@ the env file given with --env (settings such as NWS_LAT; see examples/panel.env). Without --env the
EnvironmentFile line is left out. `--from DIR` adds a folder of templates of your own; a file there with the
same name as one here replaces it. `--only phonebox-nws` limits the run to units whose name starts with that.

It writes only files that differ, reloads systemd, and stops there: it does not enable or start anything.
First time, enable what you want, for example:

    systemctl --user enable --now phonebox-agent.service phonebox-nws.timer phonebox-spdevices.timer

Standard library only.
"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.expanduser("~/.config/systemd/user")


def main(argv):
    env, sources, only, dry, i = None, [HERE], [], False, 1
    while i < len(argv):
        a = argv[i]
        if a == "--dry-run": dry = True
        elif a in ("--env", "--from", "--only") and i + 1 < len(argv):
            i += 1
            if a == "--env": env = os.path.abspath(argv[i])
            elif a == "--from": sources.append(os.path.abspath(argv[i]))
            else: only.append(argv[i])
        else: sys.exit(__doc__)
        i += 1
    if env and not os.path.isfile(env):
        sys.exit(f"env file not found: {env}")
    units = {}
    for d in sources:                      # later folders win
        for name in sorted(os.listdir(d)):
            if name.endswith((".service", ".timer")) and (not only or any(name.startswith(o) for o in only)):
                units[name] = os.path.join(d, name)
    changed = 0
    for name, path in sorted(units.items()):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        text = text.replace("@SRC@", os.path.dirname(os.path.dirname(path)))
        lines = [l for l in text.splitlines() if env or "@ENV@" not in l]
        text = "\n".join(lines).replace("@ENV@", env or "") + "\n"
        dest = os.path.join(TARGET, name)
        try:
            with open(dest, encoding="utf-8") as f:
                old = f.read()
        except OSError:
            old = None
        if old == text:
            continue
        changed += 1
        print(("would write " if dry else "wrote ") + name + (" (new)" if old is None else ""))
        if dry and old is not None:
            a, b = old.splitlines(), text.splitlines()
            for l in a:
                if l not in b: print("   - " + l)
            for l in b:
                if l not in a: print("   + " + l)
        if not dry:
            os.makedirs(TARGET, exist_ok=True)
            with open(dest, "w", encoding="utf-8") as f:
                f.write(text)
    if not changed:
        print("all units already up to date")
    elif not dry:
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        print("systemd reloaded; nothing was enabled, started or restarted")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
