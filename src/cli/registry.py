"""Explicit command registry. Nothing is discovered from the user's search path."""

import argparse
from importlib import import_module

from .commands.vpn import HELP as VPN_HELP

COMMANDS = (
    "install",
    "uninstall",
    "status",
    "watch",
    "start",
    "stop",
    "restart",
    "logs",
    "doctor",
    "version",
)

GROUPS = {
    "vpn": ["manage private remote access", list(VPN_HELP)],
    "wan": [
        "manage saved internet connections",
        [
            "list",
            "status",
            "test",
            "switch",
            "auto",
            "priority",
            "add",
            "edit",
            "enable",
            "disable",
            "remove",
        ],
    ],
    "lan": [
        "inspect LAN clients, DHCP and gateway settings",
        ["status", "clients", "dhcp", "gateway"],
    ],
    "ap": [
        "manage the private Wi-Fi access point",
        ["status", "clients", "enable", "disable", "restart", "password"],
    ],
    "config": [
        "inspect and update validated settings",
        ["show", "get", "set", "validate"],
    ],
}


def command(
    subs,
    name,
    description,
    handler,
    *,
    change=False,
    risk=None,
    json_output=False,
    privileged=False,
):
    p = subs.add_parser(
        name, help=description, description=description, allow_abbrev=False
    )
    p.set_defaults(
        handler=handler, privileged=change or privileged, risk=risk, dry_run=False
    )
    if change:
        p.add_argument(
            "--dry-run",
            action="store_true",
            help="preview without changing networking or files",
        )
    if json_output:
        p.add_argument(
            "--json", action="store_true", help="print machine-readable JSON"
        )
    p.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        default=argparse.SUPPRESS,
        help="show diagnostic messages on stderr",
    )
    return p


def register(parser):
    subs = parser.add_subparsers(dest="action", required=True)
    for name in COMMANDS:
        import_module(".commands." + name, __package__).register(subs)
    for group, (helptext, names) in GROUPS.items():
        if group == "vpn":
            import_module(".commands.vpn", __package__).register(subs)
            continue
        nested = subs.add_parser(
            group, help=helptext, description=helptext
        ).add_subparsers(dest="operation", required=True)
        for name in names:
            import_module(f".commands.{group}.{name}", __package__).register(nested)
