from ...installation.installer import uninstall
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "uninstall",
        "remove managed profiles and restore legacy services",
        execute,
        change=True,
        risk="all",
    )


def execute(args):
    uninstall(args.dry_run)
