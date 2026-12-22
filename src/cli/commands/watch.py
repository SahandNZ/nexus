"""Live, read-only network dashboard."""

import argparse

from ..dashboard import watch
from ..registry import command


def interval(value):
    seconds = float(value)
    if not 0.5 <= seconds <= 300:
        raise argparse.ArgumentTypeError("interval must be 0.5–300 seconds")
    return seconds


def count(value):
    frames = int(value)
    if frames < 1:
        raise argparse.ArgumentTypeError("count must be positive")
    return frames


def register(subparsers):
    p = command(
        subparsers, "watch", "watch live routes, traffic and router health", execute
    )
    p.add_argument(
        "-n",
        "--interval",
        type=interval,
        default=2.0,
        metavar="SECONDS",
        help="refresh every 0.5–300 seconds (default 2)",
    )
    limit = p.add_mutually_exclusive_group()
    limit.add_argument(
        "--once", action="store_true", help="print one plain snapshot and exit"
    )
    limit.add_argument(
        "--count", type=count, metavar="N", help="print N plain snapshots and exit"
    )


def execute(args):
    return watch(args.interval, 1 if args.once else args.count)
