"""Keep DHCP, forwarding and local access independent of internet health."""

import re

from ..core.config import require
from ..system import active, channel, run
from .interfaces import activate, disconnect
from .routing import addresses, check_subnet


def choose_radio(c, keep_current=True):
    a = c.ap
    fallback = ("bg" if a.channel <= 13 else "a", a.channel)
    for dev in (c.primary.interface, c.secondary):
        if active(dev) not in ("", "--"):
            radio = channel(dev)
            require(radio, "Station channel unsupported. Use 1–13 or 36/40/44/48.")
            require(
                a.sync or radio == fallback, "Fixed AP channel conflicts with station."
            )
            return radio
    if keep_current and a.sync and active(a.interface) == a.uuid:
        return channel(a.interface) or fallback
    return fallback


def reconcile_ap(c, restart=False):
    a = c.ap
    if not a.enabled:
        disconnect(c, a)
        return
    radio = choose_radio(c, keep_current=not restart)
    if (
        not restart
        and active(a.interface) == a.uuid
        and channel(a.interface) == radio
        and a.gateway.split("/")[0] in addresses(a.interface)
    ):
        return
    check_subnet(c)
    if active(a.interface) == a.uuid:
        disconnect(c, a, False)
    activate(c, a, radio)
    require(
        a.gateway.split("/")[0] in addresses(a.interface),
        "AP did not receive its configured gateway.",
    )


def clients(c):
    a = c.ap
    if active(a.interface) != a.uuid:
        return []
    raw = run("iw", "dev", a.interface, "station", "dump")
    result = []
    for block in re.split(r"(?m)^Station ", raw)[1:]:
        signal = re.search(r"signal:\s*(-?\d+)", block)
        result.append(
            {"mac": block.split()[0], "signal_dbm": int(signal[1]) if signal else None}
        )
    return result


def status(c):
    a = c.ap
    up = active(a.interface) == a.uuid
    radio = channel(a.interface) if up else None
    return {
        "interface": a.interface,
        "ssid": a.ssid,
        "gateway": a.gateway,
        "enabled": a.enabled,
        "connected": up,
        "client_count": len(clients(c)) if up else 0,
        "channel": radio[1] if radio else None,
        "security": a.security,
    }
