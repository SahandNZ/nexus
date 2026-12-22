from ...services.systemd import control
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "restart",
        "restart the router service",
        execute,
        change=True,
        risk="all",
    )


def execute(args):
    control("restart", args.dry_run)
