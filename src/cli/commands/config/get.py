from ....services.settings import show
from ...output import emit
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers, "get", "read a dotted configuration key", execute, privileged=True
    )
    parser.add_argument("key")


def execute(args):
    value = show(args.key)
    emit(value, not isinstance(value, str))
