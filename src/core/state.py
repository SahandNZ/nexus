"""Serialize all writers on the installation directory, never on a replaced file."""

import fcntl
import json
import os
from contextlib import contextmanager
from dataclasses import asdict

from ..system import STATE, trusted, write
from .config import State, require


def read(path=None):
    path = path or STATE
    try:
        trusted(path.parent, directory=True, private=True)
        trusted(path, private=True)
        return State.parse(json.loads(path.read_text()))
    except FileNotFoundError:
        raise RuntimeError(
            "No Nexus installation. Run nexus router setup first."
        ) from None


def save(state, path=None):
    path = path or STATE
    write(path, json.dumps(asdict(state.validate()), indent=2, allow_nan=False) + "\n")


@contextmanager
def locked(expected=None):
    if not STATE.parent.exists():
        raise RuntimeError("No Nexus installation. Run nexus router setup first.")
    trusted(STATE.parent, directory=True, private=True)
    fd = os.open(STATE.parent, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        state = read()
        require(
            expected is None or expected == state,
            "Configuration changed while prompting. Retry the command.",
        )
        yield state
    finally:
        os.close(fd)
