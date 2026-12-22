from ....core.state import read
from ....network.access_point import clients
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "clients",
        "list associated Wi-Fi clients",
        execute,
        privileged=True,
        json_output=True,
    )


def execute(args):
    emit(clients(read().config), args.json)
