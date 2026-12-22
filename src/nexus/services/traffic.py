"""Read link counters locally. No extra probes or network changes."""

import json
import re
import time

from ..system import routes, run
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


class Traffic:
    def __init__(self):
        self.previous: dict[str, tuple[int, int, int]] = {}
        self.when = 0.0

    def read(self):
        report = status()
        defaults = routes()
        current = counters()
        now = time.monotonic()
        traffic = []
        links = {link["device"]: link for link in report["links"]}
        active = re.search(r"\bdev\s+(\S+)", report["path"])
        report["egress"] = active[1] if active else None
        for dev, data in current.items():
            if dev == "lo":
                continue
            rx, tx = rates(self.previous.get(dev), data, now - self.when)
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
        self.previous, self.when = current, now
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
