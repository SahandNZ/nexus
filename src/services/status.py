"""A readable service snapshot for unprivileged users and live root queries."""

import json
import shutil
import time

from .. import __version__
from ..core import state
from ..network import routing
from ..network.health import describe
from ..system import HEALTH, UNIT, maybe


def snapshot():
    try:
        data = json.loads(HEALTH.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    # A damaged or incompatible cache must not break the live monitor or SSH guard.
    if (
        type(data.get("timestamp", 0)) is not int
        or type(data.get("monitoring_interval", 0)) is not int
    ):
        return {}
    if not isinstance(data.get("ap", {}), dict):
        return {}
    links = data.get("uplinks", {})
    if not isinstance(links, dict) or not all(
        isinstance(link, dict) and isinstance(link.get("interface"), str)
        for link in links.values()
    ):
        return {}
    return data


def stale(report):
    """Allow two monitoring rounds for slow configurations and old snapshots."""
    checked = report.get("last_check", report.get("timestamp"))
    interval = report.get("monitoring_interval") or 0
    return checked is not None and not 0 <= time.time() - checked <= max(
        90, 2 * interval
    )


def uplinks(c=None, sample=None):
    c = c or state.read().config
    sample = snapshot() if sample is None else sample
    cached = {} if stale(sample) else sample.get("uplinks", {})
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
        "uplinks": uplinks(c, s),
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
        "monitoring_interval": s.get("monitoring_interval"),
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
