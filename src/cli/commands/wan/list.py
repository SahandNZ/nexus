from ....services.status import uplinks
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "list",
        "list saved uplinks and their live state",
        execute,
        json_output=True,
        privileged=True,
    )


def execute(args):
    emit(uplinks(), args.json)
