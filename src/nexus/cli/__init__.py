from .main import main, parser

__all__ = ["main", "parser"]


def entrypoint():
    raise SystemExit(main())
