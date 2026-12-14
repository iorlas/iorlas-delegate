"""Run as `python -I hold.py HELD CMD...`: take the slot's worker lock, then exec CMD with the descriptor inherited.

The OS frees the slot only when the last process holding that descriptor exits, so a worker outlives its supervisor with the slot taken.
Standard library only: it runs before the worker, outside the package path."""

import fcntl
import os
import sys

fd = os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT, 0o600)
fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
os.set_inheritable(fd, True)
os.execv(sys.argv[2], sys.argv[2:])  # noqa: S606  (argv[2] is the resolved harness executable)
