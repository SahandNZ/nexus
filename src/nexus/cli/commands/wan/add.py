import argparse

from ....services.uplinks import add
from ...prompts import ask, boolean
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "add",
        "save a Wi-Fi uplink or track a connected Ethernet profile",
        execute,
        change=True,
        risk="route",
    )
    parser.add_argument("--name")
    parser.add_argument("--type", choices=["wifi", "ethernet"], help="connection type")
    parser.add_argument("--ssid", help="upstream Wi-Fi name")
    parser.add_argument(
        "--interface",
        help="auto, a separate Wi-Fi adapter or connected Ethernet device",
    )
    parser.add_argument("--priority", type=int)
    parser.add_argument("--enabled", action=argparse.BooleanOptionalAction)
    parser.add_argument("--metered", action=argparse.BooleanOptionalAction)


def execute(args):
    interactive = not args.name or not (args.ssid or args.type == "ethernet")
    name = args.name or ask("Name")
    kind = args.type or (ask("Type (wifi/ethernet)", "wifi") if interactive else "wifi")
    if kind not in ("wifi", "ethernet"):
        raise RuntimeError("Choose wifi or ethernet.")
    ssid = args.ssid or (ask("Wi-Fi SSID") if kind == "wifi" else "")
    dev = args.interface or (
        ask("Interface", "auto" if kind == "wifi" else "")
        if interactive or kind == "ethernet"
        else "auto"
    )
    priority = (
        args.priority
        if args.priority is not None
        else (int(ask("Priority", "200")) if interactive else 200)
    )
    enabled = boolean("Enable", args.enabled, True, interactive)
    metered = boolean("Metered", args.metered, False, interactive)
    print(add(name, kind, dev, ssid, priority, enabled, metered, args.dry_run))
