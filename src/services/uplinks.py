"""Manage multiple saved profiles per station without claiming external profiles."""

import uuid
from contextlib import nullcontext
from copy import deepcopy

from ..core import state
from ..core.config import Link, identifier, interface, link_name, require
from ..network import profiles, routing
from ..network.interfaces import activate, disconnect
from ..network.wireless import radio_id
from ..system import active, channel, maybe
from .switching import connect, running


def add(name, kind, dev, ssid, priority, enabled, metered, dry_run=False):
    snapshot = state.read()
    new = deepcopy(snapshot)
    c = new.config
    require(link_name(name) not in c.uplinks, "Uplink name already exists.")
    if kind == "ethernet":
        require(
            dev != "auto"
            and maybe("nmcli", "-g", "GENERAL.TYPE", "dev", "show", interface(dev))
            == "ethernet",
            "Supply a connected Ethernet device.",
        )
        uid = identifier(active(dev))
    else:
        dev = c.secondary if dev == "auto" else interface(dev)
        if dev != c.secondary:
            require(
                radio_id(dev) and radio_id(dev) != radio_id(c.primary.interface),
                "Specify an independent Wi-Fi device or auto.",
            )
        uid = str(uuid.uuid4())
    u = Link(uid, dev, ssid, priority, enabled, metered, kind, kind == "wifi")
    c.uplinks[name] = u
    c.validate()
    if dry_run:
        return f"Would save {name} on {dev}."
    content = (
        profiles.text_for(u, "Nexus-" + name, profiles.password("Wi-Fi password: "))
        if u.owned
        else None
    )
    with (
        state.locked(snapshot),
        profiles.change(uid, content, new=True) if u.owned else nullcontext(),
    ):
        state.save(new)
    return f"Saved {name}."


def edit(name, *, dry_run=False, remove=False, rotate=False, **values):
    snapshot = state.read()
    old = snapshot.config.get_link(name)
    new = deepcopy(snapshot)
    c = new.config
    u = c.get_link(name)
    if remove:
        require(
            name != "home",
            "Home is the installation anchor. Disable it or uninstall Nexus.",
        )
        del c.uplinks[name]
    else:
        for k, v in values.items():
            if v is not None:
                require(
                    k in ("ssid", "interface", "priority", "enabled", "metered"),
                    "Unknown uplink field.",
                )
                setattr(u, k, c.secondary if k == "interface" and v == "auto" else v)
    require(
        old.owned
        or (u.interface == old.interface and u.ssid == old.ssid and not rotate),
        "Credentials and device of an external profile belong to NetworkManager.",
    )
    c.validate()
    if u.interface != old.interface and u.interface != c.secondary:
        require(
            radio_id(u.interface)
            and radio_id(u.interface) != radio_id(c.primary.interface),
            "Choose auto or an independent Wi-Fi adapter.",
        )
    replace = old.owned and (
        remove
        or rotate
        or (u.interface, u.ssid, u.metered) != (old.interface, old.ssid, old.metered)
    )
    if dry_run:
        return ("Would remove " if remove else "Would update ") + name + "."
    pw = profiles.password("Wi-Fi password: ") if rotate or u.ssid != old.ssid else None
    with state.locked(snapshot):
        content = profiles.text_for(u, pw=pw) if replace and not remove else None
        # Several saved profiles can share a station. Its route belongs to the
        # active profile, even when an inactive sibling is removed or disabled.
        current = active(old.interface) == old.uuid
        up = old.owned and current and (replace or not u.enabled)
        radio = channel(old.interface) if up else None
        require(not up or radio, "Cannot preserve the current Wi-Fi channel.")
        context = profiles.change(old.uuid, content) if replace else nullcontext()
        with routing.transaction():
            try:
                if up:
                    disconnect(
                        snapshot.config,
                        old,
                        remove or not u.enabled or u.interface != old.interface,
                    )
                if current and (remove or not u.enabled or up) and running():
                    route = routing.owned(routing.routes())
                    if route and route.get("dev") == old.interface:
                        routing.set_route(None)
                reconnect = up and u.enabled and not remove
                with context, connect(c, u, {}) if reconnect else nullcontext():
                    if reconnect:
                        require(
                            routing.addresses(u.interface)
                            and routing.default_for(u.interface, routing.routes()),
                            "Updated profile has no IPv4 address or gateway.",
                        )
                    state.save(new)
            except BaseException:
                if up:
                    activate(snapshot.config, old, radio)
                raise
    return ("Removed " if remove else "Updated ") + name + "."
