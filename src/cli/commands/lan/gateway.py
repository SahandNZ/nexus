from ....services.settings import update
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "gateway",
        "set the IPv4 gateway and restart active Wi-Fi",
        execute,
        change=True,
        risk="all",
    )
    parser.add_argument(
        "address", metavar="ADDRESS/PREFIX", help="private gateway, e.g. 10.79.0.1/24"
    )


def execute(args):
    print(update("ap.gateway", args.address, dry_run=args.dry_run))
