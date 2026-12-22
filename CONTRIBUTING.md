# Contributing

Use Python 3.10+ on Linux with an isolated virtual environment. Keep runtime dependencies in the standard library. Add a module under `src/cli/commands` and register its name in `cli/registry.py`. Keep subprocesses in adapters and test policy with synthetic measurements.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m pip install ruff==0.14.10 mypy==1.19.1 coverage==7.13.1
ruff check src tests bootstrap.py setup.py
ruff format --check src tests bootstrap.py setup.py
mypy src
python -m coverage run --source=nexus -m unittest discover -s tests -v
python -m coverage report
python -I bootstrap.py
python tests/integration/package_help.py dist/nexus
python -m pip wheel --no-deps . -w dist
```

The default suite uses mocks, temporary files and synthetic identifiers. The installer tests use Bash, the system Python and a local source archive with a simulated download. Keep host changes out of tests. CI also runs a Linux kernel routing check. Running it locally requires iproute2, util-linux and permission to create unprivileged user and network namespaces.

```bash
python3 -I bootstrap.py
PYTHONPATH=dist/nexus python3 tests/integration/isolated_routes.py
```

This opt-in test starts an empty network namespace and creates two dummy devices inside it. It checks changes to the default route, rollback and strict selection without external traffic. If namespace creation fails, leave the host's isolation settings alone and use a disposable compatible test machine.

Document CLI behavior, privilege requirements, recovery steps and hardware limitations in each change. Distinguish mocks, isolated kernel checks and real hardware observations. Remove all private identifiers and secrets before sharing.

## Updating the installer

The `revision` and `sha256` in `install.sh` identify a tested source commit and the exact GitHub tarball. To ship CLI changes, first push and verify the source commit. Download its archive from the codeload URL in the script. Compare `bootstrap.py` and every Python file under `src` with the reviewed checkout before recording the archive digest from `sha256sum`. Update both fields together. Run `bash -n install.sh`, `bash install.sh --dry-run` and the test suite. If an archive is regenerated with different bytes, repeat the source comparison before updating the digest.
