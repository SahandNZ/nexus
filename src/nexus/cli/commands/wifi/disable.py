from ....services.settings import update
from ...registry import command


def register(subparsers):
    command(subparsers, "disable", "disable the AP", execute, change=True, risk="all")


def execute(args):
    print(update("ap.enabled", "false", dry_run=args.dry_run))
