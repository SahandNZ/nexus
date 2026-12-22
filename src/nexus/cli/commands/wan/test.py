from ....services.switching import test_links
from ...output import emit
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "test",
        "probe a saved uplink or all enabled uplinks",
        execute,
        json_output=True,
        change=True,
        risk="route",
    )
    parser.add_argument("name", nargs="?", help="saved uplink name")


def execute(args):
    report = test_links(args.name, args.dry_run)
    emit(report, args.json)
    if args.dry_run:
        return 0
    return int(
        not report
        or not any(x["healthy"] for x in report.values())
        or any(x["healthy"] is False for x in report.values())
    )
