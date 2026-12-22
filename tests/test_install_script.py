"""Run the Bash installer from stdin using a local download fixture."""

import hashlib
import os
import re
import shlex
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InstallScriptTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.tmp = Path(workspace.name)
        self.script = (ROOT / "install.sh").read_text()
        if sys.platform == "darwin":
            # Exercise the Linux preview with local tools, without changing the
            # production platform check or requiring Homebrew utilities.
            self.script = self.script.replace(
                "/usr/bin/python3", shlex.quote(sys.executable)
            )
            for name, body in (
                ("uname", "echo Linux"),
                ("sha256sum", 'exec /usr/bin/shasum -a 256 "$@"'),
            ):
                tool = self.tmp / name
                tool.write_text("#!/bin/sh\n" + body + "\n")
                tool.chmod(0o755)
        self.archive = self.tmp / "source.tar.gz"
        self.revision = re.search(r"^    revision=([0-9a-f]{40})$", self.script, re.M)[
            1
        ]
        fake = self.tmp / "curl"
        fake.write_text(
            """#!/bin/bash
set -eu
echo download >> calls
while [[ $1 != -o ]]; do shift; done
[[ $3 == "https://codeload.github.com/SahandNZ/nexus/tar.gz/$REVISION" ]]
cp source.tar.gz "$2"
"""
        )
        fake.chmod(0o755)

    def invoke(self, *args):
        return subprocess.run(
            ["bash", "-s", "--", *args],
            input=self.script,
            cwd=self.tmp,
            env={
                **os.environ,
                "PATH": f"{self.tmp}:/usr/bin:/bin",
                "REVISION": self.revision,
            },
            text=True,
            capture_output=True,
            timeout=20,
        )

    def test_pipe_preview_builds_and_checks_cli(self):
        with tarfile.open(self.archive, "w:gz") as archive:
            for path in [ROOT / "bootstrap.py", *(ROOT / "src").rglob("*.py")]:
                archive.add(path, f"nexus-{self.revision}/{path.relative_to(ROOT)}")
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.script = re.sub(r"sha256=[0-9a-f]{64}", "sha256=" + digest, self.script)
        result = self.invoke("--dry-run")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified Nexus", result.stdout)
        self.assertIn("No system files installed", result.stdout)

    def test_invalid_archive_rejected_before_build(self):
        self.archive.write_bytes(b"invalid source")
        result = self.invoke("--dry-run")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("checksum mismatch", result.stderr)
        self.assertNotIn("Verified", result.stdout)

    def test_help_bad_options_and_interrupted_download(self):
        self.assertEqual(self.invoke("--help").returncode, 0)
        self.assertEqual(self.invoke("--unknown").returncode, 2)
        self.assertEqual(self.invoke("--dry-run", "--extra").returncode, 2)
        self.script = self.script.split("    archive=$(mktemp")[0]
        self.assertNotEqual(self.invoke("--dry-run").returncode, 0)
        self.assertFalse((self.tmp / "calls").exists())
