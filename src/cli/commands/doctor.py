from ...installation.installer import doctor
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "doctor",
        "check dependencies and radio support",
        execute,
    )


def execute(args):
    from ...vpn import service
    from .vpn import diagnose

    result = doctor()
    if service.context()[1]["enabled"]:
        result = max(result, diagnose(False))
    return result
