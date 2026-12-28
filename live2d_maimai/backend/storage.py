"""Share generated inputs and the preview catalog between CLI processes."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


@contextmanager
def exclusive(key):
    """Lock a stable file, never the inode we are about to replace."""
    path = Path("tmp/locks") / f"{key}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    # The OS releases the lock on close, including abnormal process exit.
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            from time import sleep

            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except PermissionError:
                    sleep(0.05)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


@contextmanager
def staged(path):
    """Readers see either the previous file or a complete new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        candidate = Path(temp) / path.name
        yield candidate
        candidate.replace(path)


def save(path, data):
    with staged(path) as candidate:
        candidate.write_text(
            json.dumps(
                data, ensure_ascii=False, separators=(",", ":"), allow_nan=False
            ),
            encoding="utf-8",
        )


def register(path, sid, entry):
    # Take the lock before reading, keep IK, encoding and browser work outside.
    with exclusive("catalog"):
        catalog = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        catalog[sid] = entry
        save(path, catalog)
