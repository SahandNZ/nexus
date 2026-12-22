from ....services.status import uplink_status
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "status",
        "inspect health, effective route and selection mode",
        execute,
        json_output=True,
        privileged=True,
    )


def execute(args):
    emit(uplink_status(), args.json)
