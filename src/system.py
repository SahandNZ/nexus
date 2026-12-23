"""OS boundary. Only fixed executable names and argument lists are accepted."""

import json
import logging
import os
import re
import stat
import subprocess
import tempfile
from pathlib import Path

AP, MOBILE = "nxap0", "nxwan0"
DIR = Path("/etc/nexus-router")
STATE = DIR / "state.json"
UNIT = Path("/etc/systemd/system/nexus-router.service")
BIN = Path("/usr/local/bin/nexus")
KEYS = Path("/etc/NetworkManager/system-connections")
HEALTH = Path("/run/nexus-router/health.json")
SAFE_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"


def run(*args, check=True, timeout=70, cwd=None):
    logging.debug("Executing %s", args[0])
    try:
        p = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=cwd,
            env={"PATH": SAFE_PATH, "LC_ALL": "C", "LANG": "C"},
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{args[0]} timed out.") from None
    if p.returncode:
        if check:
            # Never echo subprocess arguments or arbitrary NM diagnostics.
            reason = next(
                (
                    x
                    for x in (
                        "Device or resource busy",
                        "No such device",
                        "Secrets were required",
                        "File exists",
                        "Network is unreachable",
                        "Not authorized",
                        "Connection activation failed",
                    )
                    if x.lower() in p.stderr.lower()
                ),
                "check device state and permissions",
            )
            raise RuntimeError(f"{args[0]} failed ({p.returncode}): {reason}")
        return ""
    # Connection labels and the last SSID in a scan can contain edge spaces.
    if args[0] == "nmcli":
        return p.stdout.removesuffix("\n")
    return p.stdout.strip()


def maybe(*args):
    return run(*args, check=False)


def trusted(path, *, directory=False, private=False):
    st = path.lstat()
    if (
        not (stat.S_ISDIR if directory else stat.S_ISREG)(st.st_mode)
        or st.st_uid != os.geteuid()
        or st.st_mode & (0o077 if private else 0o022)
    ):
        raise RuntimeError(f"Unsafe permissions or ownership on {path}.")


def write(path, content, mode=0o600):
    trusted(path.parent, directory=True)
    if path.is_symlink():
        raise RuntimeError("Refusing to write a symlink.")
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as f:
        tmp = Path(f.name)
        try:
            os.fchmod(f.fileno(), mode)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
            f.close()
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


def active(dev):
    return maybe("nmcli", "-g", "GENERAL.CON-UUID", "dev", "show", dev)


def channel(dev):
    m = re.search(r"channel (\d+) \((\d+) MHz\)", maybe("iw", "dev", dev, "info"))
    if not m:
        return None
    ch, freq = map(int, m.groups())
    if 1 <= ch <= 13 and freq == 2407 + 5 * ch:
        return "bg", ch
    if ch in (36, 40, 44, 48) and freq == 5000 + 5 * ch:
        return "a", ch
    return None


def routes():
    return json.loads(run("ip", "-j", "-4", "route", "show", "default"))
