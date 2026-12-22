from ....services.uplinks import edit
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "remove",
        "remove a saved uplink",
        execute,
        change=True,
        risk="route",
    )
    parser.add_argument("name")


def execute(args):
    print(edit(args.name, remove=True, dry_run=args.dry_run))
