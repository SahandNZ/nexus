from ...services.status import status
from ..output import emit, status_text
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "status",
        "show service, links, route and health",
        execute,
        json_output=True,
    )


def execute(args):
    report = status()
    if args.json:
        emit(report, True)
    else:
        status_text(report)
