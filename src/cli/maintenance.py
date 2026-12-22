"""System commands shared with the menu."""

import platform
import time

from .. import __version__
from ..services.maintenance import manage
from ..services.status import snapshot
from ..system import UNIT
from ..vpn import client, network, service
from .commands import doctor, version
from .commands.vpn import diagnose
from .output import emit
from .registry import command


def register(subs):
    version.register(subs)
    command(subs, "status", "show host and module status", execute, json_output=True)
    command(subs, "doctor", "check this host and its configured modules", execute)
    for name, desc in (
        ("update", "install the verified main archive"),
        ("backup", "save the installed CLI"),
        ("restore", "restore the saved CLI"),
        ("uninstall", "remove only the CLI after module cleanup"),
    ):
        command(
            subs,
            name,
            desc,
            execute,
            change=True,
            risk="all" if name == "uninstall" else None,
        )


def overview():
    report: dict[str, object] = dict(
        version=__version__,
        device=platform.node(),
        platform="WSL2" if client.standalone() else platform.system(),
    )
    if not client.standalone():
        s = snapshot()
        active = s.get("active")
        health = (s.get("uplinks") or {}).get(active, {}).get("healthy")
        report.update(
            internet={True: "online", False: "offline"}.get(health, "unknown")
            if 0 <= time.time() - (s.get("timestamp") or 0) < 90
            else "unknown",
            router=network.read("systemctl", "is-active", UNIT.name)
            or "inactive or unavailable",
            wan=s.get("active"),
            lan=(s.get("ap") or {}).get("gateway"),
        )
    p = service.provider()
    data = p.status() if p.installed() else {}
    report.update(
        vpn=data.get("BackendState")
        or ("unavailable" if p.installed() else "not installed"),
        ipv4=p.addresses(data).get("ipv4"),
        online_peers=sum(v["online"] is True for v in p.peers(data)) if data else None,
    )
    return report


def execute(args):
    if args.section == "status":
        emit(overview(), args.json)
    elif args.section == "doctor":
        if client.standalone():
            return diagnose(False)
        return doctor.execute(args)
    else:
        manage(args.section, args.dry_run)
