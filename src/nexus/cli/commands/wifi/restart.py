from ....services.settings import update
from ...registry import command


def register(subparsers):
    command(subparsers, "restart", "restart the AP", execute, change=True, risk="all")


def execute(args):
    print(update(restart=True, dry_run=args.dry_run))
