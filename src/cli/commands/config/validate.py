from ....core.state import read
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "validate",
        "check saved configuration and installation metadata",
        execute,
        privileged=True,
    )


def execute(args):
    read()
    print("Configuration valid.")
