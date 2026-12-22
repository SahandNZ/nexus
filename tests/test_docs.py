"""Check documentation against argparse without invoking command handlers."""

import contextlib
import io
import re
import shlex
import unittest
from pathlib import Path

from nexus import cli
from nexus.cli.registry import GROUPS, ROUTER, SYSTEM

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


class DocumentationTests(unittest.TestCase):
    def test_reference_covers_all_commands(self):
        expected = {"router " + name for name in ROUTER} | {
            "system " + name for name in SYSTEM
        }
        for group, (_, names) in GROUPS.items():
            prefix = "" if group == "vpn" else "router "
            expected.update(prefix + group + " " + name for name in names)
        rows = re.findall(
            r"^\| `nexus ([^`]+)` \|", (DOCS / "commands.md").read_text(), re.M
        )
        actual = set()
        for row in rows:
            parts = row.split()
            actual.add(
                " ".join(
                    parts[:3]
                    if parts[0] == "router" and parts[1] in GROUPS
                    else parts[:2]
                )
            )
        self.assertEqual(actual, expected)

    def test_shell_examples_parse(self):
        parser = cli.parser()
        for path in [ROOT / "README.md", *DOCS.glob("*.md")]:
            for block in re.findall(r"```bash\n(.*?)```", path.read_text(), re.S):
                for line in block.splitlines():
                    if not line.startswith("nexus "):
                        continue
                    with (
                        self.subTest(file=path.name, example=line),
                        contextlib.redirect_stdout(io.StringIO()),
                        contextlib.redirect_stderr(io.StringIO()),
                    ):
                        try:
                            parser.parse_args(shlex.split(line)[1:])
                        except SystemExit as exc:
                            self.assertEqual(exc.code, 0)

    def test_document_links(self):
        for path in [*ROOT.glob("*.md"), *DOCS.glob("*.md")]:
            for link in re.findall(r"\]\(([^)]+)\)", path.read_text()):
                if "://" in link:
                    continue
                with self.subTest(file=path.name, link=link):
                    name, _, anchor = link.partition("#")
                    target = path.parent / name if name else path
                    self.assertTrue(target.is_file())
                    if anchor:
                        headings = re.findall(r"^#+ (.+)$", target.read_text(), re.M)
                        self.assertIn(
                            anchor,
                            [
                                re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-")
                                for h in headings
                            ],
                        )
