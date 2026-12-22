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
    update("ap.gateway", args.address, dry_run=args.dry_run)
    if args.dry_run:
        print(f"Would set the LAN gateway to {args.address} and restart active Wi-Fi.")
    else:
        print(f"LAN gateway set to {args.address}. Renew client DHCP leases.")
