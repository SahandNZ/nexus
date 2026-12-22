from ....core.state import read
from ....network.lan import clients
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "clients",
        "list IPv4 neighbors on the private LAN",
        execute,
        privileged=True,
        json_output=True,
    )


def execute(args):
    emit(clients(read().config), args.json)
