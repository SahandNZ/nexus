from ...installation.installer import doctor
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "doctor",
        "check dependencies and radio support",
        execute,
    )


def execute(args):
    return doctor()
