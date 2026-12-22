"""Inspect legacy service identity before stopping any recognized service."""

from pathlib import Path

from ..core.config import require
from ..network.interfaces import index
from ..network.wireless import radio_id
from ..system import MOBILE, active, maybe, run

LEGACY = ("nexus-wan.service", "nexus-wifi.service")


def legacy_state():
    result = {}
    for unit in LEGACY:
        enabled = maybe("systemctl", "is-enabled", unit) == "enabled"
        running = maybe("systemctl", "is-active", unit) == "active"
        if enabled or running:
            expected = (
                "/etc/nexus-wan/wan.py" if "wan" in unit else "/etc/nexus-wifi/nexus.sh"
            )
            require(
                expected in run("systemctl", "cat", unit), "Unknown legacy unit " + unit
            )
            result[unit] = {"enabled": enabled, "running": running}
    return result


def pause(st):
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
        require(
            index(MOBILE).read_text() == idx and active(MOBILE) in ("", "--"),
            "Station changed during migration.",
        )
        run("iw", "dev", MOBILE, "del")
