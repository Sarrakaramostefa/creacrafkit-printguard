"""Local output publication without truncating existing inodes.

The no-clobber path uses an atomic hard-link creation in the destination
directory. Filesystems without hard links fail safely; there is no unsafe
fallback. Explicit replacement replaces a directory entry, not the contents
of its old inode. This is not protection against an adversarial parent
directory or arbitrary concurrent changes by another process.
"""
import os
import tempfile
from pathlib import Path


def publish_temp(temp, destination, *, replace=False):
    """Publish an already-written same-directory temporary file.

    The caller owns cleanup of temp on failure. On success the destination
    exists; the temporary name is removed where possible.
    """
    if replace:
        os.replace(temp, destination)
    else:
        os.link(temp, destination)
        try:
            Path(temp).unlink()
        except OSError:
            # Publication has already succeeded; do not report it as a
            # refusal. The caller may retry temporary-name cleanup.
            pass


def write_report(path, text, *, replace=False):
    path = Path(path)
    fd, name = tempfile.mkstemp(dir=str(path.parent), prefix=".printguard-report-")
    temp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        publish_temp(temp, path, replace=replace)
    finally:
        try:
            temp.unlink()
        except OSError:
            pass
