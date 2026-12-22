"""Build a self-contained Python executable. Optionally install only the command."""

import argparse
import os
import tempfile
import zipapp
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--install", action="store_true")
args = parser.parse_args()
target = Path("/usr/local/bin/nexus") if args.install else ROOT / "dist/nexus"
if args.install:
    if os.geteuid():
        parser.error("Run sudo python3 -I bootstrap.py --install")
    for parent in reversed(target.parents):
        if parent.is_symlink() or (
            parent.exists() and (parent.stat().st_uid or parent.stat().st_mode & 0o022)
        ):
            parser.error(f"Untrusted system executable directory {parent}")
    if target.is_symlink() or (
        target.exists()
        and (not zipapp.get_interpreter(target) or not zipfile.is_zipfile(target))
    ):
        parser.error("Existing nexus command, refusing to overwrite")
    if target.exists():
        with zipfile.ZipFile(target) as z:
            if not {"nexus/router.py", "nexus/__init__.py"}.issubset(z.namelist()):
                parser.error("Unrelated executable")
target.parent.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
    out = Path(tmp) / "app"
    zipapp.create_archive(
        ROOT / "src",
        out,
        interpreter="/usr/bin/python3 -I",
        main="nexus.cli:entrypoint",
        compressed=True,
        filter=lambda p: p.parts[0] == "nexus" and p.suffix == ".py",
    )
    out.chmod(0o755)
    out.replace(target)
print(target)
