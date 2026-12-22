import argparse

from ....services.uplinks import edit
from ...prompts import ask, boolean
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "edit",
        "edit a saved uplink and optionally rotate its Wi-Fi key",
        execute,
        change=True,
        risk="route",
    )
    parser.add_argument("name")
    parser.add_argument("--ssid")
    parser.add_argument("--interface", help="auto or independent adapter")
    parser.add_argument("--priority", type=int)
    parser.add_argument("--metered", action=argparse.BooleanOptionalAction)
    parser.add_argument("--enabled", action=argparse.BooleanOptionalAction)
    parser.add_argument(
        "--rotate", action="store_true", help="prompt privately for a new Wi-Fi key"
    )


def execute(args):
    if not args.rotate and all(
        v is None
        for v in (args.ssid, args.interface, args.priority, args.metered, args.enabled)
    ):
        field = ask("Edit (ssid/interface/priority/enabled/metered/password)")
        if field == "password":
            args.rotate = True
        elif field in ("ssid", "interface", "priority"):
            value = ask("New " + field)
            setattr(args, field, int(value) if field == "priority" else value)
        elif field in ("enabled", "metered"):
            setattr(args, field, boolean(field, None, True, True))
        else:
            raise RuntimeError("Unknown field.")
    print(
        edit(
            args.name,
            dry_run=args.dry_run,
            rotate=args.rotate,
            ssid=args.ssid,
            interface=args.interface,
            priority=args.priority,
            enabled=args.enabled,
            metered=args.metered,
        )
    )
