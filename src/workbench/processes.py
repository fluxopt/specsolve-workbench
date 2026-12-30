"""A command that ends together with all that it has started, on Linux, macOS and Windows alike."""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
from collections.abc import Sequence
from contextlib import suppress
from typing import Any

#: A Windows process that waits to be let go, so that it starts nothing before it is in its job.
_SUSPENDED = 0x4


class Group:
    """A command and every process that it starts.

    Args:
        command: The command line.
        how: What else ``subprocess.Popen`` takes.

    Raises:
        OSError: The command does not start.
    """

    def __init__(self, command: Sequence[str], **how: Any) -> None:
        if sys.platform == 'win32':
            # It looks for an .exe alone, and what npm installs there is a .cmd.
            path = (how.get('env') or os.environ).get('PATH')
            found = [shutil.which(command[0], path=path) or command[0], *command[1:]]
            self.process = subprocess.Popen(found, creationflags=_SUSPENDED, **how)
            self._job = _job(self.process)
        else:
            self.process = subprocess.Popen(command, start_new_session=True, **how)

    def ask(self) -> None:
        """Ask all of them to end. Windows has no such question, so there it ends them."""
        self._end(signal.SIGTERM)

    def end(self) -> None:
        """End all of them at once."""
        self._end(getattr(signal, 'SIGKILL', signal.SIGTERM))

    def _end(self, how: signal.Signals) -> None:
        if sys.platform == 'win32':
            _kernel32().TerminateJobObject(self._job, 1)
        else:
            with suppress(ProcessLookupError):
                os.killpg(self.process.pid, how)


def _kernel32() -> Any:
    import ctypes
    from ctypes import wintypes

    library = ctypes.WinDLL('kernel32', use_last_error=True)
    library.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    library.CreateJobObjectW.restype = wintypes.HANDLE
    library.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    library.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    return library


def _job(process: subprocess.Popen[Any]) -> Any:
    """A Windows job object with the suspended *process* in it, which is then let go."""
    import ctypes
    from ctypes import wintypes

    handle = wintypes.HANDLE(int(process._handle))
    job = _kernel32().CreateJobObjectW(None, None)
    if not job or not _kernel32().AssignProcessToJobObject(job, handle):
        process.kill()
        raise ctypes.WinError(ctypes.get_last_error())
    ctypes.WinDLL('ntdll').NtResumeProcess(handle)
    return job
