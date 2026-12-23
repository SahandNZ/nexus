"""systemd reconciliation loop. Reload policy under the same lock as the CLI."""

import json
import logging
import time
from collections import deque
from copy import deepcopy

from .core import state
from .core.config import require
from .network import access_point, routing
from .network.health import describe, measure, metrics
from .network.interfaces import disconnect
from .services.failover import choose, window
from .services.switching import connect
from .system import HEALTH, active, write


def reconcile(c, cache):
    # When offline, try a station before choosing a fallback AP channel.
    def stations():
        for name, u in sorted(
            c.uplinks.items(),
            key=lambda item: (item[0] != c.routing.manual, item[1].priority),
        ):
            if not u.enabled or not u.owned:
                continue
            current = active(u.interface)
            pinned = name == c.routing.manual
            if current == u.uuid or current not in ("", "--") and not pinned:
                continue
            if c.routing.strict and c.routing.mode == "manual" and not pinned:
                continue
            try:
                with routing.transaction(), connect(c, u, cache, replace=pinned):
                    if pinned:
                        samples, _ = measure(c, {name: u})[name]
                        require(
                            any(x is not None for x in samples),
                            "Pinned station has no internet replies.",
                        )
                    logging.info("Connected station %s", name)
            except (OSError, RuntimeError) as exc:
                logging.info("Cannot connect %s: %s", name, exc)

    offline = active(c.primary.interface) in ("", "--")
    if offline:
        stations()
    try:
        access_point.reconcile_ap(c)
    except (OSError, RuntimeError) as exc:
        logging.warning("AP reconciliation failed: %s", exc)
    if not offline:
        stations()


class Monitor:
    def __init__(self):
        self.config = None
        self.history = {}
        self.retry = 0
        self.reason = None
        self.last = None

    def _reload_history(self, c):
        previous = self.config
        previous_links = {}
        if (
            previous is not None
            and previous.monitoring.targets == c.monitoring.targets
            and previous.monitoring.interval == c.monitoring.interval
        ):
            previous_links = previous.uplinks
        history = {}
        for name, link in c.uplinks.items():
            if not link.enabled:
                continue
            old = previous_links.get(name)
            same_link = old and (old.uuid, old.interface, old.ssid) == (
                link.uuid,
                link.interface,
                link.ssid,
            )
            samples = self.history.get(name, ()) if same_link else ()
            history[name] = deque(samples, maxlen=window(c))
        self.history = history
        self.config = deepcopy(c)

    def tick(self, c, now):
        if self.config != c:
            self._reload_history(c)
            self.retry = 0
            logging.getLogger().setLevel(c.log_level)
        cache: dict = {}
        if now >= self.retry:
            reconcile(c, cache)
            self.retry = now + c.monitoring.discovery_interval
        health = {}
        for n, (samples, gateway) in measure(c, c.uplinks).items():
            rows = self.history[n]
            rows.append(samples)
            health[n] = {
                **metrics(rows),
                "healthy": any(x is not None for x in samples),
                "gateway_ms": gateway,
            }
        before = routing.selected(c)
        selected, reason = choose(c, self.history, before)
        error = None
        try:
            if not routing.allowed(c, routing.routes()):
                routing.set_route(None)
                reason = "foreign default or VPN; selection suspended"
            else:
                with routing.transaction():
                    routing.apply(
                        c,
                        c.uplinks.get(selected),
                        block=c.routing.mode == "manual"
                        and c.routing.strict
                        and not selected,
                    )
        except (OSError, RuntimeError) as exc:
            error = str(exc)
            logging.warning("Selection failed: %s", exc)
        after = routing.selected(c)
        if after != before or self.last and self.last != after:
            previous = self.last or before
            self.reason = reason
            logging.info(
                "IPv4 %s -> %s (%s), average RTT %s -> %s ms",
                previous,
                after,
                reason,
                health.get(previous, {}).get("latency_ms"),
                health.get(after, {}).get("latency_ms"),
            )
        self.last = after
        try:
            ap = access_point.status(c)
        except (OSError, RuntimeError):
            ap = {
                "interface": c.ap.interface,
                "connected": active(c.ap.interface) == c.ap.uuid,
                "gateway": c.ap.gateway,
                "client_count": None,
            }
        return {
            "vpn_enabled": c.vpn.enabled,
            "vpn_subnet_router": c.vpn.subnet_router,
            "target": c.monitoring.targets[0],
            "timestamp": int(time.time()),
            "monitoring_interval": c.monitoring.interval,
            "mode": c.routing.mode,
            "manual": c.routing.manual or None,
            "strict": c.routing.strict,
            "active": after,
            "decision": reason,
            "last_failover": self.reason,
            "error": error,
            "ap": ap,
            "uplinks": describe(c, health, cache),
            "scores": {n: d["score"] for n, d in health.items()},
        }


def monitor():
    worker = Monitor()
    for _ in range(15):
        primary = state.read().config.primary
        if active(primary.interface) == primary.uuid:
            break
        time.sleep(2)
    while True:
        start = time.monotonic()
        interval = 5
        try:
            with state.locked() as st:
                interval = st.config.monitoring.interval
                report = worker.tick(st.config, start)
                write(HEALTH, json.dumps(report, allow_nan=False), 0o644)
        except (RuntimeError, ValueError, OSError) as exc:
            logging.warning("Health cycle failed: %s", exc)
        time.sleep(max(0.5, interval - time.monotonic() + start))


def stop():
    with state.locked() as st:
        c = st.config
        try:
            routing.set_route(None)
        finally:
            for u in [*(u for u in c.uplinks.values() if u.owned), c.ap]:
                try:
                    disconnect(c, u)
                except (OSError, RuntimeError) as exc:
                    logging.warning("Could not disconnect %s: %s", u.interface, exc)
