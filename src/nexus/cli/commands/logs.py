from ...services.systemd import logs
from ..registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "logs",
        "read the router journal",
        execute,
    )
    parser.add_argument(
        "-f", "--follow", action="store_true", help="stream new entries"
    )


def execute(args):
    return logs(args.follow)
