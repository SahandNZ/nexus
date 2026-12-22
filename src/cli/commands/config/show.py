from ....services.settings import show
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "show",
        "print the configuration without secrets",
        execute,
        privileged=True,
    )


def execute(args):
    emit(show(), True)
