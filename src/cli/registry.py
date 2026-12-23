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
        handler=handler,
        privileged=change or privileged,
        risk=risk,
        dry_run=False,
        supports_json=json_output,
    )
    if change:
        p.add_argument(
            "--dry-run",
            action="store_true",
            help="preview without changing networking or files",
        )
    if json_output:
        p.add_argument(
            "--json",
            action="store_true",
            default=argparse.SUPPRESS,
            help="print machine-readable JSON",
        )
    p.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        default=argparse.SUPPRESS,
        help="show diagnostic messages on stderr",
    )
    return p


ROUTER = {
    "setup" if name == "install" else name: name
    for name in COMMANDS
    if name != "version"
}
SYSTEM = ("status", "doctor", "version", "update", "backup", "restore", "uninstall")


class Legacy:
    """Accept old argv without advertising the old spelling in root help."""

    def __init__(self, subs):
        self.subs = subs

    def add_parser(self, name, **kwargs):
        kwargs.pop("help", None)
        return self.subs.add_parser(name, **kwargs)


def router_commands(subs, legacy=False):
    for public, module in ROUTER.items():
        handler = import_module(".commands." + module, __package__)
        if module == "install":
            handler.register(subs, name=module if legacy else public)
        else:
            handler.register(subs)
    for group, (description, names) in GROUPS.items():
        if group == "vpn":
            continue
        section = subs.add_parser(
            group, help=description, description=description, allow_abbrev=False
        )
        nested = section.add_subparsers(dest="operation", required=legacy)
        for name in names:
            import_module(f".commands.{group}.{name}", __package__).register(nested)


def register(parser):
    # Nested parsers must not reset an option already set on the parent.
    parser.set_defaults(json=False)
    subs = parser.add_subparsers(
        dest="action", required=True, metavar="{router,vpn,system}"
    )
    for name, desc in (
        ("router", "manage WAN, LAN, access point and routing"),
        ("system", "inspect and maintain Nexus"),
    ):
        group = command(subs, name, desc, open_menu)
        nested = group.add_subparsers(dest="section")
        if name == "router":
            router_commands(nested)
        else:
            import_module(".maintenance", __package__).register(nested)
    import_module(".commands.vpn", __package__).register(subs)
    old = Legacy(subs)
    router_commands(old, legacy=True)
    import_module(".commands.version", __package__).register(old)


def open_menu(args):
    from .wizard import wizard

    return wizard(
        "router " + args.section
        if args.action == "router" and args.section
        else args.action
    )
