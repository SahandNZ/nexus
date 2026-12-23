"""Prefer a verified default without replacing unrelated routes."""

import ipaddress
import json
from contextlib import contextmanager

from ..core.config import gateway, require
from ..system import HEALTH, active, maybe, routes, run, trusted, write

MARKER = HEALTH.parent / "route.json"


def check_subnet(c):
    network = gateway(c.ap.gateway).network
    for row in json.loads(run("ip", "-j", "-4", "route", "show", "table", "main")):
        if row.get("dst", "default") == "default" or (
            row.get("dev") == c.ap.interface and active(c.ap.interface) == c.ap.uuid
        ):
            continue
        require(
            not ipaddress.ip_network(row["dst"], strict=False).overlaps(network),
            "Private subnet overlaps an existing route.",
        )


def lookup(target):
    rows = json.loads(maybe("ip", "-j", "-4", "route", "get", target) or "[]")
    return rows[0] if rows else {}


def addresses(dev, *, with_prefix=False):
    return [
        f"{a['local']}/{a['prefixlen']}"
        if with_prefix and "prefixlen" in a
        else a["local"]
        for r in json.loads(
            maybe("ip", "-j", "-4", "address", "show", "dev", dev) or "[]"
        )
        for a in r.get("addr_info", [])
        if a.get("scope") == "global"
    ]


def preferred(row):
    return str(row.get("protocol")) == "177" and row.get("metric") == 77


def default_for(dev, rr):
    return min(
        (
            r
            for r in rr
            if r.get("dev") == dev and r.get("gateway") and not preferred(r)
        ),
        key=lambda r: r.get("metric", 0),
        default={},
    )


def signature(row):
    if row.get("type") == "unreachable":
        return {"type": "unreachable"}
    return {"dev": row.get("dev"), "gateway": row.get("gateway")}


def owned(rr):
    if not MARKER.exists():
        return None
    trusted(MARKER, private=True)
    saved = json.loads(MARKER.read_text())
    return next(
        (signature(r) for r in rr if preferred(r) and signature(r) == saved), None
    )


def allowed(c, rr):
    devices = {u.interface for u in c.uplinks.values() if active(u.interface) == u.uuid}
    ours = owned(rr)
    for row in rr:
        if preferred(row) and signature(row) == ours:
            continue
        if row.get("dev") not in devices or row.get("metric") == 77:
            return False
    return True


def _change(action, sig):
    dest = (
        ["unreachable", "default"]
        if sig.get("type")
        else [
            "default",
            "via",
            str(ipaddress.IPv4Address(sig["gateway"])),
            "dev",
            sig["dev"],
        ]
    )
    run("ip", "-4", "route", action, *dest, "metric", "77", "proto", "177")


def set_route(new):
    old = owned(routes())
    if old == new:
        if old is None:
            MARKER.unlink(missing_ok=True)
        return
    if old:
        _change("del", old)
    if new:
        # 'add' is exclusive and cannot overwrite somebody else's default.
        _change("add", new)
        try:
            write(MARKER, json.dumps(new))
        except BaseException:
            _change("del", new)
            raise
    else:
        MARKER.unlink(missing_ok=True)


@contextmanager
def transaction():
    before = owned(routes())
    try:
        yield before
    except BaseException:
        set_route(before)
        raise


def assert_safe(c, rr=None, *, strict=False):
    if rr is None:
        rr = routes()
    require(
        allowed(c, rr),
        "Foreign default route or metric conflict. Check VPN and routing policy.",
    )
    if strict:
        require(
            all(preferred(r) or r.get("metric", 0) > 77 for r in rr),
            "Cannot enforce strict mode over a higher-priority route.",
        )


def apply(c, link, *, block=False):
    rr = routes()
    assert_safe(
        c, rr, strict=block or (c.routing.mode == "manual" and c.routing.strict)
    )
    if block:
        set_route({"type": "unreachable"})
        require(
            owned(routes()) == {"type": "unreachable"},
            "Strict route was not installed.",
        )
        return
    if not link:
        set_route(None)
        return
    require(
        active(link.interface) == link.uuid and addresses(link.interface),
        "Uplink has no active IPv4 address.",
    )
    row = default_for(link.interface, rr)
    require(row, "No DHCP gateway on selected interface.")
    # Leave NM in control if its own best metric already selects this link.
    defaults = [r for r in rr if not preferred(r)]
    native = min(defaults, key=lambda r: r.get("metric", 0))
    need = native.get("dev") != link.interface or any(
        r.get("dev") != link.interface and r.get("metric", 0) == native.get("metric", 0)
        for r in defaults
    )
    set_route(signature(row) if need else None)
    for target in c.monitoring.targets:
        actual = lookup(target)
        require(
            actual.get("dev") == link.interface
            and actual.get("gateway") == row["gateway"],
            "Effective route mismatch. Check VPN, metric and policy rules.",
        )


def selected(c):
    dev = lookup(c.monitoring.targets[0]).get("dev")
    return next(
        (
            n
            for n, u in c.uplinks.items()
            if dev == u.interface and active(dev) == u.uuid
        ),
        None,
    )
