from . import reset, show


def register(subparsers):
    parser = subparsers.add_parser(
        "password", help="reset or show the private AP password", allow_abbrev=False
    )
    actions = parser.add_subparsers(dest="password_action", required=True)
    reset.register(actions)
    show.register(actions)
