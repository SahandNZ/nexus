from ....services.uplinks import edit
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "priority",
        "set an uplink priority (lower wins)",
        execute,
        change=True,
        risk="route",
    )
    parser.add_argument("name")
    parser.add_argument("value", type=int)


def execute(args):
    print(edit(args.name, priority=args.value, dry_run=args.dry_run))
