"""Standalone WSL endpoints never need router provisioning or AP state."""

import json
import platform
import re
from pathlib import Path

from ..core.config import require
from ..system import trusted, write

FILE = Path("/var/lib/nexus-client/vpn.json")


def standalone():
    return "microsoft" in platform.release().lower()


def read():
    try:
        raw = json.loads(FILE.read_text())
    except FileNotFoundError:
        return {"package": False, "enabled": False}
    require(
        isinstance(raw, dict)
        and set(raw) == {"package", "enabled"}
        and all(type(v) is bool for v in raw.values()),
        "Invalid VPN client settings.",
    )
    return raw


def save(**changes):
    FILE.parent.mkdir(mode=0o755, exist_ok=True)
    trusted(FILE.parent, directory=True)
    # The CLI uses umask 077. Allow traversal to the two non-secret flags.
    FILE.parent.chmod(0o711)
    write(FILE, json.dumps(read() | changes) + "\n", 0o644)


def validate_name(name):
    require(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", name),
        "Use a lowercase hostname with letters, digits and interior hyphens.",
    )


def preflight():
    require(
        Path("/run/systemd/system").is_dir(),
        "Enable systemd in WSL2 and restart the distribution before setup.",
    )
    require(
        Path("/dev/net/tun").is_char_device(),
        "WSL2 needs /dev/net/tun. Check your kernel.",
    )
