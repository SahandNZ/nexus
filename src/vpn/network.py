"""Read-only checks on the AP, forwarding path and WAN."""

import ipaddress
import json
import re

from ..core.config import gateway, require
from ..system import active, run


def read(*args):
    try:
        return run(*args, timeout=5)
    except (OSError, RuntimeError):
        return None


def rows(*args):
    try:
        data = json.loads(read("ip", "-j", *args) or "null")
        if isinstance(data, list) and all(isinstance(row, dict) for row in data):
            return data
    except ValueError:
        pass
    return None


def lan(ap):
    net = gateway(ap["gateway"]).network
    require(
        any(
            net.subnet_of(ipaddress.ip_network(block))
            for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
        ),
        "Only a private Nexus AP subnet can be advertised.",
    )
    return net


def conflicts(ap):
    net = lan(ap)
    table = rows("-4", "route", "show", "table", "all")
    if table is None:
        return None
    found = []
    for row in table:
        dst = row.get("dst", "default")
        if (
            dst == "default"
            or row.get("table") in ("local", 255)
            or row.get("type") == "broadcast"
        ):
            continue
        route = ipaddress.ip_network(dst, strict=False)
        if route.overlaps(net) and not (
            row.get("dev") == ap["interface"]
            and route == net
            and not row.get("gateway")
        ):
            found.append(dst + " via " + str(row.get("dev", "unknown")))
    return found


def forwarding():
    return {"1": True, "0": False}.get(read("sysctl", "-n", "net.ipv4.ip_forward"))


def firewall():
    rules = read("nft", "list", "ruleset")
    legacy = read("iptables", "-S", "FORWARD")
    if rules is None and legacy is None:
        return None
    if legacy and re.search(r"-[PA] FORWARD .*?(DROP|REJECT)", legacy):
        return False
    if rules and re.search(
        r"hook forward[^}]*?(?:policy drop|\b(?:drop|reject)\b)", rules, re.S
    ):
        return False
    return True if rules is not None and legacy is not None else None


def guard(c):
    ap = vars(c.ap)
    net = lan(ap)
    require(
        c.vpn.advertise_lan and c.ap.enabled and active(c.ap.interface) == c.ap.uuid,
        "Enable the configured Nexus AP and vpn.advertise_lan first.",
    )
    addresses = rows("-4", "addr", "show", "dev", c.ap.interface)
    require(
        addresses
        and any(
            f"{a.get('local')}/{a.get('prefixlen')}" == c.ap.gateway
            for a in addresses[0].get("addr_info", [])
        ),
        "Live AP address does not match Nexus.",
    )
    require(
        conflicts(ap) == [], "Cannot rule out overlapping WAN, VPN or container routes."
    )
    require(forwarding(), "Check NetworkManager shared IPv4 forwarding.")
    require(
        firewall() is not False,
        "Forwarding restrictions detected. LAN was not advertised. Check nftables and iptables FORWARD rules for tailscale0 to the AP. Peer access is independent. Run nexus vpn peers.",
    )
    return str(net)


def wan():
    routes = rows("-4", "route", "get", "1.1.1.1")
    return routes[0].get("dev") if routes else None
