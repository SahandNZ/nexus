"""Lightweight interface-bound probes, independent of route selection."""

import ipaddress
import re
import statistics
from concurrent.futures import ThreadPoolExecutor

from ..core.config import gateway, usable_unicast
from ..policy import score
from ..system import active, channel, maybe, routes, run
from .routing import addresses, default_for, lookup, preferred
from .wireless import available


def probe(dev, target):
    try:
        text = run(
            "ping",
            "-4",
            "-n",
            "-I",
            dev,
            "-c",
            "1",
            "-W",
            "2",
            target,
            check=False,
            timeout=4,
        )
    except RuntimeError:
        # An expired subprocess deadline belongs to this probe alone.
        return None
    match = re.search(r"time[=<]([0-9.]+)", text)
    return float(match[1]) if match else None


def metrics(rows):
    samples = [x for row in rows for x in row if x is not None]
    total = sum(map(len, rows))
    return {
        "latency_ms": round(statistics.mean(samples), 2) if samples else None,
        "variation_ms": round(statistics.pstdev(samples), 2) if samples else None,
        "loss": round(1 - len(samples) / total, 4) if total else None,
        "score": round(score(rows), 2) if samples else None,
    }


def sample(c, u, pool, rr):
    dev = u.interface
    if active(dev) != u.uuid:
        return {}, None
    gw = default_for(dev, rr).get("gateway")
    local = addresses(dev, with_prefix=True)
    if not gw or not local:
        return {}, None
    networks = [ipaddress.IPv4Interface(addr).network for addr in local]
    if c.ap.enabled:
        networks.append(gateway(c.ap.gateway).network)
    targets = {}
    for target in c.monitoring.targets:
        ip = ipaddress.IPv4Address(target)
        if (
            target != gw
            and usable_unicast(ip)
            and all(ip not in net for net in networks)
        ):
            targets[target] = pool.submit(probe, dev, target)
    return targets, pool.submit(probe, dev, gw)


def measure(c, links):
    result = {}
    rr = routes()
    with ThreadPoolExecutor(16) as pool:
        jobs = {n: sample(c, u, pool, rr) for n, u in links.items() if u.enabled}
        for name, (probes, gateway_probe) in jobs.items():
            samples = [
                probes[ip].result() if ip in probes else None
                for ip in c.monitoring.targets
            ]
            result[name] = samples, gateway_probe.result() if gateway_probe else None
    return result


def describe(c, health=None, cache=None):
    health = health or {}
    cache = {} if cache is None else cache
    rr = routes()
    path = lookup(c.monitoring.targets[0])
    result = {}
    for name, u in c.uplinks.items():
        dev = u.interface
        up = active(dev) == u.uuid
        route = default_for(dev, rr) if up else {}
        wifi = u.kind == "wifi"
        options = available(c, u, cache) if wifi and not up else []
        radio = channel(dev) if up and wifi else None
        selected = up and path.get("dev") == dev
        effective = next(
            (row for row in rr if preferred(row) and row.get("dev") == dev), route
        )
        current = health.get(name, {}) if up and u.enabled else {}
        freq = (2407 if radio[0] == "bg" else 5000) + 5 * radio[1] if radio else None
        strength = (
            re.search(r"signal:\s*(-?\d+)", maybe("iw", "dev", dev, "link"))
            if up and wifi
            else None
        )
        result[name] = {
            "interface": dev,
            "kind": u.kind,
            "saved": True,
            "enabled": u.enabled,
            "priority": u.priority,
            "metered": u.metered,
            "available": up or bool(options),
            "connected": up,
            "active": selected,
            "ipv4": addresses(dev) if up else [],
            "gateway": route.get("gateway"),
            "metric": path.get("metric", effective.get("metric"))
            if selected
            else route.get("metric"),
            "default_metric": route.get("metric"),
            "channel": radio[1] if radio else None,
            "frequency_mhz": freq,
            "signal_dbm": int(strength[1]) if strength else None,
            **metrics([]),
            "healthy": None,
            "gateway_ms": None,
            **current,
        }
    return result
