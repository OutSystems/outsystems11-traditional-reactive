#!/usr/bin/env python3
"""A cross-process lock around a read-modify-write of one run file.

Two hooks or two tool calls can update the same JSON file at once (a start on the Traditional and on the Reactive module, or
selector-check and script-risks run side by side): both read the old content and the second write loses the first one's entry.
`locked(path)` holds an exclusive lock on <path>.lock for the whole update, and `write_json` replaces the file through a temporary
name of its own, so two writers never share one. A lock that cannot be taken within about 10 seconds is skipped (the update runs
unlocked rather than failing the hook).
"""
import json, os
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def locked(path):
    try:
        lf = open(Path(str(path) + ".lock"), "a+b")
    except OSError:
        lf = None
    held = False
    try:
        if lf is not None:
            try:
                if os.name == "nt":
                    import msvcrt
                    lf.seek(0)
                    msvcrt.locking(lf.fileno(), msvcrt.LK_LOCK, 1)   # retries for about 10 seconds, then raises
                else:
                    import fcntl
                    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                held = True
            except OSError:
                held = False
        yield
    finally:
        if lf is not None:
            if held:
                try:
                    if os.name == "nt":
                        import msvcrt
                        lf.seek(0)
                        msvcrt.locking(lf.fileno(), msvcrt.LK_UNLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
                except OSError:
                    pass
            lf.close()


def write_json(path, data, indent=2):
    """Replace `path` with `data` through a temporary file no other writer uses."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=indent), encoding="utf-8")
    tmp.replace(path)
