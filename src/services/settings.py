"""Configuration and AP edits commit only after successful reactivation."""

from contextlib import nullcontext
from copy import deepcopy
from dataclasses import asdict

from ..core import state
from ..core.config import require
from ..network import profiles
from ..network.access_point import reconcile_ap
from ..network.interfaces import disconnect
from ..network.routing import check_subnet
from ..system import active
from .switching import auto, running


def show(key=None):
    c = state.read().config
    return c.value(key) if key is not None else asdict(c)


def update(key=None, value=None, *, dry_run=False, rotate=False, restart=False):
    if key == "routing.mode" and value == "auto":
        return auto(dry_run)
    snapshot = state.read()
    updated = deepcopy(snapshot)
    c = updated.config
    if key is not None:
        c.update(key, value)
    if (
        key in ("ap.ssid", "ap.channel", "ap.gateway")
        and c.ap == snapshot.config.ap
        and not (rotate or restart)
    ):
        if key == "ap.gateway":
            return f"LAN gateway unchanged at {c.ap.gateway}."
        return f"{key} unchanged."
    if key in ("ap.enabled", "vpn.advertise_lan") and snapshot.vpn_route:
        require(
            c.ap.enabled and c.vpn.advertise_lan, "Run nexus vpn routes disable first."
        )
    if restart:
        require(
            c.ap.enabled and running(), "Enable the AP and start the service first."
        )
    ap_change = rotate or restart or (key and key.startswith("ap."))
    replace = rotate or key in ("ap.ssid", "ap.gateway")
    if key == "ap.gateway":
        updated.validate()
        check_subnet(c)
        if dry_run:
            return (
                f"Would set the LAN gateway to {c.ap.gateway} and restart active Wi-Fi."
            )
    if dry_run:
        return (
            "Would "
            + (
                "restart the AP"
                if restart
                else "rotate the AP key"
                if rotate
                else "update " + key
            )
            + "."
        )
    pw = profiles.new_ap_password() if rotate or key == "ap.ssid" else None
    with state.locked(snapshot):
        if ap_change:
            up = active(c.ap.interface) == c.ap.uuid
            online = running()
            context = (
                profiles.change(c.ap.uuid, profiles.text_for(c.ap, pw=pw))
                if replace
                else nullcontext()
            )
            try:
                with context:
                    if online:
                        reconcile_ap(
                            c, restart=restart or replace or key == "ap.channel"
                        )
                    if not restart:
                        state.save(updated)
            except BaseException:
                if online and up:
                    reconcile_ap(snapshot.config, restart=True)
                elif online and active(c.ap.interface) == c.ap.uuid:
                    # An enabled AP can have been offline before this edit.
                    disconnect(c, c.ap)
                raise
        else:
            state.save(updated)
    if key == "ap.gateway":
        return f"LAN gateway set to {c.ap.gateway}. Renew client DHCP leases."
    return (
        "AP restarted."
        if restart
        else "Updated " + ("AP password." if rotate else key + ".")
    )
