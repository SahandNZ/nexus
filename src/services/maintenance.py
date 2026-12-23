"""Maintain only the bootstrapped executable. Never copy credentials or router state."""

import hashlib
import io
import re
import shutil
import tarfile
import tempfile
import zipapp
import zipfile
from pathlib import Path
from urllib.request import urlopen

from ..core.config import require
from ..system import BIN, STATE, UNIT, trusted
from ..vpn import client

BACKUP = Path("/var/backups/nexus/cli")


def download(url, limit):
    with urlopen(url, timeout=20) as response:
        require(response.geturl().startswith("https://"), "Expected HTTPS.")
        data = response.read(limit + 1)
    require(len(data) <= limit, "Download exceeds size limit.")
    return data


def build_update(target):
    # Read pin metadata only. Never execute a fetched shell script as root.
    script = download(
        "https://raw.githubusercontent.com/SahandNZ/nexus/main/install.sh", 65536
    ).decode()
    revisions = re.findall(r"^    revision=([a-f0-9]{40})$", script, re.M)
    checksums = re.findall(r"^    sha256=([a-f0-9]{64})$", script, re.M)
    require(len(revisions) == len(checksums) == 1, "Invalid installer metadata.")
    rev = revisions[0]
    archive = download(
        "https://codeload.github.com/SahandNZ/nexus/tar.gz/" + rev, 4194304
    )
    require(
        hashlib.sha256(archive).hexdigest() == checksums[0], "Source checksum mismatch."
    )
    root = target.parent / "source"
    package = root / "nexus"
    package.mkdir(parents=True)
    prefix = f"nexus-{rev}/src/"
    remaining = 8 * 1024 * 1024
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for member in tar:
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            relative = member.name[len(prefix) :]
            if not re.fullmatch(r"(?:\w+/)*\w+\.py", relative):
                continue
            remaining -= member.size
            require(remaining >= 0, "Oversized source.")
            path = package / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            stream = tar.extractfile(member)
            if stream is None:
                raise RuntimeError("Missing module content.")
            data = stream.read()
            compile(data, relative, "exec")
            path.write_bytes(data)
    zipapp.create_archive(
        root,
        target,
        interpreter="/usr/bin/python3 -I",
        main="nexus.cli:entrypoint",
        compressed=True,
    )
    print("Verified Nexus source", rev)


def validate(path):
    trusted(path)
    require(zipfile.is_zipfile(path), "Expected the installed Nexus zipapp.")
    with zipfile.ZipFile(path) as z:
        require(
            {"nexus/router.py", "nexus/cli/__init__.py", "__main__.py"}
            <= set(z.namelist())
            and z.testzip() is None,
            "Invalid Nexus CLI.",
        )


def manage(action, dry_run):
    trusted(BIN.parent, directory=True)
    validate(BIN)
    if action == "uninstall":
        require(
            not any(p.exists() for p in (UNIT, STATE, client.FILE)),
            "Remove managed router and VPN settings first.",
        )
    if action == "restore":
        trusted(BACKUP.parent, directory=True, private=True)
        validate(BACKUP)
    if dry_run:
        print("Would", action, "the Nexus CLI only.")
        return
    if action != "backup" or BACKUP.exists():
        word = action.upper()
        require(
            input(f"{action.title()} the Nexus CLI only? Type {word}: ") == word,
            "Cancelled.",
        )
    if action == "uninstall":
        BIN.unlink()
    else:
        dest = BACKUP if action == "backup" else BIN
        if action == "backup":
            dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            trusted(dest.parent, directory=True, private=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            staged = Path(tmp) / "cli"
            if action == "update":
                try:
                    build_update(staged)
                except (SyntaxError, tarfile.TarError, zipfile.BadZipFile) as exc:
                    raise RuntimeError(
                        "Invalid update. Existing CLI unchanged."
                    ) from exc
            else:
                shutil.copyfile(BIN if action == "backup" else BACKUP, staged)
            staged.chmod(0o600)
            validate(staged)
            if action != "backup":
                staged.chmod(0o755)
            staged.replace(dest)
    print("Completed", action)
