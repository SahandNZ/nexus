"""IPv4 LAN observations scoped to the Nexus shared interface and profile."""

import ipaddress
import json
import os
import re
import stat
import time
from pathlib import Path

from ..core.config import Config, gateway, require
from ..system import active, run
from .routing import addresses

LEASE_DIR = Path("/var/lib/NetworkManager")
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", re.I)


def status(c: Config) -> dict:
    a = c.ap
    local = gateway(a.gateway)
    up = active(a.interface) == a.uuid
    live = addresses(a.interface, with_prefix=True) if up else []
    method = run("nmcli", "-g", "ipv4.method", "con", "show", "uuid", a.uuid)
    return {
        "interface": a.interface,
        "profile_active": up,
        "gateway": a.gateway,
        "subnet": str(local.network),
        "ipv4": [addr.partition("/")[0] for addr in live],
        "gateway_assigned": str(local) in live,
        "ipv4_method": method,
        "dhcp_configured": method == "shared",
        "dns_forwarding_configured": method == "shared",
    }


def _client_ip(value, local):
    try:
        address = ipaddress.IPv4Address(value)
    except ValueError:
        return None
    if address not in local.network or address in (
        local.ip,
        local.network.network_address,
        local.network.broadcast_address,
    ):
        return None
    return str(address)


def clients(c: Config) -> list[dict]:
    """Show resolved neighbors, including stale cache entries with their state."""
    a = c.ap
    if active(a.interface) != a.uuid:
        return []
    return neighbors(a.interface, a.gateway)


def neighbors(dev, address):
    local = gateway(address)
    rows = json.loads(run("ip", "-j", "-4", "neigh", "show", "dev", dev))
    result = []
    for row in rows:
        if row.get("dev", dev) != dev:
            continue
        ip = _client_ip(row.get("dst"), local)
        mac = row.get("lladdr") or ""
        states = row.get("state") or []
        if isinstance(states, str):
            states = [states]
        if (
            not ip
            or not MAC.fullmatch(mac)
            or {"FAILED", "INCOMPLETE", "NOARP"}.intersection(states)
        ):
            continue
        result.append({"ipv4": ip, "mac": mac.lower(), "state": states})
    return result


def _leases(lines, local, now):
    result = []
    for line in lines:
        fields = line.split()
        if len(fields) < 4:
            continue
        expiry, mac, address, hostname = fields[:4]
        ip = _client_ip(address, local)
        if not ip or not MAC.fullmatch(mac) or not re.fullmatch(r"[0-9]{1,20}", expiry):
            continue
        expires = int(expiry)
        if expires and expires <= now:
            continue
        result.append(
            {
                "ipv4": ip,
                "mac": mac.lower(),
                "hostname": hostname
                if hostname != "*" and hostname.isprintable()
                else None,
                "expires_at": expires or None,
            }
        )
    return result


def dhcp(c: Config) -> dict:
    """Report shared-mode configuration separately from observed lease data."""
    info = status(c)
    info.update(leases_available=False, leases=[])
    if not (
        info["profile_active"] and info["dhcp_configured"] and info["gateway_assigned"]
    ):
        return info
    path = LEASE_DIR / f"dnsmasq-{c.ap.interface}.leases"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return info
    with os.fdopen(fd, "r", encoding="utf-8", errors="replace") as stream:
        require(
            stat.S_ISREG(os.fstat(fd).st_mode), "Expected a regular DHCP lease file."
        )
        info["leases"] = _leases(stream, gateway(c.ap.gateway), time.time())
        info["leases_available"] = True
    return info
