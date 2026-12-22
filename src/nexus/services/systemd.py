import subprocess

from ..system import SAFE_PATH, UNIT, run


def control(action, dry_run):
    if dry_run:
        print(f"Would {action} {UNIT.name}.")
        return
    run("systemctl", action, UNIT.name)


def logs(follow):
    cmd = ["journalctl", "-u", UNIT.name, "-n", "50", "--no-pager"]
    return subprocess.call(
        cmd + (["-f"] if follow else []), env={"PATH": SAFE_PATH, "LC_ALL": "C"}
    )
