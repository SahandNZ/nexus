import argparse

from ....services.switching import switch
from ...registry import command


def register(subparsers):
    parser = command(
        subparsers,
        "switch",
        "select and persist a verified manual uplink",
        execute,
        change=True,
        risk="route",
    )
    parser.add_argument("name")
    parser.add_argument(
        "--strict",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="block fallback on managed IPv4 routes",
    )


def execute(args):
    print(switch(args.name, args.strict, args.dry_run))
