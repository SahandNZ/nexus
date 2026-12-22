"""Configuration and AP edits commit only after successful reactivation."""

from contextlib import nullcontext
from copy import deepcopy
from dataclasses import asdict

from ..core import state
from ..core.config import require
from ..network import profiles
from ..network.access_point import reconcile_ap
from ..network.routing import check_subnet
from ..system import active
from .switching import auto, running


def show(key=None):
    c = state.read().config
    return c.value(key) if key else asdict(c)


def update(key=None, value=None, *, dry_run=False, rotate=False, restart=False):
    if key == "routing.mode" and value == "auto":
        return auto(dry_run)
    snapshot = state.read()
    updated = deepcopy(snapshot)
    c = updated.config
    if key:
        c.update(key, value)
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
                if online and (up or not snapshot.config.ap.enabled):
                    reconcile_ap(snapshot.config, restart=True)
                raise
        else:
            state.save(updated)
    return (
        "AP restarted."
        if restart
        else "Updated " + ("AP password." if rotate else key + ".")
    )
