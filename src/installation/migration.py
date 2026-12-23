"""Inspect legacy service identity before stopping any recognized service."""

import shlex
from pathlib import Path

from ..core.config import require
from ..network.interfaces import index
from ..network.wireless import radio_id
from ..system import MOBILE, active, maybe, run

LEGACY = {
    "nexus-wan.service": ("/etc/nexus-wan/wan.py", ("python3", "/usr/bin/python3")),
    "nexus-wifi.service": (
        "/etc/nexus-wifi/nexus.sh",
        ("bash", "/bin/bash", "/usr/bin/bash", "sh", "/bin/sh", "/usr/bin/sh"),
    ),
}


def start_command(text):
    """Recognize only simple service commands, including drop-in resets."""
    commands = []
    service = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            service = line == "[Service]"
        key, _, value = line.partition("=")
        if service and key.strip() == "ExecStart":
            if value.strip():
                commands.append(value)
            else:
                commands.clear()
    return shlex.split(commands[0]) if len(commands) == 1 else []


def verify_legacy(unit):
    expected, interpreters = LEGACY[unit]
    args = start_command(run("systemctl", "cat", unit))
    if args and args[0] in interpreters:
        args = args[1:]
        if args[:1] == ["-u"] and expected.endswith(".py"):
            args = args[1:]
    require(args[:1] == [expected], "Unknown legacy unit " + unit)


def legacy_state():
    result = {}
    for unit in LEGACY:
        enabled = maybe("systemctl", "is-enabled", unit) == "enabled"
        running = maybe("systemctl", "is-active", unit) == "active"
        if enabled or running:
            verify_legacy(unit)
            result[unit] = {"enabled": enabled, "running": running}
    return result


def pause(st):
    for unit in st.legacy:
        verify_legacy(unit)
    if st.temporary:
        remove_station(st.config.primary.interface, st.temporary)
    for name, info in st.legacy.items():
        if info["enabled"]:
            run("systemctl", "disable", name)
        if info["running"]:
            run("systemctl", "stop", name)
    if index(MOBILE).exists() and "nexus-wan.service" in st.legacy:
        remove_station(
            st.config.primary.interface, Path("/etc/nexus-wan/uuid").read_text().strip()
        )


def remove_station(primary, uid):
    phy = radio_id(primary)
    require(
        phy and phy == radio_id(MOBILE) and uid and active(MOBILE) == uid,
        "Unverified legacy station. Clean it up locally before migration.",
    )
    idx = index(MOBILE).read_text()
    run("nmcli", "dev", "disconnect", MOBILE)
    if index(MOBILE).exists():
        # A failed query cannot establish that the station is idle.
        current = run("nmcli", "-g", "GENERAL.CON-UUID", "dev", "show", MOBILE)
        require(
            index(MOBILE).read_text() == idx and current in ("", "--"),
            "Station changed during migration.",
        )
        run("iw", "dev", MOBILE, "del")
