from ....services.settings import update
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "password",
        "rotate the AP password privately",
        execute,
        change=True,
        risk="all",
    )


def execute(args):
    print(update(rotate=True, dry_run=args.dry_run))
