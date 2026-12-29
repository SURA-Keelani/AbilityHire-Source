"""Windows kernel limits for the one-shot PDF child process."""
import ctypes
from ctypes import wintypes

MEMORY_BYTES = 256 * 1024 * 1024
CPU_SECONDS = 6


class BasicLimitInformation(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_longlong),
        ("PerJobUserTimeLimit", ctypes.c_longlong),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IOCounters(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class ExtendedLimitInformation(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", BasicLimitInformation),
        ("IoInfo", IOCounters),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class WindowsJob:
    """Close the last job handle to terminate any still-running worker."""
    def __init__(self, pid):
        self.handle = None
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api = api
        api.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
        api.CreateJobObjectW.restype = wintypes.HANDLE
        api.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int,
                                                 ctypes.c_void_p, wintypes.DWORD]
        api.SetInformationJobObject.restype = wintypes.BOOL
        api.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        api.OpenProcess.restype = wintypes.HANDLE
        api.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        api.AssignProcessToJobObject.restype = wintypes.BOOL
        api.CloseHandle.argtypes = [wintypes.HANDLE]
        api.CloseHandle.restype = wintypes.BOOL
        self.handle = api.CreateJobObjectW(None, None)
        if not self.handle:
            raise OSError("Cannot create PDF worker job")
        process_handle = None
        try:
            limits = ExtendedLimitInformation()
            # PROCESS_TIME | ACTIVE_PROCESS | PROCESS_MEMORY | KILL_ON_JOB_CLOSE
            limits.BasicLimitInformation.LimitFlags = 0x2 | 0x8 | 0x100 | 0x2000
            limits.BasicLimitInformation.PerProcessUserTimeLimit = CPU_SECONDS * 10_000_000
            limits.BasicLimitInformation.ActiveProcessLimit = 1
            limits.ProcessMemoryLimit = MEMORY_BYTES
            if not api.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
                raise OSError("Cannot apply PDF worker job limits")
            # PROCESS_SET_QUOTA | PROCESS_TERMINATE
            process_handle = api.OpenProcess(0x100 | 0x1, False, pid)
            if not process_handle or not api.AssignProcessToJobObject(self.handle, process_handle):
                raise OSError("Cannot assign PDF worker to restricted job")
        except Exception:
            self.close()
            raise
        finally:
            if process_handle:
                api.CloseHandle(process_handle)

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None
