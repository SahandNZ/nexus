from ...services.systemd import control
from ..registry import command


def register(subparsers):
    command(
        subparsers, "stop", "stop the router service", execute, change=True, risk="all"
    )


def execute(args):
    control("stop", args.dry_run)
