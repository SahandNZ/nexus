"""Conservative checks run before sudo can discard SSH_CONNECTION."""

import ipaddress
import json
import os

from ..core.config import require
from ..system import maybe


def ingress():
    parts = os.environ.get("SSH_CONNECTION", "").split()
    if not parts:
        return None
    require(len(parts) == 4, "Cannot determine SSH ingress. Use a local console.")
    ip = ipaddress.ip_address(parts[2].split("%")[0])
    rows = json.loads(maybe("ip", "-j", "address", "show") or "[]")
    matches = [
        r["ifname"]
        for r in rows
        if any(
            ipaddress.ip_address(a["local"]) == ip
            for a in r.get("addr_info", [])
            if "local" in a
        )
    ]
    require(len(matches) == 1, "Cannot determine SSH ingress. Use a local console.")
    peer = str(ipaddress.ip_address(parts[0].split("%")[0]))
    route = json.loads(maybe("ip", "-j", "route", "get", peer) or "[]")
    require(
        route and route[0].get("dev") == matches[0] and not route[0].get("gateway"),
        f"SSH uses {matches[0]} through an indirect or unknown route. Use a local console.",
    )
    return matches[0]


def local_access(risk="all", safe_ap=None):
    dev = ingress()
    if dev is None:
        return
    require(
        risk == "route" and safe_ap and dev == safe_ap,
        f"SSH uses {dev}. This operation may disconnect you. Use a local console.",
    )
