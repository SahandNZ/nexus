from ....services.settings import update
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "set",
        "validate and apply a setting",
        execute,
        change=True,
        risk="all",
    )
    parser.add_argument("key")
    parser.add_argument("value", help="plain string or JSON scalar/list")


def execute(args):
    print(update(args.key, args.value, dry_run=args.dry_run))
