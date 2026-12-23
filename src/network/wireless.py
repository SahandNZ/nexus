"""Single-channel radio limits, discovery and optional Wi-Fi Direct release."""

import re

from ..core.config import require
from ..system import maybe, run


def radio_id(dev):
    m = re.search(r"\bwiphy (\d+)", maybe("iw", "dev", dev, "info"))
    return "phy" + m[1] if m else None


def require_independent(primary, dev):
    home, other = radio_id(primary), radio_id(dev)
    require(
        home and other and home != other,
        "Cannot verify independent Wi-Fi radios. Check both adapters or use auto.",
    )


def supports(text, stations, aps):
    if "valid interface combinations:" not in text:
        return None
    section = text.split("valid interface combinations:", 1)[1]
    combos = re.split(r"\*\s+(?=#\{)", section)[1:]
    for combo in combos:
        total = re.search(r"total <= (\d+)", combo)
        if not total or stations + aps > int(total[1]):
            continue
        seen = set()
        for types, limit in re.findall(
            r"#\{([^}]+)\}\s*<=\s*(\d+)", combo.split("total")[0]
        ):
            kinds = {i.strip() for i in types.split(",")}
            seen.update(kinds)
            count = stations * ("managed" in kinds) + aps * ("AP" in kinds)
            if count > int(limit):
                break
        else:
            if (not stations or "managed" in seen) and (not aps or "AP" in seen):
                return True
    return False if combos or "not supported" in section else None


def capability(dev, stations, aps):
    phy = radio_id(dev)
    require(phy, "Wi-Fi radio unavailable. Check iw dev and the driver.")
    return supports(run("iw", "phy", phy, "info"), stations, aps)


def check_radio(c, secondary):
    ok = capability(c.primary.interface, 1 + int(secondary), int(c.ap.enabled))
    require(
        ok is not False,
        "Radio lacks the requested station/AP combination. Use another adapter.",
    )


def idle_p2p(text, primary, secondary="nxwan0", ap="nxap0"):
    radios = [
        r
        for r in text.split("phy#")[1:]
        if all(
            "Interface " + name + "\n" in r for name in (primary, secondary, ap) if name
        )
    ]
    if len(radios) != 1 or re.search(r"type P2P-(GO|client)", radios[0], re.I):
        return None
    ids = re.findall(
        r"Unnamed/non-netdev interface\s+wdev (0x[0-9a-f]+)\s+addr [0-9a-f:]+\s+type P2P-device",
        radios[0],
    )
    return ids[0] if len(ids) == 1 else None


def scan(dev, refresh=False):
    rows = maybe(
        "nmcli",
        "-t",
        "-e",
        "no",
        "-f",
        "FREQ,CHAN,SIGNAL,SSID",
        "dev",
        "wifi",
        "list",
        "ifname",
        dev,
        "--rescan",
        "auto" if refresh else "no",
    )
    found: dict[str, list[tuple[tuple[str, int], int]]] = {}
    for row in rows.splitlines():
        parts = row.split(":", 3)
        if len(parts) != 4:
            continue
        try:
            freq, ch, signal = int(parts[0].split()[0]), int(parts[1]), int(parts[2])
        except (IndexError, ValueError):
            continue
        if (1 <= ch <= 13 and freq == 2407 + 5 * ch) or (
            ch in (36, 40, 44, 48) and freq == 5000 + 5 * ch
        ):
            found.setdefault(parts[3], []).append(
                (("bg" if ch <= 13 else "a", ch), signal)
            )
    return found


def available(c, u, cache, refresh=False):
    dev = c.primary.interface if u.interface == c.secondary else u.interface
    if dev not in cache:
        cache[dev] = scan(dev, refresh)
    name = u.ssid
    if not name and u is c.primary:
        name = maybe(
            "nmcli",
            "-e",
            "no",
            "-g",
            "802-11-wireless.ssid",
            "con",
            "show",
            "uuid",
            u.uuid,
        )
    return cache[dev].get(name, [])
