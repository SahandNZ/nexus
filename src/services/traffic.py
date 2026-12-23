"""Read link counters locally. No extra probes or network changes."""

import json
import re
import time
from collections import deque
from typing import NamedTuple

from ..core.config import interface
from ..network.access_point import stations
from ..network.lan import neighbors
from ..system import routes, run
from . import resources
from .status import status


def counters():
    result = {}
    for item in json.loads(run("ip", "-j", "-s", "link", "show")):
        stats = item.get("stats64") or item.get("stats")
        if stats:
            result[item["ifname"]] = (
                item["ifindex"],
                stats["rx"]["bytes"],
                stats["tx"]["bytes"],
            )
    return result


def rates(previous, current, elapsed):
    """Treat an interface reset, reuse or first observation as an unknown rate."""
    if not previous or previous[0] != current[0] or elapsed <= 0:
        return None, None
    return tuple(
        (new - old) / elapsed if new >= old else None
        for old, new in zip(previous[1:], current[1:])
    )


class Quality(NamedTuple):
    rtt: float | None
    loss: float | None
    jitter: float | None
    signal: int | None


class Traffic:
    def __init__(self):
        # Prime the first interval while the network snapshot is collected.
        self.cpu = resources.cpu_ticks()
        self.previous: dict[str, tuple[int, int, int]] = {}
        self.profiles: dict[str, str | None] = {}
        self.when = 0.0
        self.egress = None
        self.history: deque[tuple[float | None, float | None]] = deque(maxlen=96)
        self.last_check = None
        self.previous_clients: dict = {}
        self.quality: dict[tuple[str, str], deque[Quality]] = {}

    def sample_quality(self, report):
        """Only advance health charts when the service publishes a new sample."""
        checked = report.get("last_check")
        if checked != self.last_check:
            current = {}
            for name, link in report["uplinks"].items():
                key = (name, link["interface"])
                series = self.quality.get(key, deque(maxlen=96))
                series.append(
                    Quality(
                        link.get("latency_ms"),
                        link.get("loss"),
                        link.get("variation_ms"),
                        link.get("signal_dbm"),
                    )
                )
                current[key] = series
            self.quality = current
            self.last_check = checked
        report["quality"] = {
            name: list(series) for (name, _), series in self.quality.items()
        }

    def sample_clients(self, report, links, elapsed):
        ap = report.get("ap") or {}
        dev = ap.get("interface")
        old, self.previous_clients = self.previous_clients, {}
        if not ap.get("connected") or not dev or not ap.get("gateway"):
            return None
        if ap["gateway"] not in (links.get(dev, {}).get("ipv4") or "").splitlines():
            return None
        try:
            rows = stations(interface(dev))
        except (OSError, RuntimeError, ValueError):
            return None
        if not rows:
            return []
        try:
            cache = neighbors(dev, ap["gateway"])
        except (OSError, RuntimeError, ValueError):
            cache = []
        addresses = {}
        for entry in cache:
            if entry["mac"] not in addresses or "REACHABLE" in entry["state"]:
                addresses[entry["mac"]] = entry["ipv4"]
        result = []
        for row in sorted(rows, key=lambda r: r["mac"]):
            mac = row["mac"]
            key = (dev, mac)
            before = old.get(key, {})
            if row.get("connected time", 0) < before.get("connected time", 0):
                before = {}
            self.previous_clients[key] = row
            client = dict(
                id=mac[-8:].upper(),
                ipv4=addresses.get(mac),
                signal=row.get("signal"),
                seconds=row.get("connected time"),
            )
            # The AP transmits the client's downloads and receives its uploads.
            for direction, counter in [("down", "tx bytes"), ("up", "rx bytes")]:
                value = row.get(counter)
                previous = before.get(counter)
                client[direction] = (
                    (value - previous) / elapsed
                    if previous is not None
                    and value is not None
                    and value >= previous
                    and elapsed > 0
                    else None
                )
                client[direction + "_total"] = value
            result.append(client)
        return result

    def read(self):
        report = status()
        defaults = routes()
        current = counters()
        ticks = resources.cpu_ticks()
        report["cpu"] = {
            name: resources.utilization(self.cpu.get(name), value)
            for name, value in ticks.items()
        }
        self.cpu = ticks
        report["memory"] = resources.memory()
        now = time.monotonic()
        traffic = []
        links = {link["device"]: link for link in report["links"]}
        # Switching Wi-Fi profiles can keep the same kernel interface and counters.
        profiles = {dev: info.get("profile") for dev, info in links.items()}
        previous = {
            dev: row
            for dev, row in self.previous.items()
            if self.profiles.get(dev) == profiles.get(dev)
        }
        ap = (report.get("ap") or {}).get("interface")
        if ap and current.get(ap, ())[:1] != previous.get(ap, ())[:1]:
            # A recreated AP can reuse both the interface name and station MACs.
            self.previous_clients.clear()
        report["clients"] = self.sample_clients(report, links, now - self.when)
        active = re.search(r"\bdev\s+(\S+)", report["path"])
        report["egress"] = active[1] if active else None
        for dev, data in current.items():
            if dev == "lo":
                continue
            rx, tx = rates(previous.get(dev), data, now - self.when)
            info = links.get(dev, {})
            traffic.append(
                {
                    "device": dev,
                    "ipv4": info.get("ipv4") or "—",
                    "state": info.get("state", "unknown"),
                    "rx": rx,
                    "tx": tx,
                    "received": data[1],
                    "sent": data[2],
                }
            )
        dev = report["egress"]
        if (
            not dev
            or dev != self.egress
            or current.get(dev, ())[:1] != previous.get(dev, ())[:1]
        ):
            self.history.clear()
        self.egress = dev
        for row in traffic:
            if row["device"] == dev:
                self.history.append((row["rx"], row["tx"]))
                break
        report["history"] = list(self.history)
        self.sample_quality(report)
        self.previous, self.profiles, self.when = current, profiles, now
        report["traffic"] = sorted(
            traffic,
            key=lambda item: (
                item["device"] != report["egress"],
                not item["state"].startswith("connected"),
                item["device"],
            ),
        )
        report["defaults"] = sorted(defaults, key=lambda r: r.get("metric", 0))
        return report
