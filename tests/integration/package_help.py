"""Exercise the installed entry point and every help path without networking."""

import subprocess
import sys
import tempfile
from pathlib import Path


def check(executable):
    root = Path(__file__).resolve().parents[2] / "src" / "nexus" / "cli" / "commands"
    exe = Path(executable).resolve()
    with tempfile.TemporaryDirectory() as tmp:

        def invoke(*args):
            return subprocess.run(
                [sys.executable, "-I", str(exe), *args],
                capture_output=True,
                text=True,
                cwd=tmp,
            )

        count = 0
        for path in sorted(root.rglob("*.py")):
            if path.name == "__init__.py" and path.parent != root:
                parts = path.parent.relative_to(root).parts
            elif path.name == "__init__.py":
                parts = ()
            else:
                parts = path.relative_to(root).with_suffix("").parts
            result = invoke(*parts, "--help")
            if result.returncode or "usage: nexus" not in result.stdout:
                raise RuntimeError(f"Help failed for {parts} {result.stderr}")
            count += 1
        version = invoke("--version")
        if (
            version.returncode
            or not version.stdout.strip()
            or version.stdout != invoke("version").stdout
        ):
            raise RuntimeError("Version mismatch")
        for retired in ("uplink", "wifi", "access-point"):
            if invoke(retired, "--help").returncode != 2:
                raise RuntimeError(f"Retired command group accepted: {retired}")
        if invoke("wan", "switch").returncode != 2:
            raise RuntimeError("Unexpected exit status for a missing argument")
        print(
            f"{exe.name} {version.stdout.strip()} passed {count} help paths and argument checks."
        )


if __name__ == "__main__":
    check(sys.argv[1])
