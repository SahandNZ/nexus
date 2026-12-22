from ....services.switching import auto
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "auto",
        "resume automatic selection",
        execute,
        change=True,
        risk="route",
    )


def execute(args):
    print(auto(args.dry_run))
