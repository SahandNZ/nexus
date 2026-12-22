from ...services.status import status
from ..output import emit, status_text
from ..registry import command


def register(subparsers):
    command(
        subparsers,
        "status",
        "show service, links, route and health",
        execute,
        json_output=True,
    )


def execute(args):
    report = status()
    from ...vpn import service

    if service.context()[1]["enabled"]:
        data = service.info()
        report["vpn"] = {
            k: data[k] for k in ("provider", "connection", "ipv4", "subnet_router")
        }
    if args.json:
        emit(report, True)
    else:
        status_text(report)
        if "vpn" in report:
            emit({"VPN": report["vpn"]}, False)
