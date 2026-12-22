import sys

from .....core import state
from .....core.config import require
from .....network.profiles import ap_password
from ....registry import command


def register(subparsers):
    command(
        subparsers,
        "show",
        "display the saved AP password in this terminal",
        execute,
        privileged=True,
    )


def execute(args):
    require(
        sys.stdin.isatty() and sys.stdout.isatty(),
        "Use an interactive terminal without pipes or redirection.",
    )
    with state.locked() as st:
        print(ap_password(st.config.ap))
