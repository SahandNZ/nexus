from ...installation.installer import install
from ..registry import command


def register(subparsers, name="install"):
    parser = command(
        subparsers,
        name,
        "configure the AP and enable the router service",
        execute,
        change=True,
        risk="all",
    )
    parser.add_argument(
        "--primary", help="connected station device (auto-detected by default)"
    )
    parser.add_argument(
        "--secondary", default="nxwan0", help="managed virtual station name"
    )
    parser.add_argument(
        "--ap-interface", default="nxap0", help="virtual AP device name"
    )
    parser.add_argument(
        "--gateway",
        help="private IPv4 gateway/prefix (auto-select an unused subnet by default)",
    )
    parser.add_argument(
        "--primary-name",
        default="Nexus-Primary",
        help="local name of the primary profile",
    )
    parser.add_argument("--ssid", default="Nexus", help="private AP SSID")
    parser.add_argument("--mobile", help="optional phone SSID (empty to skip)")
    parser.add_argument(
        "--migrate", action="store_true", help="pause recognized legacy services"
    )
    parser.add_argument(
        "--release-p2p",
        action="store_true",
        help="allow releasing an idle P2P device on contention",
    )


def execute(args):
    install(args)
