"""Ends a program together with everything it started, which Windows does with a job instead of a process group."""

import ctypes
from ctypes import wintypes

KILL_ON_CLOSE = 0x2000
EXTENDED_LIMITS = 9
MAY_ASSIGN = 0x0101  # set quotas, and end it


class _Limits(ctypes.Structure):
    """JOBOBJECT_EXTENDED_LIMIT_INFORMATION"""

    _fields_ = (
        ("times", ctypes.c_int64 * 2),
        ("flags", wintypes.DWORD),
        ("working_sets", ctypes.c_size_t * 2),
        ("active_processes", wintypes.DWORD),
        ("affinity", ctypes.c_size_t),
        ("classes", wintypes.DWORD * 2),
        ("io", ctypes.c_uint64 * 6),
        ("memory", ctypes.c_size_t * 4),
    )


class Job:
    def __init__(self, process_id: int) -> None:
        """Raises `OSError`."""
        system = self._system = ctypes.WinDLL("kernel32", use_last_error=True)
        system.CreateJobObjectW.restype = system.OpenProcess.restype = wintypes.HANDLE
        system.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
        system.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        system.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
        system.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        system.CloseHandle.argtypes = (wintypes.HANDLE,)
        self._job = system.CreateJobObjectW(None, None)
        limits = _Limits(flags=KILL_ON_CLOSE)  # also if the connector itself crashes
        system.SetInformationJobObject(self._job, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
        process = system.OpenProcess(MAY_ASSIGN, False, process_id)
        is_assigned = process and system.AssignProcessToJobObject(self._job, process)
        code = ctypes.get_last_error()
        if process:
            system.CloseHandle(process)
        if not is_assigned:
            self.end()
            raise ctypes.WinError(code)

    def end(self) -> None:
        if self._job:
            self._system.CloseHandle(self._job)
            self._job = None
