"""A readable service snapshot for unprivileged users and live root queries."""

import ipaddress
import json
import shutil
import time

from .. import __version__
from ..core import state
from ..network import routing
from ..network.health import describe
from ..system import HEALTH, UNIT, maybe


def _valid_link(link):
    if not isinstance(link, dict) or not isinstance(link.get("interface"), str):
        return False
    if any(type(link.get(key)) is not bool for key in ("enabled", "connected")):
        return False
    if link["connected"] and not {
        "ipv4",
        "gateway",
        "metric",
        "channel",
        "frequency_mhz",
        "signal_dbm",
        "loss",
        "latency_ms",
        "variation_ms",
        "score",
    }.issubset(link):
        return False
    if link.get("healthy") is not None and type(link["healthy"]) is not bool:
        return False
    addresses = link.get("ipv4", [])
    if not isinstance(addresses, list) or not all(
        isinstance(ip, str) for ip in addresses
    ):
        return False
    if link.get("gateway") is not None and not isinstance(link["gateway"], str):
        return False
    if link.get("signal_dbm") is not None and type(link["signal_dbm"]) is not int:
        return False
    for key in ("latency_ms", "variation_ms", "score", "loss", "gateway_ms"):
        value = link.get(key)
        if value is not None and not (
            type(value) in (int, float) and 0 <= value <= (1 if key == "loss" else 1e12)
        ):
            return False
    return True


def snapshot():
    try:
        data = json.loads(HEALTH.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    # A damaged or incompatible cache must not break the live monitor or SSH guard.
    # The text renderer converts Unix seconds to UTC through year 9999.
    checked = data.get("timestamp")
    interval = data.get("monitoring_interval", 5)
    if (
        type(checked) is not int
        or not 0 < checked <= 253_402_300_799
        or "last_check" in data
    ):
        return {}
    if type(interval) is not int or not 1 <= interval <= 300:
        return {}
    if "target" in data:
        try:
            if str(ipaddress.IPv4Address(data["target"])) != data["target"]:
                return {}
        except ValueError:
            return {}
    ap = data.get("ap", {})
    if not isinstance(ap, dict) or any(
        not isinstance(ap.get(k, ""), str) for k in ("interface", "gateway", "ssid")
    ):
        return {}
    for key in ("mode", "manual", "decision", "error", "last_failover", "active"):
        if data.get(key) is not None and not isinstance(data[key], str):
            return {}
    links = data.get("uplinks", {})
    if not isinstance(links, dict) or not all(map(_valid_link, links.values())):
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
