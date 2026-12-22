#!/usr/bin/env bash
# Install the Nexus command. Network provisioning is a separate interactive step.
nexus_install() (
    set -euo pipefail
    umask 077
    revision=8029fba07ef24b56e5f6c5b840a0b26a4ca5a177
    sha256=cb8360003def235f71fdf19724668154cfb43b9d23ee9eacb29d5230f62d05a2
    mode=install
    usage='Usage: bash install.sh [--dry-run]
Install /usr/local/bin/nexus on Linux. No network settings are changed.
  --dry-run  Verify and test the CLI without sudo or system installation.'

    if (( $# > 1 )); then printf '%s\n' "$usage" >&2; exit 2; fi
    case ${1:-} in
        "") ;;
        --dry-run) mode=preview ;;
        -h|--help) printf '%s\n' "$usage"; exit 0 ;;
        *) printf '%s\n' "$usage" >&2; exit 2 ;;
    esac

    if [[ $(uname -s) != Linux ]] || ! /usr/bin/python3 -I -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
        echo "Nexus requires Linux and Python 3.10+ at /usr/bin/python3." >&2
        exit 1
    fi
    elevate=()
    if [[ $mode == install ]] && (( EUID != 0 )); then
        if [[ ! -x /usr/bin/sudo ]]; then
            echo "Install sudo or run the reviewed script as root." >&2
            exit 1
        fi
        elevate=(/usr/bin/sudo --)
    fi

    archive=$(mktemp /tmp/nexus-source.XXXXXXXX)
    trap 'rm -f -- "$archive"' EXIT
    echo "Downloading Nexus ${revision:0:12}..."
    curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 2 --max-time 90 \
        --max-filesize 4194304 -o "$archive" \
        "https://codeload.github.com/SahandNZ/nexus/tar.gz/$revision"
    if ! printf '%s  %s\n' "$sha256" "$archive" | sha256sum --check --status; then
        echo "Nexus source checksum mismatch. Installation cancelled." >&2
        exit 1
    fi

    # Open the download as the calling user. Recheck the exact bytes used by
    # the privileged process before parsing the archive or executing its code.
    "${elevate[@]}" /usr/bin/python3 -I -c '
import hashlib
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

mode, revision, expected = sys.argv[1:]
data = sys.stdin.buffer.read(4194305)
if hashlib.sha256(data).hexdigest() != expected:
    sys.exit("Nexus source changed after download.")

with tempfile.TemporaryDirectory(prefix="nexus-build-", dir="/tmp") as tmp:
    root = Path(tmp)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            path = Path(member.name).relative_to("nexus-" + revision)
            if not member.isfile() or ".." in path.parts:
                continue
            if path != Path("bootstrap.py") and not (
                path.parts[:1] == ("src",) and path.suffix == ".py"
            ):
                continue
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(archive.extractfile(member).read())

    python = [sys.executable, "-I"]
    build = [*python, root / "bootstrap.py"]
    subprocess.run(build, check=True, stdout=subprocess.DEVNULL)
    cli = [*python, root / "dist/nexus"]
    version = subprocess.check_output([*cli, "--version"], text=True).strip()
    for command in (["vpn", "setup"], ["watch"], ["ap", "password", "reset"], ["ap", "password", "show"]):
        subprocess.run([*cli, *command, "--help"], check=True, stdout=subprocess.DEVNULL)
    print(f"Verified Nexus {version}.", flush=True)
    if mode == "install":
        os.umask(0o022)  # A newly created /usr/local/bin must be traversable.
        sys.exit(subprocess.call([*build, "--install"]))
' "$mode" "$revision" "$sha256" < "$archive"

    if [[ $mode == preview ]]; then
        echo "Dry run complete. No system files installed."
    else
        echo "CLI installed. Check your host with nexus doctor and nexus install --dry-run."
        echo "When ready, run nexus install from the local console."
    fi
)

# Keep the invocation last so a partial download cannot start installation.
nexus_install "$@"
