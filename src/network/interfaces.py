"""Ownership and activation of NetworkManager station and AP devices."""

import logging
import time
from contextlib import nullcontext
from pathlib import Path

from ..core.config import require
from ..system import HEALTH, active, channel, maybe, run, write
from .profiles import prepared_ap
from .wireless import available, check_radio, idle_p2p, radio_id


def index(dev):
    return Path("/sys/class/net") / dev / "ifindex"


def marker(dev):
    return HEALTH.parent / ("if-" + dev)


def owned(dev):
    return (
        index(dev).exists()
        and marker(dev).is_file()
        and index(dev).read_text() == marker(dev).read_text()
    )


def disconnect(c, u, remove=True):
    dev = u.interface
    if active(dev) == u.uuid:
        run("nmcli", "-w", "12", "con", "down", "uuid", u.uuid)
    if remove and dev in (c.ap.interface, c.secondary) and owned(dev):
        current = run("nmcli", "-g", "GENERAL.CON-UUID", "dev", "show", dev)
        if current in ("", "--") and owned(dev):
            run("iw", "dev", dev, "del")
            marker(dev).unlink(missing_ok=True)


def bring_up(c):
    dev = c.secondary
    try:
        run("ip", "link", "set", dev, "up")
    except RuntimeError as exc:
        if not c.release_p2p or "Device or resource busy" not in str(exc):
            raise
        pid = idle_p2p(
            run("iw", "dev"),
            c.primary.interface,
            dev,
            c.ap.interface if c.ap.enabled else None,
        )
        require(pid, "Radio busy and no single idle P2P device on this radio.")
        logging.info("Releasing idle P2P device on the primary radio")
        run("iw", "wdev", pid, "del")
        run("ip", "link", "set", dev, "up")
    run("nmcli", "dev", "set", dev, "managed", "no")
    time.sleep(1)
    run("nmcli", "dev", "set", dev, "managed", "yes", "autoconnect", "no")
    time.sleep(4)


def prepare(c, dev):
    if dev not in (c.secondary, c.ap.interface):
        require(index(dev).exists(), "Station interface is unavailable.")
        return
    if not index(dev).exists():
        check_radio(c, dev == c.secondary)
        run(
            "iw",
            "dev",
            c.primary.interface,
            "interface",
            "add",
            dev,
            "type",
            "__ap" if dev == c.ap.interface else "managed",
        )
        write(marker(dev), index(dev).read_text())
        time.sleep(2)
    require(owned(dev), f"Unowned interface {dev}. Check for another network service.")
    require(active(dev) in ("", "--"), "Device in use by another profile.")
    run("nmcli", "dev", "set", dev, "autoconnect", "no", "managed", "yes")
    if dev == c.secondary:
        bring_up(c)


def activate(c, u, radio):
    dev = u.interface
    if active(dev) == u.uuid:
        if channel(dev) == radio:
            return
        disconnect(c, u, False)
    require(active(dev) in ("", "--"), "Refusing to replace an unrelated connection.")
    require(
        maybe("nmcli", "-g", "connection.uuid", "con", "show", "uuid", u.uuid)
        == u.uuid,
        "NetworkManager profile missing. Check the saved UUID.",
    )
    prepare(c, dev)
    is_ap = u is c.ap
    if not is_ap and u is not c.primary:
        band, ch = radio
        run(
            "nmcli",
            "con",
            "modify",
            "--temporary",
            "uuid",
            u.uuid,
            "wifi.band",
            band,
            "wifi.channel",
            str(ch),
        )
    with prepared_ap(u, radio) if is_ap else nullcontext():
        run(
            "nmcli",
            "-w",
            "30" if is_ap else "25",
            "con",
            "up",
            "uuid",
            u.uuid,
            "ifname",
            dev,
        )
        require(
            active(dev) == u.uuid and channel(dev) == radio,
            "Activation did not produce the requested channel and UUID.",
        )


def connection_radio(c, u, cache):
    require(u.enabled, "Uplink is disabled.")
    if u.kind == "ethernet":
        require(
            active(u.interface) == u.uuid,
            "Reconnect the external Ethernet profile using NetworkManager.",
        )
        return None
    fixed = None
    if u.interface in (c.primary.interface, c.secondary):
        # On offline boot the station may start before the fixed-channel AP.
        if c.ap.enabled and not c.ap.sync:
            fixed = c.ap.radio
        if u.interface == c.secondary:
            check_radio(c, True)
        for dev in (c.primary.interface, c.secondary, c.ap.interface):
            if dev != u.interface and active(dev) not in ("", "--"):
                other = channel(dev)
                require(
                    other and (not fixed or fixed == other),
                    "Unsupported channel or incompatible radio use.",
                )
                fixed = other
    else:
        phy = radio_id(u.interface)
        require(
            phy and phy != radio_id(c.primary.interface),
            "Choose an independent Wi-Fi adapter or automatic selection.",
        )
    if active(u.interface) == u.uuid:
        radio = channel(u.interface)
        require(
            radio and (not fixed or fixed == radio),
            "Connected Wi-Fi channel conflicts with this radio.",
        )
        return radio
    candidates = available(c, u, cache, True)
    require(
        candidates, "SSID unavailable on supported channels. Check signal or rescan."
    )
    if fixed:
        require(
            any(r == fixed for r, _ in candidates),
            "Channel mismatch. Align Wi-Fi channels or use a second adapter.",
        )
        return fixed
    return max(candidates, key=lambda pair: pair[1])[0]
