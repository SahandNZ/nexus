from ....core.state import read
from ....network.lan import status
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "status",
        "show the private subnet, gateway and sharing settings",
        execute,
        privileged=True,
        json_output=True,
    )


def execute(args):
    emit(status(read().config), args.json)
