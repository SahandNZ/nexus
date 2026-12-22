from ....core.state import read
from ....network.access_point import status
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "status",
        "show the AP and gateway",
        execute,
        privileged=True,
        json_output=True,
    )


def execute(args):
    emit(status(read().config), args.json)
