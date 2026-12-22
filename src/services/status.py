"""A readable service snapshot for unprivileged users and live root queries."""

import json
import shutil

from .. import __version__
from ..core import state
from ..network import routing
from ..network.health import describe
from ..system import HEALTH, UNIT, maybe


def snapshot():
    try:
        data = json.loads(HEALTH.read_text())
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, PermissionError, ValueError):
        return {}


def uplinks(c=None):
    c = c or state.read().config
    cached = snapshot().get("uplinks", {})
    keys = ("latency_ms", "variation_ms", "loss", "score", "healthy", "gateway_ms")
    health = {
        n: {k: item.get(k) for k in keys}
        for n, item in cached.items()
        if n in c.uplinks and item.get("interface") == c.uplinks[n].interface
    }
    return describe(c, health)


def uplink_status():
    c = state.read().config
    s = snapshot()
    return {
        "mode": c.routing.mode,
        "manual": c.routing.manual or None,
        "strict": c.routing.strict,
        "active": routing.selected(c),
        "last_check": s.get("timestamp"),
        "decision": s.get("decision"),
        "last_failover": s.get("last_failover"),
        "error": s.get("error"),
        "uplinks": uplinks(c),
    }


def status():
    if not all(shutil.which(t) for t in ("systemctl", "ip", "nmcli")):
        raise RuntimeError("Missing system tools. Try nexus router doctor.")
    s = snapshot()
    report = {
        "version": __version__,
        "service": maybe("systemctl", "is-active", UNIT.name)
        or "inactive or unavailable",
        "boot": maybe("systemctl", "is-enabled", UNIT.name) or "not enabled",
        "mode": s.get("mode"),
        "manual": s.get("manual"),
        "strict": s.get("strict"),
        "active": s.get("active"),
        "ap": s.get("ap", {}),
        "last_check": s.get("timestamp"),
        "last_failover": s.get("last_failover"),
        "decision": s.get("decision"),
        "error": s.get("error"),
        "links": [],
        "uplinks": s.get("uplinks", {}),
        "health": {"scores": s.get("scores", {}), "timestamp": s.get("timestamp")},
    }
    for line in maybe(
        "nmcli", "-t", "-e", "no", "-f", "DEVICE,STATE,CONNECTION", "dev"
    ).splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3:
            dev, connection, profile = parts
            report["links"].append(
                dict(
                    device=dev,
                    state=connection,
                    profile=profile,
                    ipv4=maybe("nmcli", "-g", "IP4.ADDRESS", "dev", "show", dev),
                )
            )
    report["path"] = maybe(
        "ip", "-4", "route", "get", s.get("target", "1.1.1.1")
    ).split("\n")[0]
    return report
