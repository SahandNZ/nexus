"""Reversible connection changes and manual route requests."""

import logging
from contextlib import contextmanager

from ..core import state
from ..core.config import require
from ..network import routing
from ..network.health import measure
from ..network.interfaces import activate, connection_radio, disconnect
from ..system import UNIT, active, channel, maybe
from .failover import choose


def running():
    return maybe("systemctl", "is-active", UNIT.name) == "active"


@contextmanager
def connect(c, u, cache, *, replace=False, temporary=False, dry_run=False):
    radio = connection_radio(c, u, cache)
    present = active(u.interface)
    if present == u.uuid:
        yield
        return
    old = next(
        (
            v
            for v in c.uplinks.values()
            if v.uuid == present and v.interface == u.interface and v.owned
        ),
        None,
    )
    require(
        present in ("", "--") or (replace and old),
        "Device busy. Only manual switching can replace another managed profile.",
    )
    old_radio = channel(u.interface) if old else None
    require(not old or old_radio, "Cannot preserve the current station channel.")
    if dry_run:
        yield
        return
    failed = True
    try:
        if old:
            disconnect(c, old, False)
        activate(c, u, radio)
        yield
        failed = False
    finally:
        if failed or temporary:
            try:
                if u.owned or active(u.interface) == u.uuid:
                    disconnect(c, u, not old)
            finally:
                # NetworkManager may time out after it has already detached the link.
                if old and active(old.interface) in ("", "--", old.uuid):
                    activate(c, old, old_radio)


def switch(name, strict=None, dry_run=False):
    with state.locked() as st:
        c = st.config
        u = c.get_link(name)
        require(u.enabled, "Uplink is disabled.")
        require(running(), "Start the router service first.")
        routing.assert_safe(c, strict=c.routing.strict if strict is None else strict)
        if dry_run:
            with connect(c, u, {}, replace=True, dry_run=True):
                return f"Would connect, probe and verify the IPv4 route through {name}."
        with routing.transaction(), connect(c, u, {}, replace=True):
            samples, _ = measure(c, {name: u})[name]
            require(
                any(x is not None for x in samples),
                "No internet replies on the requested uplink.",
            )
            c.routing.mode = "manual"
            c.routing.manual = name
            if strict is not None:
                c.routing.strict = strict
            routing.apply(c, u)
            state.save(st)
        return f"Selected {name} (manual, {'strict' if c.routing.strict else 'fallback enabled'})."


def auto(dry_run=False):
    with state.locked() as st:
        c = st.config
        if dry_run:
            return "Would resume automatic selection."
        c.routing.mode = "auto"
        c.routing.manual = ""
        if not running():
            state.save(st)
            return "Automatic selection saved for service startup."
        if not routing.allowed(c, routing.routes()):
            with routing.transaction():
                routing.set_route(None)
                state.save(st)
            return (
                "Automatic mode saved. Selection suspended by a foreign default or VPN."
            )
        samples = measure(c, c.uplinks)
        hist = {k: [v[0]] for k, v in samples.items()}
        name, _ = choose(c, hist, routing.selected(c))
        with routing.transaction():
            routing.apply(c, c.uplinks.get(name))
            state.save(st)
        return "Automatic selection enabled. Current uplink: " + (name or "unavailable")


def test_links(name=None, dry_run=False):
    with state.locked() as st:
        c = st.config
        links = {name: c.get_link(name)} if name is not None else c.uplinks
        if dry_run:
            return {
                n: {"would_probe": u.enabled, "interface": u.interface}
                for n, u in links.items()
            }
        report: dict[str, dict[str, object]] = {}
        for n, u in links.items():
            if not u.enabled:
                report[n] = {"healthy": None, "reason": "disabled"}
                continue
            try:
                require(
                    active(u.interface) == u.uuid or running(),
                    "Start the router before testing a disconnected uplink.",
                )
                with connect(c, u, {}, temporary=True):
                    samples, gw = measure(c, {n: u})[n]
                    report[n] = {
                        "healthy": any(v is not None for v in samples),
                        "gateway_ms": gw,
                        "targets_ms": dict(zip(c.monitoring.targets, samples)),
                    }
            except RuntimeError as exc:
                logging.debug("Probe skipped: %s", exc)
                report[n] = {"healthy": False, "reason": str(exc)}
        return report
