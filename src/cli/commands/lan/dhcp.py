from ....core.state import read
from ....network.lan import dhcp
from ...output import emit
from ...registry import command


def register(subparsers):
    command(
        subparsers,
        "dhcp",
        "inspect DHCP configuration and unexpired IPv4 leases",
        execute,
        privileged=True,
        json_output=True,
    )


def execute(args):
    emit(dhcp(read().config), args.json)
