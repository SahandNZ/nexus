"""Build a self-contained Python executable. Optionally install only the command."""

import argparse
import os
import shutil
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
    staging = Path(tmp) / "staging"
    source = ROOT / "src"
    for module in source.rglob("*.py"):
        if module.is_symlink() or not module.is_file():
            parser.error(f"Expected a regular source file: {module}")
        dest = staging / "nexus" / module.relative_to(source)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(module, dest, follow_symlinks=False)
    zipapp.create_archive(
        staging,
        out,
        interpreter="/usr/bin/python3 -I",
        main="nexus.cli:entrypoint",
        compressed=True,
    )
    out.chmod(0o755)
    out.replace(target)
print(target)
