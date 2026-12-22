from ....services.settings import update
from ...registry import command


def register(subparsers):
    command(subparsers, "enable", "enable the AP", execute, change=True, risk="all")


def execute(args):
    print(update("ap.enabled", "true", dry_run=args.dry_run))
