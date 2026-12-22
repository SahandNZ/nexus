# Repository preparation

The Python distribution is `nexus-wifi-router` and the command is `nexus`. Repository naming is independent of the distribution name.

Before a first push, inspect `git remote -v`, `git status --short` and the staged diff. Include the hidden workflow directory. Exclude private logs, device identifiers, local state, credentials and build output. Follow the [development checklist](../CONTRIBUTING.md). Review license terms separately with the owner. No license has been selected.

The workflow uses read-only repository permissions and runs on pushes and pull requests. No deployment tokens or production credentials are needed.
