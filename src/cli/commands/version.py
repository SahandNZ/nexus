from ... import __version__
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "version",
        "print the Nexus version",
        execute,
    )


def execute(args):
    print(__version__)
