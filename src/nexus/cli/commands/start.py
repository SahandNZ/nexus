from ...services.systemd import control
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "start",
        "start the router service",
        execute,
        change=True,
        risk="route",
    )


def execute(args):
    control("start", args.dry_run)
