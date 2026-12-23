"""Keep DHCP, forwarding and local access independent of internet health."""

import re

from ..core.config import gateway, require
from ..system import active, channel, run
from .interfaces import activate, disconnect
from .routing import addresses, check_subnet


def choose_radio(c, keep_current=True):
    a = c.ap
    fallback = a.radio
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
    expected = str(gateway(a.gateway))
    radio = choose_radio(c, keep_current=not restart)
    if (
        not restart
        and active(a.interface) == a.uuid
        and channel(a.interface) == radio
        and expected in addresses(a.interface, with_prefix=True)
    ):
        return
    check_subnet(c)
    if active(a.interface) == a.uuid:
        disconnect(c, a, False)
    activate(c, a, radio)
    require(
        expected in addresses(a.interface, with_prefix=True),
        "AP did not receive its configured gateway.",
    )


def stations(dev):
    raw = run("iw", "dev", dev, "station", "dump")
    result = []
    for block in re.split(r"(?m)^Station ", raw)[1:]:
        mac = re.match(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}\b", block, re.I)
        if not mac or re.search(r"(?m)^\s*associated:\s*no\b", block):
            continue
        stats = dict(
            re.findall(
                r"(?m)^\s*(signal|rx bytes|tx bytes|connected time):\s*(-?\d+)", block
            )
        )
        result.append(
            {
                "mac": mac[0].lower(),
                **{name: int(value) for name, value in stats.items()},
            }
        )
    return result


def clients(c):
    a = c.ap
    if active(a.interface) != a.uuid:
        return []
    return [
        {"mac": s["mac"], "signal_dbm": s.get("signal")} for s in stations(a.interface)
    ]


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
